from __future__ import annotations

import re
import unicodedata

_NOISE = re.compile(
    r"[\(\[]\s*("
    r"official|lyrics?|lyric video|audio|video|visuali[sz]er|remaster(ed)?|"
    r"live|cover|feat\.?|ft\.?|prod\.?|explicit|hd|4k|mv"
    r")[^\)\]]*[\)\]]",
    re.IGNORECASE,
)
_TOPIC = re.compile(r"\s*[-–—]\s*(topic|official(\s+\w+)?)\s*$", re.IGNORECASE)
_SPACES = re.compile(r"\s+")


def norm(value: str | None) -> str:
    """Arama/karşılaştırma için sadeleştirilmiş metin."""
    if not value:
        return ""
    text = unicodedata.normalize("NFKD", value)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.casefold().replace("ı", "i")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return _SPACES.sub(" ", text).strip()


def clean_title(value: str | None) -> str:
    if not value:
        return ""
    text = _NOISE.sub("", value)
    text = _TOPIC.sub("", text)
    return _SPACES.sub(" ", text).strip(" -–—")


def track_key(artist: str | None, title: str | None) -> str:
    return f"{norm(artist)}|{norm(clean_title(title))}"


def fmt_time(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return "0:00"
    total = int(seconds)
    return f"{total // 60}:{total % 60:02d}"


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))
