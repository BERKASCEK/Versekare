"""Şarkının ortalama ses seviyesine göre yükseliş/kapanış aralıkları bulur.

Ses tarafı: WASAPI loopback -> kısa vadeli RMS -> şarkı ortalaması.
Bir yükseliş ortalamanın belirgin üstüne çıkıp `confirm_s` boyunca sürerse
zirve başlar; ses ortalamaya geri dönünce zirve kapanır. Efekt tam olarak
bu [başlangıç, kapanış] aralığında gösterilir.

Bu modül ses cihazı olmadan da test edilebilir: DropDetector yalnızca
önceden çıkarılmış RMS değerini alır.
"""

from __future__ import annotations

import logging
import math
import threading
from collections import deque
from dataclasses import dataclass

import numpy as np

from .util import norm

log = logging.getLogger(__name__)

# Eski önbellekler yeni algoritmayla uyumsuz; şarkılar bir kez yeniden analiz edilir.
ANALYZER_VERSION = 6


@dataclass(slots=True)
class Peak:
    """Bir zirve aralığının başlangıç veya kapanış olayı."""

    at: float
    score: float = 0.0
    kind: str = "drop"
    level_db: float = 0.0
    end: float | None = None
    phase: str = "end"  # "start" | "end"

    def as_dict(self) -> dict:
        item = {
            "at": round(self.at, 2),
            "score": round(self.score, 3),
            "kind": self.kind,
            "level_db": round(self.level_db, 1),
            "phase": self.phase,
        }
        if self.end is not None:
            item["end"] = round(self.end, 2)
        return item


def select_top_peaks(peaks: list[dict] | None, max_peaks: int = 3) -> list[dict]:
    """Önbellekteki zirve aralıklarından en güçlü `max_peaks` tanesini seçer.

    Yalnızca başlangıcı ve kapanışı olan geçerli aralıklar kabul edilir.
    Dönüş listesi zamana göre sıralıdır.
    """
    limit = max(1, int(max_peaks))
    items: list[dict] = []
    for raw in peaks or []:
        if not isinstance(raw, dict):
            continue
        try:
            at = float(raw.get("at") or 0.0)
            end = float(raw.get("end") or 0.0)
            score = float(raw.get("score") or 0.0)
        except (TypeError, ValueError):
            continue
        if at < 5.0 or end <= at + 0.2:
            continue
        item = dict(raw)
        item["at"] = round(at, 2)
        item["end"] = round(end, 2)
        item["score"] = round(score, 3)
        items.append(item)

    # En yüksek skorlu aralıklar; eşitlikte daha yüksek seviyeli olan kazanır.
    items.sort(
        key=lambda item: (
            -float(item.get("score") or 0.0),
            -float(item.get("level_db") or 0.0),
            float(item.get("at") or 0.0),
        )
    )
    selected = items[:limit]
    selected.sort(key=lambda item: float(item.get("at") or 0.0))
    return selected


def repeated_section_starts(
    lines,
    *,
    min_lines: int = 3,
    max_lines: int = 6,
    min_repeats: int = 2,
) -> list[float]:
    """LRC satırlarında tekrar eden blokların başlangıç zamanlarını döndürür."""
    texts: list[str] = []
    starts: list[float] = []
    for line in lines or []:
        texts.append(norm(getattr(line, "text", "") or ""))
        try:
            starts.append(float(getattr(line, "start", 0.0) or 0.0))
        except (TypeError, ValueError):
            starts.append(0.0)
    if len(texts) < min_lines:
        return []

    found: set[float] = set()
    for size in range(min_lines, max_lines + 1):
        if len(texts) < size:
            break
        groups: dict[tuple[str, ...], list[int]] = {}
        for index in range(len(texts) - size + 1):
            window = tuple(texts[index : index + size])
            if any(not part for part in window):
                continue
            groups.setdefault(window, []).append(index)
        for indices in groups.values():
            if len(indices) >= min_repeats:
                found.update(round(starts[index], 2) for index in indices)
    return sorted(found)


class DropDetector:
    """Şarkı ortalamasına göre yükseliş ve kapanış aralığı bulur.

    Mantık oldukça basit:
    1. Sessiz olmayan çerçevelerin dB ortalaması tutulur.
    2. Kısa vadeli RMS bu ortalamanın `level_db` üstüne çıkarsa yükseliş başlar.
    3. Yükseliş `confirm_s` boyunca sürerse "start" olayı üretilir.
    4. Ses ortalamaya `release_db` kadar yaklaşırsa "end" olayı üretilir;
       `at` başlangıcı, `end` kapanışı gösterir. Efekt bu aralıkta çalışır.

    Aynı şarkıda en fazla `max_candidates` aralık; iki aralığın başlangıcı
    arasında en az `min_gap` saniye olmalıdır.
    """

    def __init__(
        self,
        *,
        min_gap: float = 10.0,
        confirm_s: float = 0.5,
        hop: float = 0.1,
        warmup: float = 8.0,
        max_candidates: int = 10,
        level_db: float = 2.5,
        release_db: float = 0.5,
        fall_db: float = 2.5,
        max_peak_s: float = 6.0,
        min_peak_s: float = 1.2,
        silence_db: float = -45.0,
        smooth_s: float = 0.5,
        release_s: float = 0.4,
    ) -> None:
        self.min_gap = max(1.0, float(min_gap))
        self.confirm_s = max(0.2, float(confirm_s))
        self.hop = max(0.05, float(hop))
        self.warmup = max(1.0, float(warmup))
        self.max_candidates = max(1, int(max_candidates))
        self.level_db = max(0.5, float(level_db))
        self.release_db = max(0.0, float(release_db))
        self.fall_db = max(0.5, float(fall_db))
        self.max_peak_s = max(1.0, float(max_peak_s))
        self.min_peak_s = max(0.4, float(min_peak_s))
        self.silence_db = float(silence_db)
        self.smooth_s = max(0.1, float(smooth_s))
        self.release_s = max(0.1, float(release_s))
        self.reset()

    def reset(self) -> None:
        # 30 dakikalık bir şarkıyı rahatça kapsar (10 Hz -> 18000 çerçeve).
        size = max(2000, int(1800 / self.hop))
        self._rms: deque[float] = deque(maxlen=size)
        self._track_rms: deque[float] = deque(maxlen=size)
        self._time = 0.0
        self._emitted = 0
        self._last_start = -1e9
        self._armed = True
        self._rise_since: float | None = None
        self._active: dict | None = None
        self._below_since: float | None = None
        self._short_rms = 0.0
        self._average = 0.0
        self.last_stats: dict = {}

    @staticmethod
    def _median(values) -> float:
        ordered = sorted(values)
        if not ordered:
            return 0.0
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return 0.5 * (ordered[middle - 1] + ordered[middle])

    def _score(self, peak_level: float, duration: float) -> float:
        level_part = max(0.0, min(1.0, (peak_level - self.level_db) / 8.0))
        duration_part = max(0.0, min(1.0, (duration - self.min_peak_s) / 10.0))
        return round(min(1.0, 0.5 + 0.3 * level_part + 0.2 * duration_part), 3)

    def push(self, rms_db: float, bass_db: float = 0.0, flux: float = 0.0) -> Peak | None:
        self._time += self.hop
        rms_db = float(rms_db)
        self._rms.append(rms_db)
        if rms_db >= self.silence_db:
            self._track_rms.append(rms_db)

        # Ortalamanın oturması için ilk saniyeleri ve çok kısa geçmişi bekle.
        if (
            self._time < self.warmup
            or len(self._track_rms) < max(20, int(1.0 / self.hop))
            or len(self._rms) < max(8, int(0.8 / self.hop))
        ):
            self.last_stats = {
                "warmup": True,
                "state": "warmup",
                "emitted": self._emitted,
                "time": round(self._time, 2),
            }
            return None

        average = sum(self._track_rms) / len(self._track_rms)
        smooth_n = max(3, int(self.smooth_s / self.hop))
        short_rms = self._median(list(self._rms)[-smooth_n:])
        level = short_rms - average
        self._short_rms = short_rms
        self._average = average

        self.last_stats = {
            "rms": round(rms_db, 1),
            "smooth": round(short_rms, 1),
            "avg": round(average, 1),
            "level": round(level, 1),
            "state": "idle",
            "emitted": self._emitted,
            "time": round(self._time, 2),
        }

        if self._active is None:
            return self._step_idle(level)
        return self._step_active(level)

    def _step_idle(self, level: float) -> Peak | None:
        # Bir zirve kapandıktan sonra ses yeniden ortalamaya yaklaşmadan
        # yeni zirve başlatma; sürekli yüksek bölümlerde tekrar tekrar
        # tetiklenmeyi önler.
        if not self._armed:
            if level <= self.release_db:
                self._armed = True
                self.last_stats["state"] = "rearmed"
            return None

        if level < self.level_db:
            self._rise_since = None
            return None

        if self._rise_since is None:
            # Yumuşatma yükselişin başlangıcını ~0.2 sn gecikmeli gösterir.
            self._rise_since = max(0.0, self._time - 0.2)

        if self._emitted >= self.max_candidates:
            self.last_stats["state"] = "limit"
            return None

        # Önceki zirveyle arada yeterli süre yoksa yükselişi yok say.
        if self._rise_since - self._last_start < self.min_gap:
            self._rise_since = None
            self.last_stats["state"] = "cooldown"
            return None

        if self._time - self._rise_since < self.confirm_s:
            self.last_stats["state"] = "rising"
            return None

        start = self._rise_since
        self._active = {
            "start": start,
            "max_level": level,
            "max_smooth": self._short_rms,
        }
        self._last_start = start
        self._emitted += 1
        self._below_since = None
        self.last_stats["state"] = "active"
        self.last_stats["active_s"] = 0.0
        return Peak(at=start, score=0.5, level_db=level, phase="start")

    def _step_active(self, level: float) -> Peak | None:
        active = self._active
        if active is None:
            return None
        active["max_level"] = max(float(active["max_level"]), level)
        active["max_smooth"] = max(float(active["max_smooth"]), self._short_rms)
        active_s = self._time - float(active["start"])
        self.last_stats["state"] = "active"
        self.last_stats["active_s"] = round(active_s, 1)

        # Kapanış: ortalama yakınına dönüş, zirve tepesinden belirgin düşüş
        # veya izin verilen en uzun zirve süresi.
        released = level <= self.release_db
        fell = self._short_rms <= float(active["max_smooth"]) - self.fall_db
        timed_out = active_s >= self.max_peak_s
        if not (released or fell or timed_out):
            self._below_since = None
            return None

        if timed_out:
            start = float(active["start"])
            max_level = float(active["max_level"])
            end = start + self.max_peak_s
            self._active = None
            self._rise_since = None
            self._below_since = None
            self._armed = False
            self.last_stats["state"] = "closed"
            return Peak(
                at=start,
                score=self._score(max_level, end - start),
                level_db=max_level,
                end=end,
                phase="end",
            )

        if self._below_since is None:
            self._below_since = self._time
        if self._time - self._below_since < self.release_s:
            return None

        start = float(active["start"])
        max_level = float(active["max_level"])
        end = max(start + self.hop, self._below_since)
        duration = end - start
        self._active = None
        self._rise_since = None
        self._below_since = None
        self._armed = False
        self.last_stats["state"] = "closed"

        if duration < self.min_peak_s:
            # Başlangıç gösterilmiş olabilir; kapanışı yine de bildir.
            return Peak(at=start, score=0.0, level_db=max_level, end=end, phase="end")

        return Peak(
            at=start,
            score=self._score(max_level, duration),
            level_db=max_level,
            end=end,
            phase="end",
        )


class AudioPeakWorker:
    """WASAPI loopback'i arka planda okur ve zirve olaylarını bildirir."""

    def __init__(self, cfg, on_peak) -> None:
        self.cfg = cfg.peaks
        self._on_peak = on_peak
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._playing = False
        self._track_key: str | None = None
        self._detector = DropDetector(
            min_gap=self.cfg.min_gap,
            confirm_s=self.cfg.confirm_s,
            hop=max(0.05, self.cfg.hop_ms / 1000.0),
            warmup=self.cfg.warmup,
            max_candidates=max(self.cfg.max_peaks, self.cfg.max_candidates),
            level_db=self.cfg.level_db,
            release_db=self.cfg.release_db,
            fall_db=self.cfg.fall_db,
            max_peak_s=self.cfg.max_peak_s,
            min_peak_s=self.cfg.min_peak_s,
            silence_db=self.cfg.silence_db,
        )
        self._buffer = np.zeros(0, dtype=np.float32)
        self._since_hop = 0
        self._prev_mag: np.ndarray | None = None
        self.status = {
            "running": False,
            "error": "",
            "frames": 0,
            "last_peak": None,
            "detector": {},
        }

    @property
    def playing(self) -> bool:
        return self._playing

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="peaks", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.5)

    def set_track(self, key: str | None) -> None:
        with self._lock:
            self._track_key = key
            self._detector.reset()
            self._buffer = np.zeros(0, dtype=np.float32)
            self._since_hop = 0
            self._prev_mag = None

    def reset_detector(self) -> None:
        """Seek sonrası zaman çizelgesini ve geçmiş pencereleri sıfırlar."""
        with self._lock:
            self._detector.reset()
            self._buffer = np.zeros(0, dtype=np.float32)
            self._since_hop = 0
            self._prev_mag = None

    def set_playing(self, playing: bool) -> None:
        self._playing = bool(playing)

    def _run(self) -> None:
        try:
            import soundcard as sc

            speaker = sc.default_speaker()
            if speaker is None:
                raise RuntimeError("varsayılan hoparlör bulunamadı")
            mic = sc.get_microphone(str(speaker.id), include_loopback=True)
            block = max(256, int(self.cfg.samplerate * self.cfg.block_ms / 1000))
            with mic.recorder(
                samplerate=self.cfg.samplerate,
                channels=2,
                blocksize=block,
            ) as recorder:
                self.status["running"] = True
                log.info("ses yakalama hazır: %s", getattr(mic, "name", "loopback"))
                while not self._stop.is_set():
                    data = recorder.record(numframes=block)
                    if not self._playing:
                        with self._lock:
                            self._buffer = np.zeros(0, dtype=np.float32)
                            self._since_hop = 0
                            self._prev_mag = None
                        continue
                    mono = data.mean(axis=1).astype(np.float32)
                    self._feed(mono)
        except Exception as exc:  # cihaz yoksa uygulama çalışmaya devam eder
            self.status["error"] = str(exc)
            log.warning("ses yakalama başlatılamadı: %s", exc)
        finally:
            self.status["running"] = False

    def _features(self, chunk: np.ndarray, samplerate: int) -> tuple[float, float, float]:
        signal = chunk - float(chunk.mean())
        rms = float(np.sqrt(np.mean(signal * signal)))
        rms_db = 20.0 * math.log10(rms + 1e-9)

        spectrum = np.abs(np.fft.rfft(signal * np.hanning(len(signal))))
        freqs = np.fft.rfftfreq(len(signal), 1.0 / samplerate)
        bass = spectrum[(freqs >= 20.0) & (freqs <= 150.0)]
        bass_level = float(np.sqrt(np.mean(bass * bass))) if len(bass) else 0.0
        total_level = float(np.sqrt(np.mean(spectrum * spectrum))) + 1e-9
        # Bas oranı yalnızca teşhis için tutuluyor; zirve kararında kullanılmaz.
        bass_db = 20.0 * math.log10(bass_level / total_level + 1e-9)

        if self._prev_mag is None or len(self._prev_mag) != len(spectrum):
            flux = 0.0
        else:
            diff = spectrum - self._prev_mag
            flux = float(np.sum(np.maximum(0.0, diff)) / max(1, len(spectrum)))
        self._prev_mag = spectrum
        return rms_db, bass_db, flux

    def _feed(self, mono: np.ndarray) -> None:
        samplerate = self.cfg.samplerate
        window = max(256, int(samplerate * self.cfg.window_ms / 1000))
        hop = max(64, int(samplerate * self.cfg.hop_ms / 1000))

        with self._lock:
            self._buffer = np.concatenate((self._buffer, mono))
            if len(self._buffer) > window * 2:
                self._buffer = self._buffer[-window * 2 :]
            self._since_hop += len(mono)
            if len(self._buffer) < window or self._since_hop < hop:
                return
            self._since_hop = 0
            chunk = self._buffer[-window:]
            rms_db, bass_db, flux = self._features(chunk, samplerate)
            self.status["level"] = {
                "rms": round(rms_db, 1),
                "bass": round(bass_db, 1),
                "flux": round(flux, 3),
            }
            peak = self._detector.push(rms_db, bass_db, flux)
            self.status["detector"] = self._detector.last_stats
            self.status["frames"] += 1
            if peak is not None:
                self.status["last_peak"] = peak.as_dict()
                if peak.phase == "start":
                    log.info(
                        "zirve başladı: at=%.1f ortalama=%.1f dB yükseliş=%.1f dB",
                        peak.at,
                        float(self._detector.last_stats.get("avg") or 0.0),
                        peak.level_db,
                    )
                else:
                    log.info(
                        "zirve kapandı: at=%.1f -> %.1f (%.1f sn)",
                        peak.at,
                        peak.end or peak.at,
                        max(0.0, float(peak.end or peak.at) - peak.at),
                    )
                self._on_peak(peak)
