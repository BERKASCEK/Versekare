"""Lively kütüphanesindeki duvar kağıdı kopyasını proje dosyalarıyla eşitler.

Lively, web duvar kağıdını eklerken dosyaları kendi kütüphanesine kopyalar.
Bu yüzden proje klasöründeki güncellemeler Lively'ye kendiliğinden yansımaz.
Sunucu her başladığında bu betik çalışır ve kopyayı günceller.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "wallpaper"
ASSETS = (
    "index.html",
    "app.js",
    "style.css",
    "preview.jpg",
    "thumbnail.jpg",
)
AUTHOR = "BERKASCEK"
TITLE = "Versekare"


def _library_dirs() -> list[Path]:
    dirs: list[Path] = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        packages = Path(local) / "Packages"
        if packages.is_dir():
            for package in packages.glob("12030rocksdanister.LivelyWallpaper_*"):
                dirs.append(
                    package
                    / "LocalCache"
                    / "Local"
                    / "Lively Wallpaper"
                    / "Library"
                    / "wallpapers"
                )
        dirs.append(Path(local) / "Lively Wallpaper" / "Library" / "wallpapers")
    roaming = os.environ.get("APPDATA")
    if roaming:
        dirs.append(Path(roaming) / "Lively Wallpaper" / "Library" / "wallpapers")
    return [path for path in dirs if path.is_dir()]


def _is_our_wallpaper(folder: Path) -> bool:
    info = folder / "LivelyInfo.json"
    try:
        data = json.loads(info.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    return (
        str(data.get("Author", "")).strip() == AUTHOR
        and str(data.get("Title", "")).strip() == TITLE
    )


def sync_lively() -> list[Path]:
    updated: list[Path] = []
    if not SOURCE.is_dir():
        return updated

    for library in _library_dirs():
        for folder in library.iterdir():
            if not folder.is_dir() or not _is_our_wallpaper(folder):
                continue
            changed = False
            for name in ASSETS:
                src = SOURCE / name
                if not src.is_file():
                    continue
                dst = folder / name
                try:
                    if dst.is_file() and dst.read_bytes() == src.read_bytes():
                        continue
                    shutil.copy2(src, dst)
                    changed = True
                except OSError as exc:
                    print(f"Lively senkron hatası: {dst}: {exc}")
            if changed:
                updated.append(folder)
    return updated


def main() -> None:
    updated = sync_lively()
    if updated:
        for folder in updated:
            print(f"Lively güncellendi: {folder}")
    else:
        print("Lively kopyası güncel veya bulunamadı.")


if __name__ == "__main__":
    main()
