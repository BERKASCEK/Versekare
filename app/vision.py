from __future__ import annotations

import base64
import io
import json
import logging
import re
import unicodedata
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, ImageOps

from .config import OllamaConfig

log = logging.getLogger(__name__)

PROMPT = """Bir fotoğrafı şarkı sözleriyle anlamlı biçimde eşleştirmek için derinlemesine analiz ediyorsun.
Fotoğrafı bir şarkı sözü yazarının gözüyle incele; somut sahneyi, duyguyu ve şiirsel çağrışımları çıkar.
Yalnızca şu şemada geçerli JSON döndür:
{
  "caption": "1 cümlelik kısa Türkçe özet (en fazla 20 kelime)",
  "description": "3-4 cümlelik ayrıntılı Türkçe betimleme: kim/ne, nerede, ne yapıyor, kişiler arası etkileşim, ışık, hava, günün saati, renkler ve atmosfer",
  "subjects": ["görünen kişiler, varlıklar ve belirgin nesneler; en fazla 8"],
  "actions": ["görünen somut eylemler veya duruşlar; en fazla 6"],
  "place": "somut mekân (örn. çatı terası, sahil, orman yolu, otobüs durağı)",
  "time_of_day": "sabah|öğle|ikindi|akşam|gece|gündüz|belirsiz",
  "weather": "güneşli|bulutlu|yağmurlu|karlı|sisli|fırtınalı|belirsiz",
  "season": "ilkbahar|yaz|sonbahar|kış|belirsiz",
  "light": "kısa ışık ifadesi (örn. ay ışığı, neon, gün batımı, loş, altın saat)",
  "colors": ["baskın renkler; en fazla 5"],
  "symbols": ["fotoğrafın çağrıştırdığı temalar; en fazla 6 (örn. yalnızlık, özlem, umut, aşk, kaçış, eve dönüş)"],
  "lyric_hooks": ["şarkı sözlerinde geçebilecek somut imgeler/ifadeler; 8-12 tane (örn. gece yarısı, şehir ışıkları, el ele, yağmur, ay ışığı, yıldızlar, boş sokak)"],
  "tags": ["15-20 kısa Türkçe anahtar kelime: nesne, mekân, eylem, saat, hava, mevsim, renk"],
  "mood": ["5-8 sıfat; yalnızca şu listeden seç: huzurlu, melankolik, enerjik, romantik, yalnız, sıcak, soğuk, özlemli, umutlu, gizemli, nostaljik, canlı, sakin, dramatik, eğlenceli, dingin, hüzünlü"],
  "setting": "deniz|şehir|doğa|ev|gece|gündüz|insan|soyut|diğer"
}
Kurallar:
- İnsanların kimliğini veya ismini tahmin etme; fotoğrafta görünmeyen şeyleri uydurma.
- Birden fazla kişi varsa aralarındaki mesafeyi/etkileşimi betimle; yalnızca görüneni yaz.
- `lyric_hooks` alanını en somut, aranabilir imgelerle doldur; soyut sıfatlardan çok nesne, mekân ve eylem kullan.
- Tüm metinler Türkçe olsun; aynı kelimeyi listelerde tekrarlama.
- Kısa ve öz yaz; yalnızca JSON döndür, açıklama veya kod bloğu ekleme.
- Emin olmadığın alanlarda "belirsiz" kullan."""

TIME_VALUES = {"sabah", "öğle", "ikindi", "akşam", "gece", "gündüz", "belirsiz"}
WEATHER_VALUES = {"güneşli", "bulutlu", "yağmurlu", "karlı", "sisli", "fırtınalı", "belirsiz"}
SEASON_VALUES = {"ilkbahar", "yaz", "sonbahar", "kış", "belirsiz"}
SETTING_VALUES = {"deniz", "şehir", "doğa", "ev", "gece", "gündüz", "insan", "soyut", "diğer"}

TIME_HINTS = {
    "sabah": ("sabah", "gun dogumu", "gundogumu", "gunes dogarken", "tan vakti"),
    "öğle": ("ogle", "oglen"),
    "ikindi": ("ikindi", "ogleden sonra"),
    "akşam": ("aksam", "gun batimi", "gunbatimi", "alacakaranlik"),
    "gece": ("gece", "gece yarisi", "yildiz", "ay isigi", "karanlik"),
    "gündüz": ("gunduz", "aydinlik"),
}
WEATHER_HINTS = {
    "güneşli": ("gunes", "acik hava", "aydinlik"),
    "bulutlu": ("bulut", "kapali hava"),
    "yağmurlu": ("yagmur", "islanmis", "semsiye"),
    "karlı": ("kar", "karla", "karli"),
    "sisli": ("sis", "pus"),
    "fırtınalı": ("firtina", "ruzgar", "dalga"),
}
MOOD_ALIASES = {
    "huzur": "huzurlu",
    "melankoli": "melankolik",
    "enerji": "enerjik",
    "aşk": "romantik",
    "yalnızlık": "yalnız",
    "sıcaklık": "sıcak",
    "soğukluk": "soğuk",
    "özlem": "özlemli",
    "umut": "umutlu",
    "gizem": "gizemli",
    "nostalji": "nostaljik",
    "canlılık": "canlı",
    "sakinlik": "sakin",
    "dram": "dramatik",
    "eğlence": "eğlenceli",
    "dinginlik": "dingin",
    "hüzün": "hüzünlü",
}

MOOD_LEXICON = {
    "huzurlu",
    "melankolik",
    "enerjik",
    "romantik",
    "yalnız",
    "sıcak",
    "soğuk",
    "özlemli",
    "umutlu",
    "gizemli",
    "nostaljik",
    "canlı",
    "sakin",
    "dramatik",
    "eğlenceli",
    "dingin",
    "hüzünlü",
}

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S | re.I)


def encode_image(path: str | Path, max_px: int) -> str:
    image = Image.open(path)
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((max_px, max_px), Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=84, optimize=True)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def _balance_json(text: str) -> str | None:
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_string = False
    escape = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return None


def extract_json(*candidates: str) -> dict[str, Any] | None:
    for raw in candidates:
        if not raw:
            continue
        text = raw.strip()
        for chunk in (text, *(_FENCE.findall(text))):
            chunk = chunk.strip()
            try:
                value = json.loads(chunk)
            except json.JSONDecodeError:
                balanced = _balance_json(chunk)
                if not balanced:
                    continue
                try:
                    value = json.loads(balanced)
                except json.JSONDecodeError:
                    continue
            if isinstance(value, dict):
                return value
    return None


def _string_list(value: Any, limit: int) -> list[str]:
    if isinstance(value, str):
        parts = re.split(r"[,;/\n]", value)
    elif isinstance(value, (list, tuple)):
        parts = value
    else:
        parts = []
    result: list[str] = []
    for part in parts:
        text = str(part).strip().strip(".#-•").strip()
        if text and text.lower() not in {r.lower() for r in result}:
            result.append(text)
        if len(result) >= limit:
            break
    return result


_TR = str.maketrans(
    {
        "ı": "i",
        "ş": "s",
        "ğ": "g",
        "ü": "u",
        "ö": "o",
        "ç": "c",
        "â": "a",
        "î": "i",
        "û": "u",
    }
)


def _fold(value: Any) -> str:
    text = str(value or "").casefold().translate(_TR)
    text = unicodedata.normalize("NFKD", text)
    return "".join(char for char in text if not unicodedata.combining(char))


def _clip(value: Any, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:-")
    return cut + "…"


def _first_sentence(text: str) -> str:
    parts = re.split(r"(?<=[.!?…])\s+", str(text or "").strip(), maxsplit=1)
    return parts[0] if parts else ""


def _choice(value: Any, allowed: set[str], hints: dict[str, tuple[str, ...]] | None = None) -> str:
    text = _fold(value)
    if not text:
        return ""
    for candidate in allowed:
        if text == _fold(candidate):
            return candidate
    for candidate, words in (hints or {}).items():
        if candidate not in allowed:
            continue
        if any(_fold(word) in text for word in words):
            return candidate
    for candidate in allowed:
        if _fold(candidate) in text:
            return candidate
    return ""


def _infer_setting(*values: str) -> str:
    joined = _fold(" ".join(str(value) for value in values if value))
    groups = (
        ("deniz", ("deniz", "sahil", "dalga", "okyanus", "kumsal", "liman", "gemi", "tekne")),
        ("şehir", ("sehir", "sokak", "cadde", "bina", "gokdelen", "otobus", "trafik", "teras", "cati")),
        ("doğa", ("orman", "dag", "agac", "cicek", "tarla", "gol", "dere", "manzara", "patika")),
        ("ev", ("ev", "oda", "mutfak", "yatak", "masa", "pencere", "kanepe", "banyo")),
        ("insan", ("kisi", "insan", "kadin", "adam", "cocuk", "genc", "karakter", "portre")),
        ("gece", ("gece", "ay", "yildiz", "karanlik", "neon")),
        ("gündüz", ("gunduz", "gunes", "aydinlik")),
        ("soyut", ("soyut", "grafik", "desen", "doku")),
    )
    for candidate, words in groups:
        if any(word in joined for word in words):
            return candidate
    return "diğer"


def normalize_analysis(data: dict[str, Any]) -> dict[str, Any]:
    description = _clip(data.get("description"), 900)
    caption = _clip(data.get("caption"), 240) or _clip(_first_sentence(description), 240)

    subjects = _string_list(data.get("subjects") or data.get("objects"), 8)
    actions = _string_list(data.get("actions"), 6)
    colors = _string_list(data.get("colors"), 6)
    symbols = _string_list(data.get("symbols") or data.get("themes"), 8)
    lyric_hooks = _string_list(data.get("lyric_hooks") or data.get("hooks"), 14)
    tags = _string_list(data.get("tags") or data.get("keywords"), 20)

    mood: list[str] = []
    for word in _string_list(data.get("mood") or data.get("feelings"), 10):
        key = MOOD_ALIASES.get(word.casefold().strip(), word.casefold().strip())
        if key in MOOD_LEXICON and key not in mood:
            mood.append(key)
    if not mood:
        for word in symbols + tags:
            key = MOOD_ALIASES.get(word.casefold().strip())
            if key and key not in mood:
                mood.append(key)

    place = _clip(data.get("place") or data.get("location"), 160)
    time_of_day = _choice(data.get("time_of_day"), TIME_VALUES, TIME_HINTS) or "belirsiz"
    weather = _choice(data.get("weather"), WEATHER_VALUES, WEATHER_HINTS) or "belirsiz"
    season = _choice(data.get("season"), SEASON_VALUES) or "belirsiz"
    light = _clip(data.get("light") or data.get("lighting"), 140)
    setting = _choice(data.get("setting"), SETTING_VALUES)
    if not setting:
        setting = _infer_setting(place, description, " ".join(tags), " ".join(subjects))

    if not lyric_hooks:
        lyric_hooks = list(dict.fromkeys(tags + symbols))[:12]
    if not tags:
        tags = list(dict.fromkeys(subjects + actions + ([place] if place else []) + colors))[:20]
    if not symbols:
        symbols = list(mood[:6])
    if not caption:
        caption = _clip(description, 240) or "Fotoğraf"

    return {
        "caption": caption,
        "description": description or caption,
        "subjects": subjects,
        "actions": actions,
        "place": place,
        "time_of_day": time_of_day,
        "weather": weather,
        "season": season,
        "light": light,
        "colors": colors,
        "symbols": symbols,
        "lyric_hooks": lyric_hooks,
        "tags": tags,
        "mood": mood,
        "setting": setting or "diğer",
    }


class VisionModel:
    def __init__(self, cfg: OllamaConfig, model: str | None = None):
        self.cfg = cfg
        self.model = model or cfg.model

    def analyze(self, path: str | Path, *, retries: int = 2) -> dict[str, Any]:
        image_b64 = encode_image(path, self.cfg.max_image_px)
        payload = {
            "model": self.model,
            "messages": [
                {"role": "user", "content": PROMPT, "images": [image_b64]},
            ],
            "stream": False,
            "format": "json",
            "think": False,
            "options": {
                "temperature": 0.2,
                "top_p": 0.9,
                "num_ctx": self.cfg.num_ctx,
                "num_predict": self.cfg.num_predict,
                "num_gpu": self.cfg.num_gpu,
            },
        }

        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                with httpx.Client(timeout=300.0) as client:
                    response = client.post(f"{self.cfg.host}/api/chat", json=payload)
                response.raise_for_status()
                body = response.json()
                message = body.get("message") or {}
                data = extract_json(
                    message.get("content") or "",
                    message.get("thinking") or "",
                    body.get("response") or "",
                )
                if data is None:
                    raise ValueError("model geçerli JSON döndürmedi")
                analysis = normalize_analysis(data)
                if len(analysis["tags"]) < 4 and len(analysis["lyric_hooks"]) < 4:
                    raise ValueError("analiz etiketleri/imge kancaları eksik")
                return analysis
            except Exception as error:  # noqa: BLE001
                last_error = error
                log.warning("VLM denemesi %d başarısız (%s): %s", attempt + 1, Path(str(path)).name, error)
        raise RuntimeError(f"VLM analizi başarısız: {last_error}")
