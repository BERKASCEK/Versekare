from __future__ import annotations

import time

from .nowplaying import TrackSnapshot

DEMO_TITLE = "Gece Yolculuğu"
DEMO_ARTIST = "Demo"
DEMO_ALBUM = "Versekare"
DEMO_DURATION = 84.0

DEMO_LRC = """
[00:00.00] ♪
[00:04.00] Şehrin ışıkları camda
[00:08.00] Bir bir sönerken yavaşça
[00:12.00] Radyoda eski bir şarkı
[00:16.00] Hatırlatır bizi hâlâ
[00:20.00] Yürüdüm boş sokaklarda
[00:24.00] Adını yazdım kaldırıma
[00:28.00] Yağmur silerken yazıyı
[00:32.00] Ben sakladım her satırı
[00:36.00] ♪
[00:40.00] Bir gün dönersin diye
[00:44.00] Bekledim aynı yerde
[00:48.00] Ne kadar uzak olsan da
[00:52.00] Sen varsın her nefeste
[00:56.00] Gece bitmez sanıyordum
[01:00.00] Sabah olur sandığımda
[01:04.00] Bir yıldız kaydı sessizce
[01:08.00] Dileğim sendin aslında
[01:12.00] ♪
[01:16.00] Şehrin ışıkları camda
[01:20.00] Bir bir sönerken yavaşça
"""


class DemoNowPlaying:
    """Müzik olmadan duvar kağıdını test etmek için sahte oynatıcı."""

    def __init__(self) -> None:
        self._started = time.monotonic()

    async def read(self) -> TrackSnapshot:
        position = (time.monotonic() - self._started) % DEMO_DURATION
        return TrackSnapshot(
            title=DEMO_TITLE,
            artist=DEMO_ARTIST,
            album=DEMO_ALBUM,
            duration=DEMO_DURATION,
            position=position,
            playing=True,
            app_id="demo",
            status="PLAYING",
        )
