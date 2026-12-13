from __future__ import annotations

import hashlib
import json
import logging
import re
import unicodedata

import numpy as np

from .config import Config
from .db import Database, normalize_fit
from .embeddings import Embedder, l2_normalize

log = logging.getLogger(__name__)

MATCHER_VERSION = 4

# Sahne (atmosfer) ve imge (söz kancaları) vektörlerinin ağırlıkları.
SCENE_WEIGHT = 0.55
HOOK_WEIGHT = 0.45
# Söz satırındaki kelimelerin fotoğraf etiketleriyle örtüşmesine verilen ağırlık.
LEXICAL_WEIGHT = 0.28

# Bağlam yumuşatma: komşu satırlar ve şarkı teması. Yüksek değerler bütün
# satırları şarkının ortalamasına yaklaştırıp tek bir "genel" fotoğrafın
# her satırı kazanmasına yol açıyor; bu yüzden ölçülü tutuluyor.
NEIGHBOR_WEIGHT = 0.40
THEME_WEIGHT = 0.20

# Seçim çeşitliliği: bir fotoğraf şarkı başına en fazla bu kadar seçilir,
# kullanım arttıkça ceza büyür ve son satırlarda tekrar cezalandırılır.
MAX_USES_PER_PHOTO = 2
USAGE_PENALTY = 0.08
REUSE_WINDOW = 8
REUSE_PENALTY = 0.18

# Şarkılar arası çeşitlilik: son birkaç şarkıda sık kullanılan fotoğraflar
# yeni şarkıda hafifçe geri plana düşer; böylece aynı 20 fotoğraf dönüp durmaz.
HISTORY_TRACKS = 3
HISTORY_WEIGHT = 0.5
HISTORY_CAP = 2

_TR = str.maketrans(
    {
        "ı": "i",
        "ş": "s",
        "ğ": "g",
        "ü": "u",
        "ö": "o",
        "ç": "c",
        "â": "a",
        "î": "i",
        "û": "u",
    }
)
_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
_SUFFIXES = (
    "larla",
    "lerle",
    "lari",
    "leri",
    "lar",
    "ler",
    "nin",
    "nun",
    "nda",
    "nde",
    "dan",
    "den",
    "tan",
    "ten",
    "da",
    "de",
    "ta",
    "te",
    "ya",
    "ye",
    "yi",
    "yu",
    "in",
    "un",
    "si",
    "su",
    "ca",
    "ce",
    "li",
    "lu",
    "siz",
    "suz",
    "lik",
    "luk",
    "ki",
    "la",
    "le",
    "i",
    "u",
)

_STOPWORDS = {
    # Türkçe işlev kelimeleri
    "ve", "bir", "bu", "su", "o", "da", "de", "ki", "mi", "mu", "icin", "ile",
    "ama", "fakat", "cok", "daha", "en", "gibi", "kadar", "sonra", "once",
    "her", "hic", "ne", "nasil", "neden", "ben", "sen", "biz", "siz", "onlar",
    "beni", "seni", "bana", "sana", "onu", "onun", "senin", "benim", "bizim",
    "sizin", "var", "yok", "olan", "olarak", "ise", "ancak", "yine", "degil",
    "sey", "zaman", "diye", "hem", "veya", "boyunca", "uzere", "hala", "artik",
    "simdi", "burada", "orada", "nerede", "neden", "niye", "hep", "bile",
    # İngilizce işlev kelimeleri
    "the", "and", "you", "your", "yours", "that", "this", "these", "those",
    "with", "for", "from", "are", "was", "were", "have", "has", "had", "not",
    "but", "all", "can", "just", "like", "know", "dont", "im", "its", "to",
    "of", "in", "on", "at", "as", "be", "is", "we", "they", "she", "he", "my",
    "me", "her", "his", "him", "our", "out", "up", "down", "when", "what",
    "who", "why", "how", "will", "would", "could", "should", "been", "being",
    "got", "get", "got", "into", "over", "under", "again", "then", "than",
    "there", "their", "them", "too", "very", "only", "ever", "never", "still",
}


def _fold(value: object) -> str:
    text = str(value or "").casefold().translate(_TR)
    text = unicodedata.normalize("NFKD", text)
    return "".join(char for char in text if not unicodedata.combining(char))


def _stem(token: str) -> str:
    value = token
    for _ in range(2):
        for suffix in _SUFFIXES:
            if value.endswith(suffix) and len(value) - len(suffix) >= 3:
                value = value[: -len(suffix)]
                break
        else:
            break
    if value.endswith("g"):
        value = value[:-1] + "k"
    return value


def _tokens(value: object) -> list[str]:
    text = _fold(value)
    result: list[str] = []
    seen: set[str] = set()
    for raw in _TOKEN_RE.findall(text):
        if len(raw) < 3 or raw in _STOPWORDS:
            continue
        stem = _stem(raw)
        if len(stem) < 3 or stem in _STOPWORDS:
            continue
        if stem not in seen:
            seen.add(stem)
            result.append(stem)
    return result


def _similar(left: str, right: str) -> bool:
    if left == right:
        return True
    if len(left) >= 4 and len(right) >= 4:
        return left.startswith(right) or right.startswith(left)
    return False


def _json_values(row: dict, key: str) -> list[str]:
    raw = row.get(key)
    if not raw:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(value) for value in raw if str(value).strip()]
    try:
        value = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return [str(raw)]
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return []


def _photo_keywords(row: dict) -> dict[str, float]:
    """Fotoğrafın sözlerle kelime düzeyinde örtüşebilecek imgeleri."""
    weights: dict[str, float] = {}

    def add(value: object, weight: float) -> None:
        for token in _tokens(value):
            weights[token] = max(weights.get(token, 0.0), weight)

    for key in ("lyric_hooks", "symbols", "tags", "subjects", "actions", "colors"):
        for value in _json_values(row, key):
            add(value, 1.0)
    for key in ("place", "time_of_day", "weather", "season", "setting"):
        add(row.get(key), 0.95)
    for value in _json_values(row, "mood"):
        add(value, 0.9)
    add(row.get("light"), 0.85)
    add(row.get("caption"), 0.5)
    add(row.get("description"), 0.4)
    return weights


def _lexical_score(text: str, keywords: dict[str, float]) -> float:
    tokens = _tokens(text)
    if not tokens or not keywords:
        return 0.0
    total = 0.0
    for token in tokens:
        weight = keywords.get(token)
        if weight is None:
            for keyword, candidate in keywords.items():
                if _similar(token, keyword):
                    weight = max(weight or 0.0, candidate)
        if weight:
            total += weight
    return min(1.0, total / max(1.0, float(len(tokens))))


def _lines_hash(lines) -> str:
    digest = hashlib.sha1()
    for line in lines:
        digest.update(f"{line.start:.2f}|{line.text or ''}\n".encode("utf-8"))
    return digest.hexdigest()


class PhotoMatcher:
    """Söz satırlarını fotoğraflarla sahne + imge benzerliği üzerinden eşleştirir."""

    def __init__(self, cfg: Config, db: Database):
        self.cfg = cfg
        self.db = db
        self.embedder = Embedder(
            cfg.embedding.model,
            providers=cfg.embedding.providers,
            dim=cfg.embedding.dim,
        )
        self._ids: list[int] = []
        self._rows: dict[int, dict] = {}
        self._keywords: dict[int, dict[str, float]] = {}
        self._scene: np.ndarray | None = None
        self._hooks: np.ndarray | None = None
        self._signature: tuple | None = None

    # -- yükleme --------------------------------------------------------
    def refresh(self, force: bool = False) -> bool:
        photos = [row for row in self.db.list_photos() if not row.get("error")]
        payload = self._signature_payload()
        signature = (
            payload["count"],
            payload["last"],
            payload["ts"],
            payload["algo"],
            tuple(sorted(payload["vectors"].items())),
        )
        if not force and signature == self._signature and self._scene is not None:
            return True

        valid = {row["id"]: row for row in photos}
        scene_rows = {photo_id: vector for photo_id, vector in self.db.load_embeddings("scene")}
        hook_rows = {photo_id: vector for photo_id, vector in self.db.load_embeddings("hook")}
        common = sorted(set(scene_rows) & set(hook_rows) & set(valid))
        if not common:
            self._ids, self._rows, self._keywords = [], {}, {}
            self._scene, self._hooks = None, None
            self._signature = signature
            return False

        dim = len(scene_rows[common[0]])
        ids: list[int] = []
        scene_vectors: list[list[float]] = []
        hook_vectors: list[list[float]] = []
        for photo_id in common:
            scene = scene_rows[photo_id]
            hook = hook_rows[photo_id]
            if len(scene) != dim or len(hook) != dim:
                continue
            ids.append(photo_id)
            scene_vectors.append(scene)
            hook_vectors.append(hook)

        if not ids:
            self._ids, self._rows, self._keywords = [], {}, {}
            self._scene, self._hooks = None, None
            self._signature = signature
            return False

        self._ids = ids
        self._rows = {photo_id: valid[photo_id] for photo_id in ids}
        self._keywords = {
            photo_id: _photo_keywords(valid[photo_id]) for photo_id in ids
        }
        self._scene = l2_normalize(np.asarray(scene_vectors, dtype=np.float32))
        self._hooks = l2_normalize(np.asarray(hook_vectors, dtype=np.float32))
        self._signature = signature
        log.info(
            "fotoğraf eşleştirici hazır: %d fotoğraf, sahne+imge %d boyut",
            len(ids),
            dim,
        )
        return True

    def _signature_payload(self) -> dict:
        with self.db._lock:  # noqa: SLF001
            row = self.db._conn.execute(  # noqa: SLF001
                "SELECT COUNT(*) AS n, MAX(indexed_at) AS ts, MAX(id) AS last "
                "FROM photos WHERE error IS NULL"
            ).fetchone()
        return {
            "count": int(row["n"]),
            "ts": round(float(row["ts"] or 0.0), 3),
            "last": int(row["last"] or 0),
            "vectors": self.db.embedding_counts(),
            "algo": MATCHER_VERSION,
        }

    @property
    def ready(self) -> bool:
        return (
            self._scene is not None
            and self._hooks is not None
            and len(self._ids) > 0
        )

    def photo(self, photo_id: int) -> dict | None:
        return self._rows.get(photo_id)

    # -- eşleştirme -----------------------------------------------------
    def _context_vectors(self, texts: list[str]) -> np.ndarray:
        """Söz satırını komşu satırlar ve şarkının bütün temasıyla zenginleştirir."""
        raw = self.embedder.embed(texts)
        if raw.size == 0:
            return raw
        raw = l2_normalize(raw)
        mask = [bool(text.strip()) for text in texts]
        theme = raw[mask].mean(axis=0) if any(mask) else None
        if theme is not None:
            theme = theme / (np.linalg.norm(theme) or 1.0)

        vectors = np.zeros_like(raw)
        for index, text in enumerate(texts):
            if not mask[index]:
                continue
            vector = raw[index] * 2.0
            if index > 0 and mask[index - 1]:
                vector += raw[index - 1] * NEIGHBOR_WEIGHT
            if index + 1 < len(texts) and mask[index + 1]:
                vector += raw[index + 1] * NEIGHBOR_WEIGHT
            if theme is not None:
                vector += theme * THEME_WEIGHT
            vectors[index] = vector
        return l2_normalize(vectors)

    def scores(self, texts: list[str]) -> np.ndarray:
        if not self.refresh() or self._scene is None or self._hooks is None:
            return np.zeros((len(texts), 0), dtype=np.float32)
        vectors = self._context_vectors(texts)
        combined = SCENE_WEIGHT * (vectors @ self._scene.T)
        combined += HOOK_WEIGHT * (vectors @ self._hooks.T)

        for line_index, text in enumerate(texts):
            if not text.strip():
                continue
            for photo_index, photo_id in enumerate(self._ids):
                combined[line_index, photo_index] += LEXICAL_WEIGHT * _lexical_score(
                    text, self._keywords.get(photo_id, {})
                )
        return combined.astype(np.float32)

    def storyboard(
        self,
        lines,
        *,
        window: int = REUSE_WINDOW,
        reuse_penalty: float = REUSE_PENALTY,
        usage_penalty: float = USAGE_PENALTY,
        max_uses: int = MAX_USES_PER_PHOTO,
        initial_usage: dict[int, float] | None = None,
    ) -> list[dict]:
        """Her söz satırı için bir fotoğraf seçer; ardışık tekrarı cezalandırır."""
        texts = [(line.text or "").strip() for line in lines]
        if not self.ready or not any(texts):
            return []

        matrix = self.scores(texts)
        if matrix.size == 0:
            return []

        count = len(self._ids)
        usage = np.zeros(count, dtype=np.float32)
        if initial_usage:
            index = {photo_id: position for position, photo_id in enumerate(self._ids)}
            for photo_id, value in initial_usage.items():
                position = index.get(photo_id)
                if position is not None:
                    usage[position] = max(0.0, float(value))
        chosen: list[int] = []
        result: list[dict] = []
        last_index = 0

        for line_index, text in enumerate(texts):
            if not text:
                chosen.append(last_index)
                result.append(
                    {
                        "line": line_index,
                        "photo_id": self._ids[last_index],
                        "score": 0.0,
                        "hold": True,
                    }
                )
                continue

            scores = matrix[line_index].astype(np.float32).copy()
            scores -= usage_penalty * usage
            if max_uses > 0:
                blocked = usage >= max_uses
                if blocked.any() and not blocked.all():
                    scores[blocked] = -np.inf
            for offset, previous in enumerate(reversed(chosen[-window:])):
                if offset < len(chosen):
                    scores[previous] -= reuse_penalty * (1.0 - offset / (window + 1))

            best = int(np.argmax(scores))
            chosen.append(best)
            usage[best] += 1.0
            last_index = best
            result.append(
                {
                    "line": line_index,
                    "photo_id": self._ids[best],
                    "score": round(float(scores[best]), 4),
                    "hold": False,
                }
            )
        return result

    def _history_usage(self, track_key: str) -> dict[int, float]:
        """Son birkaç şarkıda kullanılan fotoğrafları hafifçe geri plana atar."""
        with self.db._lock:  # noqa: SLF001
            rows = self.db._conn.execute(  # noqa: SLF001
                "SELECT payload FROM storyboards WHERE track_key != ? "
                "ORDER BY created_at DESC LIMIT ?",
                (track_key, HISTORY_TRACKS),
            ).fetchall()
        counts: dict[int, int] = {}
        for row in rows:
            try:
                payload = json.loads(row["payload"])
            except (TypeError, json.JSONDecodeError):
                continue
            if payload.get("signature", {}).get("algo") != MATCHER_VERSION:
                continue
            for entry in payload.get("lines", []):
                if entry.get("hold"):
                    continue
                photo_id = entry.get("photo_id")
                if isinstance(photo_id, int):
                    counts[photo_id] = counts.get(photo_id, 0) + 1
        return {
            photo_id: min(count, HISTORY_CAP) * HISTORY_WEIGHT
            for photo_id, count in counts.items()
        }

    def build_for_track(self, track_key: str, lines) -> list[dict]:
        cached = self.db.get_storyboard(track_key)
        lines_hash = _lines_hash(lines)
        if (
            cached
            and cached.get("signature") == self._signature_payload()
            and cached.get("lines_hash") == lines_hash
            and cached.get("lines")
            and len(cached["lines"]) == len(lines)
        ):
            return cached["lines"]

        storyboard = self.storyboard(
            lines,
            initial_usage=self._history_usage(track_key),
        )
        if storyboard:
            self.db.put_storyboard(
                track_key,
                {
                    "signature": self._signature_payload(),
                    "lines_hash": lines_hash,
                    "lines": storyboard,
                },
            )
        return storyboard

    def signature(self) -> dict:
        """Fotoğraf arşivinin değişip değişmediğini anlamak için imza."""
        return self._signature_payload()

    def set_photo_fit(self, photo_id: int, fit: str) -> bool:
        updated = self.db.set_photo_fit(photo_id, fit)
        if updated and photo_id in self._rows:
            self._rows[photo_id]["fit"] = normalize_fit(fit)
        return updated

    def set_photos_fit(self, photo_ids: list[int], fit: str) -> int:
        updated = self.db.set_photos_fit(photo_ids, fit)
        value = normalize_fit(fit)
        for photo_id in photo_ids:
            row = self._rows.get(int(photo_id))
            if row is not None:
                row["fit"] = value
        return updated

    def describe(self, photo_id: int) -> dict | None:
        row = self.photo(photo_id)
        if not row:
            return None
        try:
            palette = json.loads(row.get("palette") or "[]")
        except (TypeError, json.JSONDecodeError):
            palette = []
        return {
            "id": row["id"],
            "url": f"/photos/{row['id']}",
            "caption": row.get("caption") or row.get("description") or "",
            "description": row.get("description") or "",
            "palette": palette,
            "place": row.get("place") or "",
            "time_of_day": row.get("time_of_day") or "",
            "weather": row.get("weather") or "",
            "fit": row.get("fit") or "cover",
        }
