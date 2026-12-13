from __future__ import annotations

import argparse
import logging
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):  # pragma: no cover - eski terminaller
        pass

from app.config import load_config  # noqa: E402
from app.db import Database  # noqa: E402
from app.indexer import PhotoIndexer  # noqa: E402


def _human(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds} sn"
    minutes, sec = divmod(seconds, 60)
    return f"{minutes}dk {sec:02d}sn"


def main() -> None:
    parser = argparse.ArgumentParser(description="Fotoğraf arşivini VLM ile indeksle")
    parser.add_argument("--model", default=None, help="Ollama görsel modeli (varsayılan: config)")
    parser.add_argument("--dir", default=None, help="Fotoğraf klasörünü geçici olarak değiştir")
    parser.add_argument("--force", action="store_true", help="Değişmemiş fotoğrafları da yeniden analiz et")
    parser.add_argument("--limit", type=int, default=None, help="En fazla N fotoğraf işle")
    parser.add_argument("--no-prune", action="store_true", help="Silinen dosyaların kayıtlarını temizleme")
    parser.add_argument("--log-level", default="info")
    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s  %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    cfg = load_config()
    if args.dir:
        cfg.paths.photos_dir = Path(args.dir).expanduser().resolve()
    db = Database(cfg.db_path)
    indexer = PhotoIndexer(cfg, db, model=args.model)

    started = time.monotonic()

    def progress(position: int, total: int, path: Path, status: str) -> None:
        elapsed = time.monotonic() - started
        per_item = elapsed / max(1, position)
        remaining = per_item * max(0, total - position)
        print(
            f"[{position:>3}/{total}] {path.name[:42]:<42} {status:<14} "
            f"kalan ~{_human(remaining)}",
            flush=True,
        )

    try:
        stats = indexer.run(
            force=args.force,
            limit=args.limit,
            prune=not args.no_prune,
            on_progress=progress,
        )
    except Exception:
        log_file = ROOT / "logs" / "index-error.log"
        log_file.parent.mkdir(parents=True, exist_ok=True)
        with log_file.open("a", encoding="utf-8") as handle:
            handle.write("\n=== %s ===\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
            handle.write(traceback.format_exc())
        logging.getLogger("index").exception("indeksleme tamamlanamadı")
        print()
        print("HATA: indeksleme tamamlanamadı.")
        print(f"Ayrıntılı hata kaydı: {log_file}")
        print("Bu dosyayı paylaşırsan sorunu hemen görebilirim.")
        return_code = 1
    else:
        return_code = 0
    finally:
        db.close()

    if return_code:
        raise SystemExit(return_code)

    if stats.total == 0:
        print()
        print("UYARI: klasörde fotoğraf bulunamadı; eski kayıtlar silinmedi.")
        print(f"Klasör: {cfg.paths.photos_dir}")
        return

    print()
    print("Özet")
    print(f"  taranan   : {stats.scanned}/{stats.total}")
    print(f"  indekslenen: {stats.indexed}")
    print(f"  atlanan   : {stats.skipped}")
    print(f"  hatalı    : {stats.failed}")
    print(f"  temizlenen: {stats.removed}")
    print(f"  süre      : {_human(stats.seconds)}")
    if stats.errors:
        print("  hatalar:")
        for message in stats.errors[:10]:
            print(f"    - {message}")


if __name__ == "__main__":
    main()
