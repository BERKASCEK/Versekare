from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from .util import clean_title, track_key

log = logging.getLogger(__name__)

_ALBUM_SUFFIX = re.compile(r"\s*[-–]\s*(single|ep|album|deluxe(\s+edition)?|remaster(ed)?)\s*$", re.IGNORECASE)


def split_artist_album(artist: str, album: str) -> tuple[str, str]:
    """Apple Music web bazen sanatçı alanına 'Sanatçı — Albüm' yazıyor."""
    artist = (artist or "").replace(" - Topic", "").strip()
    album = (album or "").strip()
    if " — " in artist:
        left, right = artist.split(" — ", 1)
        artist = left.strip()
        extra = right.strip()
        if extra and not album:
            album = extra
    album = _ALBUM_SUFFIX.sub("", album).strip()
    return artist, album

try:  # WinRT apartmanını hazırla (bazı sürümlerde gerekli).
    from winrt.runtime import init_apartment

    try:
        init_apartment()
    except OSError:
        # Zaten başlatılmış olabilir.
        pass
except Exception:  # pragma: no cover - diagnostic only
    log.debug("winrt init_apartment kullanılamadı", exc_info=True)

from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionManager as MediaManager,
    GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
)


@dataclass(slots=True)
class TrackSnapshot:
    title: str
    artist: str
    album: str
    duration: float
    position: float
    playing: bool
    app_id: str = ""
    status: str = ""

    @property
    def key(self) -> str:
        return track_key(self.artist, self.title)

    def as_dict(self) -> dict:
        data = asdict(self)
        data["key"] = self.key
        return data


def _seconds(value) -> float:
    if value is None:
        return 0.0
    try:
        return float(value.total_seconds())
    except AttributeError:
        return float(value)


def _lag(last_updated) -> float:
    """SMTC zaman çizelgesi son güncellendiğinden beri geçen süre."""
    if last_updated is None:
        return 0.0
    try:
        moment = last_updated
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        delta = (datetime.now(timezone.utc) - moment).total_seconds()
        if 0.0 <= delta <= 3.0:
            return delta
    except Exception:  # pragma: no cover - savunma amaçlı
        pass
    return 0.0


class NowPlaying:
    """Windows medya oturumundan (SMTC) çalan parçayı okur."""

    def __init__(self) -> None:
        self._manager = None

    async def _get_manager(self):
        if self._manager is None:
            self._manager = await MediaManager.request_async()
        return self._manager

    async def read(self) -> TrackSnapshot | None:
        try:
            manager = await self._get_manager()
            session = manager.get_current_session()
            if session is None:
                return None

            props = await session.try_get_media_properties_async()
            timeline = session.get_timeline_properties()
            playback = session.get_playback_info()

            status = playback.playback_status
            playing = status == PlaybackStatus.PLAYING
            duration = max(0.0, _seconds(timeline.end_time))
            position = max(0.0, _seconds(timeline.position))
            if playing:
                position += _lag(timeline.last_updated_time)
            if duration > 0:
                position = min(position, duration)

            title = clean_title(getattr(props, "title", "") or "")
            artist, album = split_artist_album(
                getattr(props, "artist", "") or "",
                getattr(props, "album_title", "") or "",
            )

            if not title:
                return None

            return TrackSnapshot(
                title=title,
                artist=artist,
                album=album,
                duration=duration,
                position=position,
                playing=playing,
                app_id=session.source_app_user_model_id or "",
                status=str(status).split(".")[-1],
            )
        except Exception:
            log.debug("SMTC okunamadı", exc_info=True)
            self._manager = None
            return None
