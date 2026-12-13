from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.main import main  # noqa: E402
from sync_lively import sync_lively  # noqa: E402

if __name__ == "__main__":
    try:
        for folder in sync_lively():
            print(f"Lively güncellendi: {folder}")
    except Exception as exc:  # senkron başarısız olsa da sunucu açılsın
        print(f"Lively senkron hatası: {exc}")
    main()
