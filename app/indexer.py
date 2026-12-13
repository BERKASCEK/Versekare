from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from PIL import Image, ImageOps

from .config import Config
from .db import Database
from .embeddings import Embedder
from .vision import VisionModel

log = logging.getLogger(__name__)

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


@dataclass
class IndexStats:
    total: int = 0
    scanned: int = 0
    skipped: int = 0
    indexed: int = 0
    failed: int = 0
    removed: int = 0
    seconds: float = 0.0
    errors: list[str] = field(default_factory=list)


def _values(row: dict, key: str) -> list[str]:
    raw = row.get(key)
    if not raw:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(value) for value in raw if str(value).strip()]
    try:
        values = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return [str(raw)]
    if isinstance(values, str):
        return [values]
    if isinstance(values, list):
        return [str(value) for value in values if str(value).strip()]
    return []


def photo_text(row: dict, kind: str = "scene") -> str:
    """Gömme için fotoğrafın metin temsili.

    'scene' sahneyi/atmosferi, 'hook' ise sözlerde karşılık gelebilecek
    somut imgeleri öne çıkarır; iki vektör birlikte kullanılır.
    """
    parts: list[str] = []
    if kind == "hook":
        parts.append(str(row.get("caption") or ""))
        for key in ("lyric_hooks", "symbols", "tags", "mood"):
            parts.extend(_values(row, key))
    else:
        parts.append(str(row.get("description") or row.get("caption") or ""))
        for key in ("place", "time_of_day", "weather", "season", "light"):
            if row.get(key):
                parts.append(str(row[key]))
        for key in ("subjects", "actions", "colors", "mood"):
            parts.extend(_values(row, key))
        if row.get("setting"):
            parts.append(str(row["setting"]))

    unique: list[str] = []
    seen: set[str] = set()
    for part in parts:
        text = str(part).strip()
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            unique.append(text)
    return " . ".join(unique) or "photo"


def _dhash(image: Image.Image, size: int = 8) -> str:
    small = image.convert("L").resize((size + 1, size), Image.LANCZOS)
    pixels = list(small.getdata())
    bits = 0
    for row in range(size):
        for col in range(size):
            left = pixels[row * (size + 1) + col]
            right = pixels[row * (size + 1) + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return f"{bits:016x}"


def _palette(image: Image.Image, count: int = 4) -> list[str]:
    small = image.convert("RGB").resize((96, 96), Image.LANCZOS)
    quantized = small.quantize(colors=count, method=Image.MEDIANCUT)
    palette = quantized.getpalette() or []
    counts = sorted(quantized.getcolors() or [], reverse=True)
    colors: list[str] = []
    for _, index in counts[:count]:
        base = index * 3
        if base + 2 >= len(palette):
            continue
        red, green, blue = palette[base : base + 3]
        colors.append(f"#{red:02x}{green:02x}{blue:02x}")
    return colors or ["#4f7cff", "#b45cff", "#2bd1c4"]


def _thumbnail(image: Image.Image, target: Path, max_px: int = 1600) -> None:
    thumb = image.copy()
    thumb.thumbnail((max_px, max_px), Image.LANCZOS)
    target.parent.mkdir(parents=True, exist_ok=True)
    thumb.save(target, format="JPEG", quality=84, optimize=True, progressive=True)


class PhotoIndexer:
    def __init__(
        self,
        cfg: Config,
        db: Database,
        *,
        model: str | None = None,
        vision: VisionModel | None = None,
        language: str | None = None,
    ):
        self.cfg = cfg
        self.db = db
        self.vision = vision or VisionModel(cfg.ollama, model=model, language=language)
        self.embedder = Embedder(
            cfg.embedding.model,
            providers=cfg.embedding.providers,
            dim=cfg.embedding.dim,
        )
        self.thumbs_dir = cfg.paths.data_dir / "thumbs"

    def discover(self) -> list[Path]:
        root = self.cfg.paths.photos_dir
        if not root.exists():
            log.warning("fotoğraf klasörü yok: %s", root)
            return []
        files = [
            path
            for path in root.rglob("*")
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
        ]
        files.sort(key=lambda p: p.name.lower())
        return files

    def run(
        self,
        *,
        force: bool = False,
        limit: int | None = None,
        prune: bool = True,
        on_progress: Callable[[int, int, Path, str], None] | None = None,
    ) -> IndexStats:
        started = time.monotonic()
        files = self.discover()
        if limit is not None:
            files = files[:limit]

        stats = IndexStats(total=len(files))
        pending_embedding: list[int] = []
        embedded_ids = self._embedding_ids()

        for position, path in enumerate(files, start=1):
            stats.scanned += 1
            try:
                stat = path.stat()
            except OSError as error:
                stats.failed += 1
                stats.errors.append(f"{path.name}: {error}")
                continue

            if not force and self.db.photo_is_current(str(path), stat.st_mtime, stat.st_size):
                row = self.db.get_photo_by_path(str(path))
                if row:
                    if row["id"] in embedded_ids:
                        stats.skipped += 1
                        if on_progress:
                            on_progress(position, len(files), path, "skipped")
                        continue
                    pending_embedding.append(int(row["id"]))
                    stats.skipped += 1
                    if on_progress:
                        on_progress(position, len(files), path, "embeddings missing")
                    continue

            if on_progress:
                on_progress(position, len(files), path, "analyzing")
            try:
                photo_id = self._index_one(path, stat.st_mtime, stat.st_size)
            except Exception as error:  # noqa: BLE001
                log.exception("indeksleme hatası: %s", path)
                self.db.set_photo_error(str(path), stat.st_mtime, stat.st_size, str(error))
                stats.failed += 1
                stats.errors.append(f"{path.name}: {error}")
                if on_progress:
                    on_progress(position, len(files), path, "error")
                continue

            stats.indexed += 1
            if on_progress:
                on_progress(position, len(files), path, "done")
            # Gömmeyi hemen kaydet: son adımda çökme olursa emek kaybolmasın.
            try:
                self._embed_photos([photo_id])
            except Exception as error:  # noqa: BLE001
                log.exception("gömme hatası: %s", path)
                stats.errors.append(f"{path.name} embedding: {error}")
                pending_embedding.append(photo_id)

        if pending_embedding:
            try:
                self._embed_photos(pending_embedding)
            except Exception as error:  # noqa: BLE001
                log.exception("eksik gömmeler hesaplanamadı")
                stats.errors.append(f"embedding: {error}")

        if prune and files:
            stats.removed = self.db.delete_photos_except([str(path) for path in files])
        elif prune:
            log.warning("fotoğraf bulunamadı; eski kayıtlar silinmedi")

        stats.seconds = round(time.monotonic() - started, 1)
        return stats

    def _embedding_ids(self) -> set[int]:
        return self.db.embedding_ready_ids(("scene", "hook"))

    def _index_one(self, path: Path, mtime: float, size: int) -> int:
        with Image.open(path) as raw:
            image = ImageOps.exif_transpose(raw).convert("RGB")
            width, height = image.size
            phash = _dhash(image)
            palette = _palette(image)

        analysis = self.vision.analyze(path)
        photo_id = self.db.put_photo(
            str(path),
            mtime,
            size,
            width=width,
            height=height,
            caption=analysis.get("caption", ""),
            description=analysis.get("description", ""),
            subjects=analysis.get("subjects", []),
            actions=analysis.get("actions", []),
            place=analysis.get("place", ""),
            time_of_day=analysis.get("time_of_day", ""),
            weather=analysis.get("weather", ""),
            season=analysis.get("season", ""),
            light=analysis.get("light", ""),
            colors=analysis.get("colors", []),
            symbols=analysis.get("symbols", []),
            lyric_hooks=analysis.get("lyric_hooks", []),
            tags=analysis.get("tags", []),
            mood=analysis.get("mood", []),
            setting=analysis.get("setting", ""),
            palette=palette,
            phash=phash,
        )
        _thumbnail(image, self.thumbs_dir / f"{photo_id}.jpg")
        summary = analysis.get("caption") or analysis.get("description") or ""
        log.info("indekslendi: %s — %s", path.name, summary[:70])
        return photo_id

    def _embed_photos(self, photo_ids: list[int]) -> None:
        rows: list[dict] = []
        ids: list[int] = []
        for photo_id in photo_ids:
            row = self.db.get_photo(photo_id)
            if not row:
                continue
            rows.append(row)
            ids.append(photo_id)
        if not rows:
            return

        log.debug("%d fotoğraf için sahne + imge gömmesi hesaplanıyor", len(rows))
        scenes = self.embedder.embed([photo_text(row, "scene") for row in rows])
        hooks = self.embedder.embed([photo_text(row, "hook") for row in rows])
        for photo_id, scene, hook in zip(ids, scenes, hooks):
            self.db.put_embedding(photo_id, scene.tolist(), "scene")
            self.db.put_embedding(photo_id, hook.tolist(), "hook")
        log.debug("gömmeler kaydedildi")


def file_signature(path: Path) -> str:
    stat = path.stat()
    raw = f"{path}:{stat.st_mtime}:{stat.st_size}".encode("utf-8")
    return hashlib.sha1(raw).hexdigest()
