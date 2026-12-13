from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from .config import Config
from .db import Database
from .lrc import Line, parse_lrc
from .util import clean_title, norm, track_key

log = logging.getLogger(__name__)

_MISS_TTL = 24 * 60 * 60


@dataclass
class LyricsResult:
    lines: list[Line] = field(default_factory=list)
    source: str = "none"
    synced: bool = False
    plain: str = ""
    status: str = "none"  # ready | plain | none | loading | error


class LyricsService:
    """Önce yerel .lrc, sonra LRCLIB (senkron sözler)."""

    def __init__(self, cfg: Config, db: Database):
        self.cfg = cfg
        self.db = db
        self._http: httpx.AsyncClient | None = None

    async def aclose(self) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(
                timeout=self.cfg.lyrics.timeout,
                headers={"User-Agent": "Versekare/0.1 (local)"},
                follow_redirects=True,
            )
        return self._http

    async def get(
        self,
        artist: str,
        title: str,
        album: str = "",
        duration: float = 0.0,
        *,
        force: bool = False,
    ) -> LyricsResult:
        title = clean_title(title)
        key = track_key(artist, title)

        local = self._find_local(artist, title)
        if local is not None:
            text = self._read_text(local)
            lines = parse_lrc(text)
            if lines:
                log.info("yerel söz bulundu: %s", local.name)
                return LyricsResult(lines=lines, source=f"local:{local.name}", synced=True, status="ready")

        if not force:
            cached = self.db.get_lyrics(key)
            if cached:
                if cached["found"] and cached["synced"] and cached["text"]:
                    lines = parse_lrc(cached["text"])
                    if lines:
                        return LyricsResult(
                            lines=lines,
                            source=cached["source"] or "cache",
                            synced=True,
                            status="ready",
                        )
                if cached["found"] and cached["text"]:
                    return LyricsResult(
                        source=cached["source"] or "cache",
                        synced=False,
                        plain=cached["text"],
                        status="plain",
                    )
                if time.time() - (cached["fetched_at"] or 0) < _MISS_TTL:
                    return LyricsResult(status="none")

        if not self.cfg.lyrics.allow_online:
            return LyricsResult(status="none")

        try:
            result = await self._fetch_lrclib(artist, title, album, duration)
        except Exception:
            log.warning("LRCLIB isteği başarısız", exc_info=True)
            return LyricsResult(status="error")

        if result is None:
            self.db.put_lyrics(key, None, "lrclib", synced=False, found=False)
            return LyricsResult(status="none")

        if result.synced:
            raw = "\n".join(f"[{int(l.start // 60):02d}:{l.start % 60:05.2f}] {l.text}" for l in result.lines)
            self.db.put_lyrics(key, raw, result.source, synced=True, found=True)
        else:
            self.db.put_lyrics(key, result.plain, result.source, synced=False, found=bool(result.plain))
        return result

    # -- yerel ----------------------------------------------------------
    def _find_local(self, artist: str, title: str) -> Path | None:
        folder = self.cfg.paths.lyrics_dir
        if not folder.exists():
            return None
        want_title = norm(title)
        want_artist = norm(artist)
        best: Path | None = None
        best_score = 0
        try:
            files = list(folder.glob("*.lrc"))
        except OSError:
            return None

        for path in files:
            stem = norm(path.stem)
            if not stem:
                continue
            score = 0
            if want_title:
                if want_title == stem:
                    score += 8
                elif want_title in stem:
                    score += 5
                else:
                    tokens = [t for t in want_title.split() if len(t) > 2]
                    if tokens and all(t in stem for t in tokens):
                        score += 3
            if want_artist:
                if want_artist in stem:
                    score += 3
                elif any(t in stem for t in want_artist.split() if len(t) > 2):
                    score += 1
            if score > best_score:
                best_score = score
                best = path

        return best if best_score >= 4 else None

    @staticmethod
    def _read_text(path: Path) -> str:
        for encoding in ("utf-8-sig", "utf-8", "cp1254", "latin-1"):
            try:
                return path.read_text(encoding=encoding)
            except UnicodeDecodeError:
                continue
            except OSError:
                return ""
        return ""

    # -- LRCLIB ---------------------------------------------------------
    async def _fetch_lrclib(
        self, artist: str, title: str, album: str, duration: float
    ) -> LyricsResult | None:
        base = self.cfg.lyrics.lrclib_base.rstrip("/")
        client = self._client()

        params: dict[str, str] = {"track_name": title, "artist_name": artist}
        if album:
            params["album_name"] = album
        if duration > 10:
            params["duration"] = str(int(round(duration)))

        try:
            response = await client.get(f"{base}/api/get", params=params)
            if response.status_code == 200:
                found = self._from_record(response.json())
                if found is not None:
                    return found
        except httpx.HTTPError:
            log.debug("LRCLIB /api/get hatası", exc_info=True)

        for search_params in (
            {"track_name": title, "artist_name": artist},
            {"q": f"{artist} {title}".strip()},
        ):
            try:
                response = await client.get(f"{base}/api/search", params=search_params)
                if response.status_code != 200:
                    continue
                records = response.json()
                if not isinstance(records, list) or not records:
                    continue
                record = self._pick_record(records, duration)
                found = self._from_record(record)
                if found is not None:
                    return found
            except (httpx.HTTPError, ValueError):
                log.debug("LRCLIB arama hatası", exc_info=True)

        return None

    @staticmethod
    def _pick_record(records: list[dict], duration: float) -> dict:
        def score(record: dict) -> tuple[float, float]:
            synced = 1 if record.get("syncedLyrics") else 0
            distance = abs((record.get("duration") or 0) - duration) if duration else 0
            return (synced, -distance)

        return max(records, key=score)

    @staticmethod
    def _from_record(record: dict) -> LyricsResult | None:
        synced_text = record.get("syncedLyrics")
        plain_text = record.get("plainLyrics") or ""
        if synced_text:
            lines = parse_lrc(synced_text)
            if lines:
                return LyricsResult(
                    lines=lines,
                    source="lrclib",
                    synced=True,
                    plain=plain_text,
                    status="ready",
                )
        if plain_text:
            return LyricsResult(
                source="lrclib-plain",
                synced=False,
                plain=plain_text,
                status="plain",
            )
        return None
