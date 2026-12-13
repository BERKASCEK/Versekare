from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config.yaml"


@dataclass
class PathsConfig:
    photos_dir: Path = ROOT / "photos"
    lyrics_dir: Path = ROOT / "lyrics"
    data_dir: Path = ROOT / "data"
    wallpaper_dir: Path = ROOT / "wallpaper"


@dataclass
class ServerConfig:
    host: str = "127.0.0.1"
    port: int = 8765


@dataclass
class LyricsConfig:
    allow_online: bool = True
    lrclib_base: str = "https://lrclib.net"
    timeout: float = 8.0


@dataclass
class PeaksConfig:
    enabled: bool = True
    samplerate: int = 48000
    block_ms: int = 50
    hop_ms: int = 100
    window_ms: int = 250
    # Basit aralık algılayıcı: şarkı ortalaması -> yükseliş -> kapanış.
    max_peaks: int = 9          # bir çalımda en fazla kaç zirve gösterilir
    max_candidates: int = 10    # önbelleğe yazılan aralık üst sınırı
    min_gap: float = 10.0       # iki zirve başlangıcı arası en az saniye
    confirm_s: float = 0.5      # yükselişin oturması için gereken süre
    warmup: float = 8.0
    intro_guard_s: float = 15.0  # şarkı başındaki giriş yükselmelerini yok say
    level_db: float = 2.5       # ortalamanın kaç dB üstü yükseliş sayılır
    release_db: float = 0.5     # ortalamaya dönüşte zirve kapanır
    fall_db: float = 2.5        # zirve tepesinden bu kadar düşünce kapanır
    max_peak_s: float = 6.0     # bir zirve aralığının en uzun süresi
    min_peak_s: float = 1.2     # önbelleğe alınacak en kısa zirve süresi
    silence_db: float = -45.0
    fallback_color: str = "#ff7a45"
    accent_color: str = "#ff3b30"


@dataclass
class OllamaConfig:
    host: str = "http://127.0.0.1:11434"
    model: str = "qwen3-vl:4b-instruct"
    output_language: str = "en"
    max_image_px: int = 768
    num_ctx: int = 4096
    num_predict: int = 900
    num_gpu: int = 99


@dataclass
class EmbeddingConfig:
    model: str = "sentence-transformers/paraphrase-multilingual-mpnet-base-v2"
    dim: int = 768
    providers: list[str] = field(default_factory=lambda: ["CPUExecutionProvider"])


@dataclass
class Config:
    paths: PathsConfig = field(default_factory=PathsConfig)
    server: ServerConfig = field(default_factory=ServerConfig)
    lyrics: LyricsConfig = field(default_factory=LyricsConfig)
    peaks: PeaksConfig = field(default_factory=PeaksConfig)
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    embedding: EmbeddingConfig = field(default_factory=EmbeddingConfig)
    demo: bool = False

    @property
    def db_path(self) -> Path:
        return self.paths.data_dir / "app.db"


_PATH_FIELDS = ("photos_dir", "lyrics_dir", "data_dir", "wallpaper_dir")


def _apply(target: Any, data: dict[str, Any]) -> None:
    for key, value in (data or {}).items():
        if not hasattr(target, key):
            continue
        current = getattr(target, key)
        if isinstance(value, dict) and hasattr(current, "__dataclass_fields__"):
            _apply(current, value)
        elif key in _PATH_FIELDS:
            path = Path(str(value)).expanduser()
            if not path.is_absolute():
                path = (ROOT / path).resolve()
            setattr(target, key, path)
        else:
            setattr(target, key, value)


def load_config(path: str | Path | None = None) -> Config:
    cfg = Config()
    config_path = Path(path) if path else DEFAULT_CONFIG
    if config_path.exists():
        with config_path.open("r", encoding="utf-8") as fh:
            _apply(cfg, yaml.safe_load(fh) or {})
    cfg.paths.data_dir.mkdir(parents=True, exist_ok=True)
    return cfg
