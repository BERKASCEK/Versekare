"""Lively için önizleme görselleri üretir (wallpaper/preview.jpg + thumbnail.jpg)."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT_DIR = Path(r"C:\Windows\Fonts")


def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    for candidate in (name, "segoeui.ttf"):
        path = FONT_DIR / candidate
        if path.exists():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def _cover(image: Image.Image, width: int, height: int) -> Image.Image:
    ratio = max(width / image.width, height / image.height)
    resized = image.resize(
        (round(image.width * ratio), round(image.height * ratio)), Image.LANCZOS
    )
    left = (resized.width - width) // 2
    top = (resized.height - height) // 2
    return resized.crop((left, top, left + width, top + height))


def _overlay(size: tuple[int, int]) -> Image.Image:
    width, height = size
    x = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    left = np.clip((0.78 - x) / 0.78, 0.0, 1.0) ** 1.6 * 0.82
    bottom = np.clip((y - 0.55) / 0.45, 0.0, 1.0) ** 1.4 * 0.45
    alpha = np.clip(left + bottom, 0.0, 0.94)
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[..., 3] = (alpha * 255).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def _brand_background(width: int, height: int) -> Image.Image:
    """Fotoğraf gerektirmeyen, markaya uygun koyu renkli arka plan."""
    x = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]

    top = np.array([16, 13, 13], dtype=np.float32)
    bottom = np.array([34, 16, 12], dtype=np.float32)
    blend = np.clip(y * 1.1, 0.0, 1.0)[..., None]
    canvas = top + (bottom - top) * blend
    canvas = np.repeat(canvas, width, axis=1)

    orbs = (
        (0.80, 0.20, 0.52, (255, 122, 69), 0.62),
        (0.96, 0.72, 0.40, (255, 59, 48), 0.52),
        (0.28, 0.92, 0.48, (104, 46, 122), 0.30),
        (0.16, 0.18, 0.22, (66, 114, 130), 0.22),
    )
    for cx, cy, radius, color, strength in orbs:
        distance = np.sqrt(((x - cx) / radius) ** 2 + ((y - cy) / radius) ** 2)
        glow = np.clip(1.0 - distance, 0.0, 1.0) ** 2.2 * strength
        canvas += glow[..., None] * np.array(color, dtype=np.float32)

    # İnce gren ve vinyet.
    rng = np.random.default_rng(7)
    grain = rng.normal(0.0, 2.4, (height, width, 1)).astype(np.float32)
    canvas += grain
    vignette = 1.0 - 0.45 * np.clip(
        ((x - 0.5) ** 2 + (y - 0.5) ** 2) * 1.6, 0.0, 1.0
    )[..., None]
    canvas *= vignette

    return Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8), "RGB")


def compose(
    image_path: Path | None,
    lyric: str,
    meta: str,
    width: int = 1920,
    height: int = 1080,
) -> Image.Image:
    if image_path is None:
        base = _brand_background(width, height)
    else:
        with Image.open(image_path) as raw:
            base = _cover(raw.convert("RGB"), width, height)

    canvas = base.convert("RGBA")
    canvas = Image.alpha_composite(canvas, _overlay((width, height)))
    draw = ImageDraw.Draw(canvas)

    pad = round(width * 0.075)
    baseline = round(height * 0.60)
    lyric_font = _font("segoeuib.ttf", round(width * 0.058))
    meta_font = _font("segoeui.ttf", round(width * 0.016))
    tag_font = _font("segoeuib.ttf", round(width * 0.0115))

    draw.text((pad, round(height * 0.16)), "VERSEKARE", font=tag_font, fill=(255, 255, 255, 150))

    # Uzun satırı iki satıra böl.
    words = lyric.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=lyric_font) <= width * 0.62 or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)

    step = round(width * 0.072)
    y = baseline - step * (len(lines) - 1)
    for index, text in enumerate(lines):
        alpha = 255 if index == len(lines) - 1 else 190
        draw.text((pad, y), text, font=lyric_font, fill=(255, 255, 255, alpha))
        y += step

    y += round(height * 0.035)
    draw.text((pad, y), meta, font=meta_font, fill=(255, 255, 255, 165))
    draw.rectangle(
        [pad, y + round(height * 0.045), pad + round(width * 0.055), y + round(height * 0.048)],
        fill=(255, 255, 255, 120),
    )
    return canvas.convert("RGB")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--image",
        default=None,
        help="Önizleme için fotoğraf yolu (boş bırakılırsa markalı arka plan üretilir)",
    )
    parser.add_argument("--lyric", default="Ben sakladım her satırı")
    parser.add_argument("--meta", default="Gece Yolculuğu — Demo")
    parser.add_argument("--out", default="wallpaper")
    args = parser.parse_args()

    image_path = Path(args.image) if args.image else None
    if image_path is not None and not image_path.exists():
        raise SystemExit(f"görsel bulunamadı: {image_path}")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    preview = compose(image_path, args.lyric, args.meta)
    preview.save(out_dir / "preview.jpg", quality=88, optimize=True)
    preview.resize((640, 360), Image.LANCZOS).save(
        out_dir / "thumbnail.jpg", quality=86, optimize=True
    )
    print(f"yazıldı: {out_dir / 'preview.jpg'}")
    print(f"yazıldı: {out_dir / 'thumbnail.jpg'}")


if __name__ == "__main__":
    main()
