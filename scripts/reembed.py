"""Mevcut fotoğrafların sahne/imge vektörlerini yeniden hesaplar.

Model değiştiğinde (vektör boyutu da değişir) VLM'i tekrar çalıştırmadan
yalnızca gömmeleri yeniler. Sunucu kapalıyken çalıştırılmalıdır.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import load_config  # noqa: E402
from app.db import Database  # noqa: E402
from app.indexer import PhotoIndexer  # noqa: E402


def main() -> None:
    cfg = load_config()
    db = Database(cfg.db_path)
    indexer = PhotoIndexer(cfg, db)
    rows = [row for row in db.list_photos() if not row.get("error")]
    ids = [int(row["id"]) for row in rows]
    print(
        f"{len(ids)} foto yeniden gömülecek | model={cfg.embedding.model} "
        f"| dim={cfg.embedding.dim} | providers={cfg.embedding.providers}"
    )
    started = time.monotonic()
    indexer._embed_photos(ids)  # noqa: SLF001
    print(f"bitti: {len(ids)} foto, {time.monotonic() - started:.1f} sn")
    db.close()


if __name__ == "__main__":
    main()