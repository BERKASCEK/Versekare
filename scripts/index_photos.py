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
        return f"{seconds}s"
    minutes, sec = divmod(seconds, 60)
    return f"{minutes}m {sec:02d}s"


def main() -> None:
    parser = argparse.ArgumentParser(description="Index the photo archive with a VLM")
    parser.add_argument("--model", default=None, help="Ollama vision model (default: config)")
    parser.add_argument("--language", default=None, help="VLM output language, e.g. en or tr (default: config)")
    parser.add_argument("--dir", default=None, help="Temporarily use a different photo directory")
    parser.add_argument("--force", action="store_true", help="Re-analyze unchanged photos")
    parser.add_argument("--limit", type=int, default=None, help="Process at most N photos")
    parser.add_argument("--no-prune", action="store_true", help="Keep records for deleted files")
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
    indexer = PhotoIndexer(cfg, db, model=args.model, language=args.language)

    started = time.monotonic()

    def progress(position: int, total: int, path: Path, status: str) -> None:
        elapsed = time.monotonic() - started
        per_item = elapsed / max(1, position)
        remaining = per_item * max(0, total - position)
        print(
            f"[{position:>3}/{total}] {path.name[:42]:<42} {status:<18} "
            f"remaining ~{_human(remaining)}",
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
        print("ERROR: indexing could not be completed.")
        print(f"Detailed error log: {log_file}")
        print("Share this file if you need help diagnosing the problem.")
        return_code = 1
    else:
        return_code = 0
    finally:
        db.close()

    if return_code:
        raise SystemExit(return_code)

    if stats.total == 0:
        print()
        print("WARNING: no photos found; existing records were not removed.")
        print(f"Directory: {cfg.paths.photos_dir}")
        return

    print()
    print("Summary")
    print(f"  scanned   : {stats.scanned}/{stats.total}")
    print(f"  indexed   : {stats.indexed}")
    print(f"  skipped   : {stats.skipped}")
    print(f"  failed    : {stats.failed}")
    print(f"  removed   : {stats.removed}")
    print(f"  elapsed   : {_human(stats.seconds)}")
    if stats.errors:
        print("  errors:")
        for message in stats.errors[:10]:
            print(f"    - {message}")


if __name__ == "__main__":
    main()
