from __future__ import annotations

import argparse
import base64
import io
import json
import sys
import time
from pathlib import Path

import httpx
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import load_config  # noqa: E402

PROMPT = """Sen bir kişisel fotoğraf arşivini müzik sözleriyle eşleştirmek için indeksleyen bir görsel analiz uzmanısın.
Fotoğrafı incele ve SADECE şu şemada geçerli JSON döndür:
{
  "caption": "1-2 cümlelik Türkçe, somut ve atmosferik açıklama (kim/ne, nerede, ışık, hava durumu, zaman).",
  "tags": ["8-15 kısa Türkçe anahtar kelime: nesneler, mekan, eylem, günün saati, hava, duygular"],
  "mood": ["3-6 Türkçe sıfat: huzurlu, melankolik, enerjik, romantik, yalnız, sıcak, soğuk"],
  "setting": "deniz|şehir|doğa|ev|gece|gündüz|insan|soyut|diğer",
  "colors": ["#rrggbb", "#rrggbb", "#rrggbb"]
}
Kurallar:
- İnsanların isimlerini tahmin etme, kimlik çıkarımı yapma.
- Fotoğrafta olmayan detayları uydurma.
- caption ve tags Türkçe olsun.
- Sadece JSON döndür, açıklama ekleme."""


def prepare(path: Path, max_px: int) -> str:
    image = Image.open(path)
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((max_px, max_px), Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=84, optimize=True)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True, help="Analiz edilecek fotoğraf yolu")
    parser.add_argument("--model", default=None)
    parser.add_argument("--think", default="false", choices=["true", "false"])
    parser.add_argument("--max-px", type=int, default=640)
    parser.add_argument("--predict", type=int, default=180)
    parser.add_argument("--ctx", type=int, default=4096)
    args = parser.parse_args()

    cfg = load_config()
    model = args.model or cfg.ollama.model
    path = ROOT / args.image

    image_b64 = prepare(path, args.max_px)
    payload = {
        "model": model,
        "messages": [
            {"role": "user", "content": PROMPT, "images": [image_b64]},
        ],
        "stream": False,
        "format": "json",
        "think": args.think == "true",
        "options": {
            "temperature": 0.2,
            "num_ctx": args.ctx,
            "num_predict": args.predict,
        },
    }

    started = time.monotonic()
    with httpx.Client(timeout=600.0) as client:
        response = client.post(f"{cfg.ollama.host}/api/chat", json=payload)
    elapsed = time.monotonic() - started

    body = response.json()
    print("status:", response.status_code)
    print("wall:", round(elapsed, 2), "sn")
    for key in (
        "total_duration",
        "load_duration",
        "prompt_eval_count",
        "prompt_eval_duration",
        "eval_count",
        "eval_duration",
        "done_reason",
    ):
        value = body.get(key)
        if key.endswith("_duration") and isinstance(value, int):
            value = f"{value / 1e9:.2f} sn"
        print(f"{key}: {value}")
    message = body.get("message") or {}
    print("message keys:", list(message.keys()))
    print("thinking:", (message.get("thinking") or "")[:400])
    print("content:")
    print(message.get("content", ""))


if __name__ == "__main__":
    main()
