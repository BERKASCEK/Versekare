from __future__ import annotations

import re
from dataclasses import dataclass

_TIMESTAMP = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
_META = re.compile(r"^\[(ar|ti|al|by|offset|length|re|ve|tool|uri):(.*)\]$", re.IGNORECASE)
_INLINE = re.compile(r"<\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?>")


@dataclass(slots=True)
class Line:
    start: float
    end: float | None
    text: str

    def as_dict(self) -> dict:
        return {
            "start": round(self.start, 2),
            "end": round(self.end, 2) if self.end is not None else None,
            "text": self.text,
        }


def _to_seconds(minutes: str, seconds: str, fraction: str | None) -> float:
    frac = float(f"0.{fraction}") if fraction else 0.0
    return int(minutes) * 60 + int(seconds) + frac


def parse_lrc(text: str | None) -> list[Line]:
    """LRC metnini zaman damgalı satırlara çevirir.

    Birden fazla zaman damgası, [offset:] etiketi ve satır içi
    <mm:ss.xx> işaretleri desteklenir.
    """
    if not text:
        return []

    offset = 0.0
    raw: list[tuple[float, str]] = []

    for source_line in text.splitlines():
        line = source_line.replace("\ufeff", "").strip()
        if not line:
            continue

        meta = _META.match(line)
        if meta:
            if meta.group(1).lower() == "offset":
                try:
                    offset = int(meta.group(2).strip()) / 1000.0
                except ValueError:
                    offset = 0.0
            continue

        stamps = list(_TIMESTAMP.finditer(line))
        if not stamps:
            continue

        lyric = line[stamps[-1].end():].strip()
        lyric = _INLINE.sub("", lyric).strip()
        for stamp in stamps:
            start = _to_seconds(stamp.group(1), stamp.group(2), stamp.group(3))
            raw.append((start, lyric))

    if not raw:
        return []

    raw.sort(key=lambda item: item[0])
    adjusted = [(max(0.0, start + offset), lyric) for start, lyric in raw]

    grouped: dict[float, list[str]] = {}
    order: list[float] = []
    for start, lyric in adjusted:
        key = round(start, 2)
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        if lyric and lyric not in grouped[key]:
            grouped[key].append(lyric)

    lines: list[Line] = []
    for index, start in enumerate(order):
        end = order[index + 1] if index + 1 < len(order) else None
        text = " / ".join(grouped[start])
        lines.append(Line(start=start, end=end, text=text))
    return lines
