from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Sequence

_SCHEMA = """
CREATE TABLE IF NOT EXISTS lyrics_cache (
    track_key  TEXT PRIMARY KEY,
    text       TEXT,
    source     TEXT,
    synced     INTEGER NOT NULL DEFAULT 0,
    found      INTEGER NOT NULL DEFAULT 0,
    fetched_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS photos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    path        TEXT UNIQUE NOT NULL,
    mtime       REAL NOT NULL,
    size        INTEGER NOT NULL,
    width       INTEGER,
    height      INTEGER,
    caption     TEXT,
    description TEXT,
    subjects    TEXT,
    actions     TEXT,
    place       TEXT,
    time_of_day TEXT,
    weather     TEXT,
    season      TEXT,
    light       TEXT,
    colors      TEXT,
    symbols     TEXT,
    lyric_hooks TEXT,
    tags        TEXT,
    palette     TEXT,
    mood        TEXT,
    setting     TEXT,
    phash       TEXT,
    indexed_at  REAL,
    fit         TEXT NOT NULL DEFAULT 'cover',
    error       TEXT
);

CREATE TABLE IF NOT EXISTS photo_embeddings (
    photo_id INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    kind     TEXT NOT NULL DEFAULT 'scene',
    dim      INTEGER NOT NULL,
    vector   BLOB NOT NULL,
    PRIMARY KEY (photo_id, kind)
);

CREATE TABLE IF NOT EXISTS storyboards (
    track_key  TEXT PRIMARY KEY,
    payload    TEXT NOT NULL,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS track_analysis (
    track_key        TEXT PRIMARY KEY,
    analyzer_version INTEGER NOT NULL,
    duration         REAL NOT NULL DEFAULT 0,
    peaks            TEXT NOT NULL,
    created_at       REAL NOT NULL
);
"""

FIT_VALUES = ("cover", "contain")


def normalize_fit(value: object) -> str:
    text = str(value or "").strip().lower()
    return text if text in FIT_VALUES else "cover"


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(_SCHEMA)
            self._migrate()
            self._conn.commit()

    def _migrate(self) -> None:
        rich_columns = (
            ("description", "TEXT"),
            ("subjects", "TEXT"),
            ("actions", "TEXT"),
            ("place", "TEXT"),
            ("time_of_day", "TEXT"),
            ("weather", "TEXT"),
            ("season", "TEXT"),
            ("light", "TEXT"),
            ("colors", "TEXT"),
            ("symbols", "TEXT"),
            ("lyric_hooks", "TEXT"),
        )
        cols = {row["name"] for row in self._conn.execute("PRAGMA table_info(photos)")}
        for name, decl in (
            ("mood", "TEXT"),
            ("setting", "TEXT"),
            ("fit", "TEXT NOT NULL DEFAULT 'cover'"),
            *rich_columns,
        ):
            if name not in cols:
                self._conn.execute(f"ALTER TABLE photos ADD COLUMN {name} {decl}")

        # Eski otomatik seçimleri tam ekrana çevir; sığdır yalnızca elle seçilir.
        self._conn.execute(
            "UPDATE photos SET fit = 'cover' WHERE fit IS NULL OR fit = 'auto'"
        )

        # Eski tek vektörlü tabloyu sahne + imge olmak üzere iki tür vektöre taşı.
        embedding_cols = {
            row["name"] for row in self._conn.execute("PRAGMA table_info(photo_embeddings)")
        }
        if "kind" not in embedding_cols:
            self._conn.execute("DROP TABLE IF EXISTS photo_embeddings_legacy")
            self._conn.execute(
                "ALTER TABLE photo_embeddings RENAME TO photo_embeddings_legacy"
            )
            self._conn.execute(
                """
                CREATE TABLE photo_embeddings (
                    photo_id INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
                    kind     TEXT NOT NULL DEFAULT 'scene',
                    dim      INTEGER NOT NULL,
                    vector   BLOB NOT NULL,
                    PRIMARY KEY (photo_id, kind)
                )
                """
            )
            self._conn.execute(
                """
                INSERT INTO photo_embeddings (photo_id, kind, dim, vector)
                SELECT photo_id, 'scene', dim, vector FROM photo_embeddings_legacy
                """
            )
            self._conn.execute("DROP TABLE photo_embeddings_legacy")

    # -- lyrics ---------------------------------------------------------
    def get_lyrics(self, track_key: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM lyrics_cache WHERE track_key = ?", (track_key,)
            ).fetchone()
        return dict(row) if row else None

    def put_lyrics(
        self,
        track_key: str,
        text: str | None,
        source: str,
        *,
        synced: bool,
        found: bool,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO lyrics_cache (track_key, text, source, synced, found, fetched_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(track_key) DO UPDATE SET
                    text=excluded.text,
                    source=excluded.source,
                    synced=excluded.synced,
                    found=excluded.found,
                    fetched_at=excluded.fetched_at
                """,
                (track_key, text, source, int(synced), int(found), time.time()),
            )
            self._conn.commit()

    # -- analiz ---------------------------------------------------------
    def get_analysis(self, track_key: str, version: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM track_analysis WHERE track_key = ?", (track_key,)
            ).fetchone()
        if not row or int(row["analyzer_version"]) != int(version):
            return None
        try:
            peaks = json.loads(row["peaks"] or "[]")
        except (TypeError, json.JSONDecodeError):
            return None
        if not isinstance(peaks, list):
            return None
        return {
            "track_key": row["track_key"],
            "duration": float(row["duration"] or 0.0),
            "peaks": peaks,
            "created_at": float(row["created_at"] or 0.0),
        }

    def put_analysis(
        self,
        track_key: str,
        version: int,
        duration: float,
        peaks: list[dict],
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO track_analysis
                    (track_key, analyzer_version, duration, peaks, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(track_key) DO UPDATE SET
                    analyzer_version=excluded.analyzer_version,
                    duration=excluded.duration,
                    peaks=excluded.peaks,
                    created_at=excluded.created_at
                """,
                (
                    track_key,
                    int(version),
                    float(duration or 0.0),
                    json.dumps(peaks, ensure_ascii=False),
                    time.time(),
                ),
            )
            self._conn.commit()

    # -- storyboards ----------------------------------------------------
    def get_storyboard(self, track_key: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload FROM storyboards WHERE track_key = ?", (track_key,)
            ).fetchone()
        if not row:
            return None
        try:
            return json.loads(row["payload"])
        except json.JSONDecodeError:
            return None

    def put_storyboard(self, track_key: str, payload: dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO storyboards (track_key, payload, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(track_key) DO UPDATE SET
                    payload=excluded.payload,
                    created_at=excluded.created_at
                """,
                (track_key, json.dumps(payload, ensure_ascii=False), time.time()),
            )
            self._conn.commit()

    # -- photos ---------------------------------------------------------
    def get_photo_by_path(self, path: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM photos WHERE path = ?", (path,)
            ).fetchone()
        return dict(row) if row else None

    def get_photo(self, photo_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM photos WHERE id = ?", (photo_id,)
            ).fetchone()
        return dict(row) if row else None

    def photo_is_current(self, path: str, mtime: float, size: int) -> bool:
        row = self.get_photo_by_path(path)
        if not row or row.get("error"):
            return False
        return abs(float(row["mtime"]) - float(mtime)) < 1e-6 and int(row["size"]) == int(size)

    def put_photo(
        self,
        path: str,
        mtime: float,
        size: int,
        *,
        width: int | None = None,
        height: int | None = None,
        caption: str | None = None,
        description: str | None = None,
        subjects: list[str] | None = None,
        actions: list[str] | None = None,
        place: str | None = None,
        time_of_day: str | None = None,
        weather: str | None = None,
        season: str | None = None,
        light: str | None = None,
        colors: list[str] | None = None,
        symbols: list[str] | None = None,
        lyric_hooks: list[str] | None = None,
        tags: list[str] | None = None,
        mood: list[str] | None = None,
        setting: str | None = None,
        palette: list[str] | None = None,
        phash: str | None = None,
        error: str | None = None,
    ) -> int:
        def encoded(value: list[str] | None) -> str | None:
            return json.dumps(value, ensure_ascii=False) if value is not None else None

        params = {
            "path": path,
            "mtime": mtime,
            "size": size,
            "width": width,
            "height": height,
            "caption": caption,
            "description": description,
            "subjects": encoded(subjects),
            "actions": encoded(actions),
            "place": place,
            "time_of_day": time_of_day,
            "weather": weather,
            "season": season,
            "light": light,
            "colors": encoded(colors),
            "symbols": encoded(symbols),
            "lyric_hooks": encoded(lyric_hooks),
            "tags": encoded(tags),
            "palette": encoded(palette),
            "mood": encoded(mood),
            "setting": setting,
            "phash": phash,
            "indexed_at": time.time() if error is None else None,
            "error": error,
        }
        columns = ", ".join(params)
        placeholders = ", ".join(f":{key}" for key in params)
        updates = ", ".join(
            f"{key}=excluded.{key}" for key in params if key != "path"
        )
        with self._lock:
            self._conn.execute(
                f"""
                INSERT INTO photos ({columns})
                VALUES ({placeholders})
                ON CONFLICT(path) DO UPDATE SET {updates}
                """,
                params,
            )
            row = self._conn.execute(
                "SELECT id FROM photos WHERE path = ?", (path,)
            ).fetchone()
            self._conn.commit()
        return int(row["id"])

    def set_photo_error(self, path: str, mtime: float, size: int, error: str) -> int:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO photos (path, mtime, size, error)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    mtime=excluded.mtime,
                    size=excluded.size,
                    error=excluded.error
                """,
                (path, mtime, size, error[:500]),
            )
            row = self._conn.execute(
                "SELECT id FROM photos WHERE path = ?", (path,)
            ).fetchone()
            self._conn.commit()
        return int(row["id"])

    def list_photos(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM photos ORDER BY id"
            ).fetchall()
        return [dict(row) for row in rows]

    def set_photo_fit(self, photo_id: int, fit: str) -> bool:
        value = normalize_fit(fit)
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE photos SET fit = ? WHERE id = ?", (value, photo_id)
            )
            self._conn.commit()
        return cursor.rowcount > 0

    def set_photos_fit(self, photo_ids: Sequence[int], fit: str) -> int:
        value = normalize_fit(fit)
        ids = [int(photo_id) for photo_id in photo_ids]
        if not ids:
            return 0
        marks = ", ".join("?" for _ in ids)
        with self._lock:
            cursor = self._conn.execute(
                f"UPDATE photos SET fit = ? WHERE id IN ({marks})",
                (value, *ids),
            )
            self._conn.commit()
        return cursor.rowcount

    def count_photos(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS n FROM photos").fetchone()
        return int(row["n"])

    def put_embedding(
        self, photo_id: int, vector: Sequence[float], kind: str = "scene"
    ) -> None:
        import array

        blob = array.array("f", (float(v) for v in vector)).tobytes()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO photo_embeddings (photo_id, kind, dim, vector)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(photo_id, kind) DO UPDATE SET
                    dim=excluded.dim,
                    vector=excluded.vector
                """,
                (photo_id, kind, len(vector), blob),
            )
            self._conn.commit()

    def load_embeddings(self, kind: str = "scene") -> list[tuple[int, list[float]]]:
        import array

        with self._lock:
            rows = self._conn.execute(
                """
                SELECT e.photo_id, e.vector
                FROM photo_embeddings e
                JOIN photos p ON p.id = e.photo_id
                WHERE p.error IS NULL AND e.kind = ?
                ORDER BY e.photo_id
                """,
                (kind,),
            ).fetchall()
        result: list[tuple[int, list[float]]] = []
        for row in rows:
            vec = array.array("f")
            vec.frombytes(row["vector"])
            result.append((int(row["photo_id"]), vec.tolist()))
        return result

    def embedding_ready_ids(self, kinds: Sequence[str] = ("scene", "hook")) -> set[int]:
        wanted = tuple(dict.fromkeys(kinds))
        if not wanted:
            return set()
        marks = ", ".join("?" for _ in wanted)
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT photo_id
                FROM photo_embeddings
                WHERE kind IN ({marks})
                GROUP BY photo_id
                HAVING COUNT(DISTINCT kind) = ?
                """,
                (*wanted, len(wanted)),
            ).fetchall()
        return {int(row["photo_id"]) for row in rows}

    def embedding_counts(self) -> dict[str, int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT kind, COUNT(*) AS n FROM photo_embeddings GROUP BY kind"
            ).fetchall()
        return {str(row["kind"]): int(row["n"]) for row in rows}

    def delete_photos_except(self, paths: list[str]) -> int:
        keep = set(paths)
        removed = 0
        with self._lock:
            rows = self._conn.execute("SELECT id, path FROM photos").fetchall()
            for row in rows:
                if row["path"] in keep:
                    continue
                self._conn.execute("DELETE FROM photo_embeddings WHERE photo_id = ?", (row["id"],))
                self._conn.execute("DELETE FROM photos WHERE id = ?", (row["id"],))
                removed += 1
            self._conn.commit()
        return removed

    def close(self) -> None:
        with self._lock:
            self._conn.close()
