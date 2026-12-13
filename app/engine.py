from __future__ import annotations

import asyncio
import json
import logging
import time

from .config import Config
from .db import Database
from .demo import DEMO_LRC, DemoNowPlaying
from .lyrics import LyricsService
from .matcher import PhotoMatcher
from .mood import idle_mood, mood_for, photo_palette
from .nowplaying import NowPlaying, TrackSnapshot
from .peaks import (
    ANALYZER_VERSION,
    AudioPeakWorker,
    Peak,
    repeated_section_starts,
    select_top_peaks,
)
from .state import StateHub
from .util import clamp

log = logging.getLogger(__name__)

TICK = 0.25


class PositionClock:
    """SMTC pozisyonunu duvar saatiyle yumuşatır, seek/pause'u yakalar."""

    def __init__(self) -> None:
        self._base = 0.0
        self._wall = time.monotonic()
        self._playing = False
        self._last_raw: float | None = None
        self._duration = 0.0

    def update(self, raw: float, playing: bool, duration: float = 0.0) -> float:
        now = time.monotonic()
        if duration > 0:
            self._duration = duration
        if self._last_raw is None or abs(raw - self._last_raw) > 0.2:
            self._base = raw
            self._wall = now
            self._last_raw = raw
        elif playing and not self._playing:
            self._base = raw
            self._wall = now
        self._playing = playing
        return self.current()

    def current(self) -> float:
        position = self._base
        if self._playing:
            position += time.monotonic() - self._wall
        if self._duration > 0:
            position = min(position, self._duration)
        return max(0.0, position)


def _find_line(lines, position: float):
    if not lines:
        return None, "", ""

    low, high = 0, len(lines)
    while low < high:
        middle = (low + high) // 2
        if lines[middle].start <= position:
            low = middle + 1
        else:
            high = middle
    index = low - 1

    if index < 0:
        return None, "", lines[0].text

    line = lines[index]
    end = line.end
    if end is None or end <= line.start:
        end = line.start + 6.0
    progress = clamp((position - line.start) / (end - line.start), 0.0, 1.0)
    payload = {
        "index": index,
        "text": line.text or "♪",
        "start": round(line.start, 2),
        "end": round(end, 2),
        "progress": round(progress, 4),
    }
    previous = lines[index - 1].text if index > 0 else ""
    following = lines[index + 1].text if index + 1 < len(lines) else ""
    return payload, previous, following


def _idle_state() -> dict:
    return {
        "type": "state",
        "ts": round(time.time(), 3),
        "track": None,
        "line": None,
        "prev": "",
        "next": "",
        "lyrics": {"status": "idle", "source": "", "synced": False, "line_count": 0},
        "mood": idle_mood(),
        "photo": None,
    }


class Engine:
    def __init__(self, cfg: Config, db: Database, demo: bool = False):
        self.cfg = cfg
        self.db = db
        self.demo = demo
        self.hub = StateHub()
        self.nowplaying = DemoNowPlaying() if demo else NowPlaying()
        self.lyrics = LyricsService(cfg, db)
        self.matcher = PhotoMatcher(cfg, db)
        self.state: dict = _idle_state()

        self._task: asyncio.Task | None = None
        self._lyrics_task: asyncio.Task | None = None
        self._photos_task: asyncio.Task | None = None
        self._track_key: str | None = None
        self._track: TrackSnapshot | None = None
        self._lines: list = []
        self._storyboard: list[dict] = []
        self._lyrics_meta = {"status": "idle", "source": "", "synced": False, "line_count": 0}
        self._mood = idle_mood()
        self._clock = PositionClock()
        self._was_idle = True
        self._photo_sig: dict | None = None
        self._photo_watch = 0.0

        self._loop: asyncio.AbstractEventLoop | None = None
        self._audio: AudioPeakWorker | None = None
        self._peak_cache: list[dict] = []
        self._peak_replay: list[dict] = []
        self._peak_fired: set[float] = set()
        self._live_open: dict[int, float] = {}
        self._peak_flashes = 0
        self._peak_sections: list[float] = []
        self._peak_origin = 0.0
        self._track_start = 0.0
        self._peak_meta = {"enabled": False, "active": False, "count": 0, "error": ""}

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        if self.cfg.peaks.enabled:
            try:
                self._audio = AudioPeakWorker(self.cfg, self._on_audio_peak)
                self._audio.start()
                self._peak_meta["enabled"] = True
                log.info("zirve algılama: WASAPI loopback")
            except Exception:
                log.warning("zirve algılama başlatılamadı", exc_info=True)
                self._audio = None
        self._task = asyncio.create_task(self._run(), name="engine")
        log.info("motor başladı%s", " (demo)" if self.demo else "")

    async def stop(self) -> None:
        self._save_analysis()
        if self._audio is not None:
            self._audio.stop()
            self._audio = None
        for task in (self._task, self._lyrics_task, self._photos_task):
            if task is not None:
                task.cancel()
        for task in (self._task, self._lyrics_task, self._photos_task):
            if task is not None:
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass
        await self.lyrics.aclose()
        log.info("motor durdu")

    async def _run(self) -> None:
        while True:
            started = time.monotonic()
            try:
                await self._tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("motor döngüsü hatası")
            elapsed = time.monotonic() - started
            await asyncio.sleep(max(0.05, TICK - elapsed))

    async def _tick(self) -> None:
        snapshot = await self.nowplaying.read()
        if snapshot is None:
            if not self._was_idle:
                self._reset()
            idle = _idle_state()
            idle["peaks"] = self._peaks_state()
            await self._publish(idle)
            return

        if snapshot.key != self._track_key:
            self._begin_track(snapshot)

        # Kullanıcı şarkı içinde ileri/geri atladıysa algılayıcıyı sıfırla;
        # aksi halde canlı peak'lerin zamanı eski konuma göre kayar.
        if self._track is not None:
            expected = self._clock.current()
            if abs(float(snapshot.position or 0.0) - expected) > 2.0:
                self._seek(float(snapshot.position or 0.0))

        position = self._clock.update(snapshot.position, snapshot.playing, snapshot.duration)
        if self._audio is not None:
            self._audio.set_playing(snapshot.playing)
        if not snapshot.playing:
            self._abort_live_peaks()
        await self._fire_due_peaks(position)
        self._maybe_refresh_photos()
        await self._publish(self._build_state(snapshot, position))

    def _reset(self) -> None:
        self._save_analysis()
        self._track_key = None
        self._track = None
        self._lines = []
        self._storyboard = []
        self._lyrics_meta = {"status": "idle", "source": "", "synced": False, "line_count": 0}
        self._mood = idle_mood()
        self._peak_cache = []
        self._peak_replay = []
        self._peak_fired.clear()
        self._live_open.clear()
        self._peak_flashes = 0
        self._peak_sections = []
        self._peak_origin = 0.0
        self._track_start = 0.0
        if self._audio is not None:
            self._audio.set_track(None)
            self._audio.set_playing(False)
        self._cancel_photos()

    def _seek(self, position: float) -> None:
        """Şarkı içi atlamada algılayıcı zamanını yeni konuma hizalar."""
        log.info("konum atlandı: %.1f", position)
        self._abort_live_peaks()
        self._peak_origin = max(0.0, float(position))
        # Yeni konumdan itibaren önbellekteki zirveler yeniden ateşlenebilsin.
        self._peak_fired.clear()
        self._peak_flashes = 0
        self._peak_replay = self._select_replay()
        if self._audio is not None:
            self._audio.reset_detector()

    def _begin_track(self, snapshot: TrackSnapshot) -> None:
        self._save_analysis()
        self._abort_live_peaks()
        log.info("parça: %s – %s", snapshot.artist or "?", snapshot.title)
        self._track_key = snapshot.key
        self._track = snapshot
        self._lines = []
        self._storyboard = []
        self._lyrics_meta = {"status": "loading", "source": "", "synced": False, "line_count": 0}
        self._mood = mood_for(snapshot.key)
        self._clock = PositionClock()
        self._clock.update(snapshot.position, snapshot.playing, snapshot.duration)
        self._peak_origin = max(0.0, float(snapshot.position or 0.0))
        self._track_start = self._peak_origin
        self._peak_sections = []
        self._peak_fired.clear()
        self._peak_flashes = 0
        cached = self.db.get_analysis(snapshot.key, ANALYZER_VERSION)
        self._peak_cache = list(cached["peaks"]) if cached else []
        self._peak_replay = self._select_replay()
        if self._audio is not None:
            self._audio.set_track(snapshot.key)
            self._audio.set_playing(snapshot.playing)
        self._cancel_photos()

        if self._lyrics_task is not None:
            self._lyrics_task.cancel()
            self._lyrics_task = None

        if self.demo:
            from .lrc import parse_lrc

            self._lines = parse_lrc(DEMO_LRC)
            self._lyrics_meta = {
                "status": "ready",
                "source": "demo",
                "synced": True,
                "line_count": len(self._lines),
            }
            self._peak_sections = repeated_section_starts(self._lines)
            self._schedule_photos()
        else:
            self._lyrics_task = asyncio.create_task(self._load_lyrics(snapshot), name="lyrics")

    async def _load_lyrics(self, snapshot: TrackSnapshot) -> None:
        try:
            result = await self.lyrics.get(
                snapshot.artist, snapshot.title, snapshot.album, snapshot.duration
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("söz yükleme hatası")
            result = None

        if self._track_key != snapshot.key:
            return

        if result is None:
            self._lyrics_meta = {"status": "error", "source": "", "synced": False, "line_count": 0}
            return

        self._lines = result.lines
        self._peak_sections = repeated_section_starts(self._lines)
        self._lyrics_meta = {
            "status": result.status,
            "source": result.source,
            "synced": result.synced,
            "line_count": len(result.lines),
        }
        log.info(
            "sözler: %s (%s, %d satır)",
            result.status,
            result.source,
            len(result.lines),
        )
        self._schedule_photos()

    # -- zirve / drop ----------------------------------------------------
    def _intro_guard(self) -> float:
        return max(0.0, float(getattr(self.cfg.peaks, "intro_guard_s", 0.0)))

    def _in_intro(self, at: float) -> bool:
        """Şarkı baştan çalınıyorsa ilk saniyelerdeki giriş yükselmesini atla."""
        guard = self._intro_guard()
        return at < guard and self._track_start < guard

    def _select_replay(self) -> list[dict]:
        peaks = self._peak_cache
        guard = self._intro_guard()
        if self._track_start < guard:
            peaks = [
                item for item in peaks if float(item.get("at") or 0.0) >= guard
            ]
        return select_top_peaks(peaks, self.cfg.peaks.max_peaks)

    def _on_audio_peak(self, peak: Peak) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        asyncio.run_coroutine_threadsafe(self._handle_live_peak(peak), loop)

    async def _handle_live_peak(self, peak: Peak) -> None:
        if self._track_key is None:
            return
        at = self._peak_origin + peak.at
        if peak.phase == "start":
            if self._in_intro(at):
                log.info("giriş zirvesi atlandı: at=%.1f", at)
                return
            max_peaks = max(1, int(self.cfg.peaks.max_peaks))
            if self._peak_flashes >= max_peaks:
                log.info(
                    "canlı zirve limiti doldu (%d); aralık önbelleğe yazılacak: %.1f",
                    max_peaks,
                    at,
                )
                return
            if self._already_fired(at):
                return
            score = peak.score
            if self._near_section(at):
                score = min(1.0, score + 0.15)
            key = round(at, 2)
            self._peak_fired.add(key)
            self._live_open[key] = at
            self._peak_flashes += 1
            await self._broadcast_peak(at, score)
            return

        # Kapanış olayı: aralığı önbelleğe yaz ve açık efekti kapat.
        if peak.end is None:
            return
        end = self._peak_origin + max(float(peak.end), peak.at)
        # Eski önbellekten daha uzun aralık gelse bile yeni süre sınırını aşma.
        max_len = max(1.0, float(self.cfg.peaks.max_peak_s))
        end = min(end, at + max_len)
        key = round(at, 2)
        started = self._live_open.pop(key, None) is not None
        if started:
            await self._broadcast_peak_end(at, end)

        if self._in_intro(at) or peak.score <= 0.0:
            return
        max_candidates = max(1, int(self.cfg.peaks.max_candidates))
        if len(self._peak_cache) >= max_candidates:
            return
        if any(
            abs(at - float(item.get("at") or 0.0)) < 2.5
            for item in self._peak_cache
            if isinstance(item, dict)
        ):
            return
        score = peak.score
        if self._near_section(at):
            score = min(1.0, score + 0.15)
        self._peak_cache.append(
            {
                "at": round(at, 2),
                "end": round(max(at + 0.5, end), 2),
                "score": round(score, 3),
                "kind": "drop",
                "level_db": round(float(peak.level_db), 1),
            }
        )
        self._peak_cache.sort(key=lambda entry: float(entry.get("at") or 0))
        self._save_analysis()

    def _already_fired(self, at: float) -> bool:
        return any(abs(at - fired) < 2.5 for fired in self._peak_fired)

    async def _fire_due_peaks(self, position: float) -> None:
        if not self._peak_replay:
            return
        max_peaks = max(1, int(self.cfg.peaks.max_peaks))
        for item in list(self._peak_replay):
            if self._peak_flashes >= max_peaks:
                return
            try:
                at = float(item.get("at") or 0.0)
                end = float(item.get("end") or 0.0)
            except (TypeError, ValueError):
                continue
            # Eski önbellekteki uzun aralıkları da güncel süre sınırına çek.
            max_len = max(1.0, float(self.cfg.peaks.max_peak_s))
            end = min(end, at + max_len)
            if end <= at:
                continue
            key = round(at, 2)
            if key in self._peak_fired or self._in_intro(at):
                continue
            if position < at or position >= end:
                continue
            remaining = end - position
            if remaining < 0.8:
                continue
            self._peak_fired.add(key)
            self._peak_flashes += 1
            await self._broadcast_peak(
                at,
                float(item.get("score") or 0.5),
                duration=remaining,
            )

    def _abort_live_peaks(self) -> None:
        """Şarkı değişimi, seek veya duraklatma sırasında açık efekti kapat."""
        if not self._live_open:
            return
        starts = list(self._live_open)
        self._live_open.clear()
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        asyncio.create_task(self._end_live_peaks(starts))

    async def _end_live_peaks(self, starts: list[float]) -> None:
        for at in starts:
            await self._broadcast_peak_end(at, at)

    def _near_section(self, at: float) -> bool:
        return any(abs(at - start) <= 2.0 for start in self._peak_sections)

    async def test_peak(self) -> None:
        at = self._clock.current() if self._track is not None else 0.0
        await self._broadcast_peak(at, 1.0, duration=2.8)

    def note_client_message(self, message: dict) -> None:
        kind = str(message.get("type") or "")
        if kind == "hello":
            self._peak_meta["client"] = message
            log.info("duvar kağıdı bağlandı: %s", message)
        elif kind == "peak_ack":
            self._peak_meta["ack"] = message
            log.info("zirve istemcide çizildi: %s", message)

    async def _broadcast_peak(
        self, at: float, score: float, duration: float | None = None
    ) -> None:
        suffix = f" süre={duration:.1f} sn" if duration is not None else ""
        log.info("zirve başladı: at=%.1f score=%.2f%s", at, score, suffix)
        payload = {
            "type": "peak",
            "kind": "drop",
            "at": round(at, 2),
            "score": round(score, 3),
            "palette": list(self._mood.get("palette") or []),
            "fallback": [
                self.cfg.peaks.fallback_color,
                self.cfg.peaks.accent_color,
            ],
            "ts": round(time.time(), 3),
        }
        if duration is not None:
            payload["duration"] = round(max(0.5, float(duration)), 2)
        self._peak_meta["count"] = len(self._peak_cache)
        self._peak_meta["last"] = payload
        await self.hub.broadcast(payload)

    async def _broadcast_peak_end(self, at: float, end: float) -> None:
        log.info("zirve kapandı: at=%.1f end=%.1f", at, end)
        payload = {
            "type": "peak_end",
            "at": round(at, 2),
            "end": round(max(at, end), 2),
            "ts": round(time.time(), 3),
        }
        self._peak_meta["last_end"] = payload
        await self.hub.broadcast(payload)

    def _save_analysis(self) -> None:
        if not self._track_key or not self._peak_cache:
            return
        duration = float(getattr(self._track, "duration", 0.0) or 0.0)
        try:
            self.db.put_analysis(
                self._track_key, ANALYZER_VERSION, duration, self._peak_cache
            )
        except Exception:
            log.warning("zirve önbelleği yazılamadı", exc_info=True)

    def _peaks_state(self) -> dict:
        meta = dict(self._peak_meta)
        meta["count"] = len(self._peak_cache)
        if self._audio is not None:
            meta["active"] = bool(self._audio.status.get("running"))
            meta["error"] = self._audio.status.get("error", "")
            meta["frames"] = int(self._audio.status.get("frames", 0))
            meta["level"] = self._audio.status.get("level")
            meta["detector"] = self._audio.status.get("detector")
        return meta

    # -- fotoğraf akışı --------------------------------------------------
    def _cancel_photos(self) -> None:
        if self._photos_task is not None:
            self._photos_task.cancel()
            self._photos_task = None

    def _schedule_photos(self) -> None:
        self._cancel_photos()
        if not self._lines:
            return
        self._photo_sig = self.matcher.signature()
        self._photos_task = asyncio.create_task(self._load_photos(), name="photos")

    def _maybe_refresh_photos(self) -> None:
        """Sunucu açıkken yeniden indeksleme yapılırsa akışı kendiliğinden tazele."""
        if self._track_key is None or not self._lines:
            return
        now = time.monotonic()
        if now - self._photo_watch < 20.0:
            return
        self._photo_watch = now
        signature = self.matcher.signature()
        if self._photo_sig is None:
            self._photo_sig = signature
            return
        if signature != self._photo_sig:
            self._photo_sig = signature
            log.info("fotoğraf arşivi değişti; akış yenileniyor")
            self._schedule_photos()

    async def _load_photos(self) -> None:
        key = self._track_key
        lines = list(self._lines)
        if key is None or not lines:
            return
        try:
            def work() -> list[dict]:
                if not self.matcher.refresh():
                    return []
                return self.matcher.build_for_track(key, lines)

            storyboard = await asyncio.to_thread(work)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("fotoğraf akışı hazırlanamadı")
            return

        if key != self._track_key:
            return
        self._storyboard = storyboard
        if storyboard:
            log.info("fotoğraf akışı hazır: %d satır", len(storyboard))
        else:
            log.info("fotoğraf akışı yok (indeks bekleniyor)")

    def _build_state(self, snapshot: TrackSnapshot, position: float) -> dict:
        line, previous, following = _find_line(self._lines, position)
        photo = None
        mood = self._mood
        entry = None
        if self._storyboard:
            if line is not None:
                index = int(line.get("index", -1))
                if 0 <= index < len(self._storyboard):
                    entry = self._storyboard[index]
            else:
                # Söz başlamadan önce de ilk fotoğrafı göster (intro/outro).
                entry = next(
                    (item for item in self._storyboard if not item.get("hold")),
                    self._storyboard[0],
                )
        if entry is not None:
            descriptor = self.matcher.describe(entry["photo_id"])
            if descriptor:
                meta_parts = []
                for value in (
                    descriptor.get("place"),
                    descriptor.get("time_of_day"),
                    descriptor.get("weather"),
                ):
                    text = str(value or "").strip()
                    if text and text.casefold() not in {"belirsiz", "unknown"} and text not in meta_parts:
                        meta_parts.append(text)
                photo = {
                    "id": descriptor["id"],
                    "url": descriptor["url"],
                    "caption": descriptor["caption"],
                    "meta": " · ".join(meta_parts[:3]),
                    "fit": descriptor.get("fit", "cover"),
                    "score": entry.get("score", 0.0),
                }
                mood = {
                    **mood,
                    "palette": photo_palette(descriptor["palette"], mood["palette"]),
                    "source": "photo",
                }

        peaks_meta = self._peaks_state()

        return {
            "type": "state",
            "ts": round(time.time(), 3),
            "track": {
                "key": snapshot.key,
                "title": snapshot.title,
                "artist": snapshot.artist,
                "album": snapshot.album,
                "duration": round(snapshot.duration, 2),
                "position": round(position, 2),
                "playing": snapshot.playing,
                "app_id": snapshot.app_id,
            },
            "line": line,
            "prev": previous,
            "next": following,
            "lyrics": dict(self._lyrics_meta),
            "mood": mood,
            "photo": photo,
            "peaks": peaks_meta,
        }

    async def _publish(self, state: dict) -> None:
        is_idle = state.get("track") is None
        if is_idle and self._was_idle:
            self.state = state
            return
        self._was_idle = is_idle
        self.state = state
        await self.hub.broadcast(state)
