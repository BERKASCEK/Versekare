from __future__ import annotations

import colorsys
import hashlib


def _hex(hue: float, saturation: float, lightness: float) -> str:
    red, green, blue = colorsys.hls_to_rgb(hue % 1.0, lightness, saturation)
    return "#{:02x}{:02x}{:02x}".format(int(red * 255), int(green * 255), int(blue * 255))


def palette_from_key(key: str, count: int = 3) -> list[str]:
    digest = hashlib.sha256((key or "idle").encode("utf-8")).digest()
    base = digest[0] / 255.0
    offsets = (0.0, 0.09, -0.08, 0.17, -0.15)
    lightness = (0.62, 0.5, 0.42, 0.55, 0.48)
    saturation = (0.62, 0.55, 0.5, 0.5, 0.45)
    return [
        _hex(base + offsets[i], saturation[i], lightness[i])
        for i in range(min(count, len(offsets)))
    ]


def mood_for(key: str) -> dict:
    """Şimdilik parça anahtarından deterministik bir ruh hali üretir.

    Faz 3'te WASAPI loopback + spektral analiz bunun yerini alacak.
    """
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    energy = 0.35 + digest[1] / 255 * 0.45
    brightness = 0.35 + digest[2] / 255 * 0.45
    return {
        "energy": round(energy, 2),
        "brightness": round(brightness, 2),
        "tempo": 0,
        "style": "aurora",
        "palette": palette_from_key(key),
        "source": "default",
    }


def idle_mood() -> dict:
    return {
        "energy": 0.2,
        "brightness": 0.3,
        "tempo": 0,
        "style": "aurora",
        "palette": ["#1b2a4a", "#2b1b4a", "#123a3a"],
        "source": "idle",
    }


def _hex_to_hls(color: str) -> tuple[float, float, float]:
    value = color.lstrip("#")
    if len(value) != 6:
        return 0.58, 0.55, 0.55
    red = int(value[0:2], 16) / 255
    green = int(value[2:4], 16) / 255
    blue = int(value[4:6], 16) / 255
    return colorsys.rgb_to_hls(red, green, blue)


def photo_palette(colors: list[str], fallback: list[str]) -> list[str]:
    """Fotoğraf paletini arka plan için dengeli üç renge dönüştürür."""
    cleaned = [color for color in colors if isinstance(color, str) and color.startswith("#") and len(color) == 7]
    if not cleaned:
        return list(fallback)
    result: list[str] = []
    for color in cleaned:
        hue, lightness, saturation = _hex_to_hls(color)
        lightness = min(0.76, max(0.36, lightness * 0.9 + 0.3))
        saturation = min(0.86, max(0.42, saturation * 0.95 + 0.12))
        candidate = _hex(hue, saturation, lightness)
        guard = 0
        while candidate in result and guard < 8:
            hue += 0.11
            lightness = min(0.78, max(0.34, lightness - 0.04))
            candidate = _hex(hue, saturation, lightness)
            guard += 1
        result.append(candidate)
        if len(result) == 3:
            break
    while len(result) < 3:
        extra = fallback[len(result) % len(fallback)]
        if extra not in result:
            result.append(extra)
        else:
            result.append(_hex(len(result) * 0.27, 0.55, 0.5))
    return result
