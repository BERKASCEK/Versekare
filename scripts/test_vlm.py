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
from app.vision import build_prompt  # noqa: E402


def prepare(path: Path, max_px: int) -> str:
    image = Image.open(path)
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((max_px, max_px), Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=84, optimize=True)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True, help="Path to the photo to analyze")
    parser.add_argument("--model", default=None)
    parser.add_argument("--language", default=None, help="VLM output language, e.g. en or tr (default: config)")
    parser.add_argument("--think", default="false", choices=["true", "false"])
    parser.add_argument("--max-px", type=int, default=None, help="Image size sent to the VLM (default: config)")
    parser.add_argument("--predict", type=int, default=None, help="Maximum output tokens (default: config)")
    parser.add_argument("--ctx", type=int, default=None, help="Context size (default: config)")
    args = parser.parse_args()

    cfg = load_config()
    model = args.model or cfg.ollama.model
    language = args.language or cfg.ollama.output_language
    max_px = args.max_px or cfg.ollama.max_image_px
    predict = args.predict or cfg.ollama.num_predict
    ctx = args.ctx or cfg.ollama.num_ctx
    path = ROOT / args.image

    image_b64 = prepare(path, max_px)
    payload = {
        "model": model,
        "messages": [
            {"role": "user", "content": build_prompt(language), "images": [image_b64]},
        ],
        "stream": False,
        "format": "json",
        "think": args.think == "true",
        "options": {
            "temperature": 0.2,
            "num_ctx": ctx,
            "num_predict": predict,
        },
    }

    started = time.monotonic()
    with httpx.Client(timeout=600.0) as client:
        response = client.post(f"{cfg.ollama.host}/api/chat", json=payload)
    elapsed = time.monotonic() - started

    body = response.json()
    print("status:", response.status_code)
    print("elapsed:", round(elapsed, 2), "s")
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
            value = f"{value / 1e9:.2f} s"
        print(f"{key}: {value}")
    message = body.get("message") or {}
    print("message keys:", list(message.keys()))
    print("thinking:", (message.get("thinking") or "")[:400])
    print("content:")
    print(message.get("content", ""))


if __name__ == "__main__":
    main()
