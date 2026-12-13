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

DEFAULT_LANGUAGE = "en"

LANGUAGE_NAMES = {
    "en": "English",
    "tr": "Turkish",
    "de": "German",
    "fr": "French",
    "es": "Spanish",
    "it": "Italian",
    "pt": "Portuguese",
    "nl": "Dutch",
    "pl": "Polish",
    "ru": "Russian",
    "ar": "Arabic",
    "ja": "Japanese",
    "ko": "Korean",
    "zh": "Chinese",
}

# Canonical keys and their English/Turkish labels. Categorical fields are
# localized for English and Turkish; other output languages keep English
# categorical values so matching and the editor stay stable.
FIELD_LABELS: dict[str, dict[str, dict[str, str]]] = {
    "time_of_day": {
        "morning": {"en": "morning", "tr": "sabah"},
        "noon": {"en": "noon", "tr": "öğle"},
        "afternoon": {"en": "afternoon", "tr": "ikindi"},
        "evening": {"en": "evening", "tr": "akşam"},
        "night": {"en": "night", "tr": "gece"},
        "day": {"en": "day", "tr": "gündüz"},
        "unknown": {"en": "unknown", "tr": "belirsiz"},
    },
    "weather": {
        "sunny": {"en": "sunny", "tr": "güneşli"},
        "cloudy": {"en": "cloudy", "tr": "bulutlu"},
        "rainy": {"en": "rainy", "tr": "yağmurlu"},
        "snowy": {"en": "snowy", "tr": "karlı"},
        "foggy": {"en": "foggy", "tr": "sisli"},
        "stormy": {"en": "stormy", "tr": "fırtınalı"},
        "unknown": {"en": "unknown", "tr": "belirsiz"},
    },
    "season": {
        "spring": {"en": "spring", "tr": "ilkbahar"},
        "summer": {"en": "summer", "tr": "yaz"},
        "autumn": {"en": "autumn", "tr": "sonbahar"},
        "winter": {"en": "winter", "tr": "kış"},
        "unknown": {"en": "unknown", "tr": "belirsiz"},
    },
    "setting": {
        "sea": {"en": "sea", "tr": "deniz"},
        "city": {"en": "city", "tr": "şehir"},
        "nature": {"en": "nature", "tr": "doğa"},
        "home": {"en": "home", "tr": "ev"},
        "night": {"en": "night", "tr": "gece"},
        "day": {"en": "day", "tr": "gündüz"},
        "people": {"en": "people", "tr": "insan"},
        "abstract": {"en": "abstract", "tr": "soyut"},
        "other": {"en": "other", "tr": "diğer"},
    },
    "mood": {
        "peaceful": {"en": "peaceful", "tr": "huzurlu"},
        "melancholic": {"en": "melancholic", "tr": "melankolik"},
        "energetic": {"en": "energetic", "tr": "enerjik"},
        "romantic": {"en": "romantic", "tr": "romantik"},
        "lonely": {"en": "lonely", "tr": "yalnız"},
        "warm": {"en": "warm", "tr": "sıcak"},
        "cold": {"en": "cold", "tr": "soğuk"},
        "longing": {"en": "longing", "tr": "özlemli"},
        "hopeful": {"en": "hopeful", "tr": "umutlu"},
        "mysterious": {"en": "mysterious", "tr": "gizemli"},
        "nostalgic": {"en": "nostalgic", "tr": "nostaljik"},
        "lively": {"en": "lively", "tr": "canlı"},
        "calm": {"en": "calm", "tr": "sakin"},
        "dramatic": {"en": "dramatic", "tr": "dramatik"},
        "playful": {"en": "playful", "tr": "eğlenceli"},
        "serene": {"en": "serene", "tr": "dingin"},
        "sad": {"en": "sad", "tr": "hüzünlü"},
    },
}

FIELD_HINTS: dict[str, dict[str, tuple[str, ...]]] = {
    "time_of_day": {
        "morning": (
            "morning", "sunrise", "dawn", "daybreak",
            "sabah", "gun dogumu", "gundogumu", "gunes dogarken", "tan vakti",
        ),
        "noon": ("noon", "midday", "ogle", "oglen"),
        "afternoon": ("afternoon", "ikindi", "ogleden sonra"),
        "evening": (
            "evening", "sunset", "dusk", "twilight",
            "aksam", "gun batimi", "gunbatimi", "alacakaranlik",
        ),
        "night": (
            "night", "midnight", "starry", "moonlight", "dark",
            "gece", "gece yarisi", "yildiz", "ay isigi", "karanlik",
        ),
        "day": ("daytime", "daylight", "gunduz", "aydinlik"),
    },
    "weather": {
        "sunny": ("sunny", "sunshine", "clear sky", "gunes", "acik hava", "aydinlik"),
        "cloudy": ("cloudy", "overcast", "bulut", "kapali hava"),
        "rainy": ("rainy", "rain", "wet", "umbrella", "yagmur", "islanmis", "semsiye"),
        "snowy": ("snowy", "snow", "kar", "karla", "karli"),
        "foggy": ("foggy", "fog", "mist", "sis", "pus"),
        "stormy": ("stormy", "storm", "wind", "firtina", "ruzgar", "dalga"),
    },
    "season": {
        "spring": ("spring", "blossom", "ilkbahar"),
        "summer": ("summer", "yaz"),
        "autumn": ("autumn", "fall", "sonbahar"),
        "winter": ("winter", "kis"),
    },
    "setting": {
        "sea": (
            "sea", "beach", "wave", "ocean", "coast", "harbor", "ship", "boat",
            "deniz", "sahil", "dalga", "okyanus", "kumsal", "liman", "gemi", "tekne",
        ),
        "city": (
            "city", "street", "road", "building", "skyscraper", "bus", "traffic",
            "terrace", "rooftop",
            "sehir", "sokak", "cadde", "bina", "gokdelen", "otobus", "trafik", "teras", "cati",
        ),
        "nature": (
            "forest", "mountain", "tree", "flower", "field", "lake", "river",
            "landscape", "trail",
            "orman", "dag", "agac", "cicek", "tarla", "gol", "dere", "manzara", "patika",
        ),
        "home": (
            "home", "room", "kitchen", "bed", "table", "window", "sofa", "bathroom",
            "ev", "oda", "mutfak", "yatak", "masa", "pencere", "kanepe", "banyo",
        ),
        "people": (
            "person", "people", "woman", "man", "child", "young", "character", "portrait",
            "kisi", "insan", "kadin", "adam", "cocuk", "genc", "karakter", "portre",
        ),
        "night": ("night", "moon", "star", "dark", "neon", "gece", "ay", "yildiz", "karanlik"),
        "day": ("day", "sun", "daylight", "gunduz", "gunes", "aydinlik"),
        "abstract": ("abstract", "graphic", "pattern", "texture", "soyut", "grafik", "desen", "doku"),
    },
}

MOOD_ALIASES = {
    "huzur": "peaceful",
    "melankoli": "melancholic",
    "enerji": "energetic",
    "ask": "romantic",
    "yalnizlik": "lonely",
    "sicaklik": "warm",
    "sogukluk": "cold",
    "ozlem": "longing",
    "umut": "hopeful",
    "gizem": "mysterious",
    "nostalji": "nostalgic",
    "canlilik": "lively",
    "sakinlik": "calm",
    "dram": "dramatic",
    "eglence": "playful",
    "dinginlik": "serene",
    "huzun": "sad",
    "peace": "peaceful",
    "melancholy": "melancholic",
    "energy": "energetic",
    "love": "romantic",
    "loneliness": "lonely",
    "warmth": "warm",
    "coldness": "cold",
    "hope": "hopeful",
    "mystery": "mysterious",
    "nostalgia": "nostalgic",
    "liveliness": "lively",
    "calmness": "calm",
    "drama": "dramatic",
    "fun": "playful",
    "serenity": "serene",
    "sadness": "sad",
}

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S | re.I)


def _category_language(value: str | None) -> str | None:
    text = str(value or "").strip().casefold()
    if text in {"en", "en-us", "en-gb", "english"}:
        return "en"
    if text in {"tr", "tr-tr", "turkish", "türkçe", "turkce"}:
        return "tr"
    return None


def language_name(value: str | None) -> str:
    code = _category_language(value)
    if code:
        return LANGUAGE_NAMES[code]
    text = str(value or "").strip()
    return LANGUAGE_NAMES.get(
        text.casefold(),
        text.title() if text else LANGUAGE_NAMES[DEFAULT_LANGUAGE],
    )


def _options(field: str, language: str) -> str:
    return "|".join(FIELD_LABELS[field][key][language] for key in FIELD_LABELS[field])


def build_prompt(language: str = DEFAULT_LANGUAGE) -> str:
    target = _category_language(language) or "en"
    name = language_name(language)
    if target == "tr":
        hook_example = "gece yarısı, şehir ışıkları, el ele, yağmur, ay ışığı, yıldızlar, boş sokak"
        symbol_example = "yalnızlık, özlem, umut, aşk, kaçış, eve dönüş"
        place_example = "çatı terası, sahil, orman yolu, otobüs durağı"
        light_example = "ay ışığı, neon, gün batımı, loş, altın saat"
        mood_example = ", ".join(
            FIELD_LABELS["mood"][key]["tr"]
            for key in ("peaceful", "melancholic", "energetic", "romantic", "lonely", "warm", "cold")
        )
    else:
        hook_example = "midnight, city lights, holding hands, rain, moonlight, stars, empty street"
        symbol_example = "loneliness, longing, hope, love, escape, homecoming"
        place_example = "rooftop terrace, beach, forest trail, bus stop"
        light_example = "moonlight, neon, sunset, dim light, golden hour"
        mood_example = ", ".join(
            FIELD_LABELS["mood"][key]["en"]
            for key in ("peaceful", "melancholic", "energetic", "romantic", "lonely", "warm", "cold")
        )
    return f"""You are analyzing a photo in depth so it can be matched meaningfully with song lyrics.
Study the photo like a lyricist; extract the concrete scene, the emotion, and poetic associations.
Return valid JSON only, using exactly this schema:
{{
  "caption": "one short sentence in {name} (max 20 words)",
  "description": "3-4 detailed sentences in {name}: who/what, where, what is happening, interaction between people, light, weather, time of day, colors, and atmosphere",
  "subjects": ["visible people, beings, and notable objects; max 8"],
  "actions": ["visible concrete actions or poses; max 6"],
  "place": "concrete place in {name} (e.g. {place_example})",
  "time_of_day": "{_options('time_of_day', target)}",
  "weather": "{_options('weather', target)}",
  "season": "{_options('season', target)}",
  "light": "short light description in {name} (e.g. {light_example})",
  "colors": ["dominant colors; max 5"],
  "symbols": ["themes evoked by the photo; max 6 in {name} (e.g. {symbol_example})"],
  "lyric_hooks": ["concrete images/phrases that could appear in lyrics; 8-12 in {name} (e.g. {hook_example})"],
  "tags": ["15-20 short keywords in {name}: object, place, action, time, weather, season, color"],
  "mood": ["5-8 adjectives in {name}; preferably from: {mood_example}"],
  "setting": "{_options('setting', target)}"
}}
Rules:
- Do not guess people's identity or name; do not invent details that are not visible in the photo.
- If there are multiple people, describe the distance/interaction between them; write only what is visible.
- Fill `lyric_hooks` with the most concrete, searchable images; prefer objects, places, and actions over abstract adjectives.
- All free-text values and list items must be in {name}.
- Use exactly one of the allowed values for `time_of_day`, `weather`, `season`, and `setting`.
- Keep it concise; return only JSON, without explanations or code fences.
- Use the allowed "{FIELD_LABELS['time_of_day']['unknown'][target]}"/"{FIELD_LABELS['setting']['other'][target]}" value when you are not sure."""


PROMPT = build_prompt(DEFAULT_LANGUAGE)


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


def _canonical(value: Any, field: str) -> str:
    text = _fold(value)
    if not text:
        return ""
    for key, labels in FIELD_LABELS[field].items():
        if any(text == _fold(label) for label in labels.values()):
            return key
    best_key = ""
    best_length = 0
    for key, words in FIELD_HINTS.get(field, {}).items():
        for word in words:
            folded = _fold(word)
            if folded and folded in text and len(folded) > best_length:
                best_key = key
                best_length = len(folded)
    if best_key:
        return best_key
    for key, labels in FIELD_LABELS[field].items():
        if any(_fold(label) in text for label in labels.values() if _fold(label)):
            return key
    return ""


def _localize(field: str, key: str, language: str) -> str:
    labels = FIELD_LABELS[field][key]
    return labels.get(language, labels["en"])


def _infer_setting(*values: str) -> str:
    joined = _fold(" ".join(str(value) for value in values if value))
    for key, words in FIELD_HINTS["setting"].items():
        if any(_fold(word) in joined for word in words):
            return key
    return "other"


def normalize_analysis(data: dict[str, Any], language: str = DEFAULT_LANGUAGE) -> dict[str, Any]:
    target = _category_language(language) or "en"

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
        key = _canonical(word, "mood") or MOOD_ALIASES.get(_fold(word))
        label = _localize("mood", key, target) if key else word
        if label.casefold() not in {item.casefold() for item in mood}:
            mood.append(label)

    if not mood and target in {"en", "tr"}:
        for word in symbols + tags:
            key = _canonical(word, "mood") or MOOD_ALIASES.get(_fold(word))
            if not key:
                continue
            label = _localize("mood", key, target)
            if label.casefold() not in {item.casefold() for item in mood}:
                mood.append(label)

    place = _clip(data.get("place") or data.get("location"), 160)
    time_key = _canonical(data.get("time_of_day"), "time_of_day") or "unknown"
    weather_key = _canonical(data.get("weather"), "weather") or "unknown"
    season_key = _canonical(data.get("season"), "season") or "unknown"
    light = _clip(data.get("light") or data.get("lighting"), 140)
    setting_key = _canonical(data.get("setting"), "setting")
    if not setting_key:
        setting_key = _infer_setting(place, description, " ".join(tags), " ".join(subjects))

    if not lyric_hooks:
        lyric_hooks = list(dict.fromkeys(tags + symbols))[:12]
    if not tags:
        tags = list(dict.fromkeys(subjects + actions + ([place] if place else []) + colors))[:20]
    if not symbols:
        symbols = list(mood[:6])
    if not caption:
        caption = _clip(description, 240) or ("Fotoğraf" if target == "tr" else "Photo")

    return {
        "caption": caption,
        "description": description or caption,
        "subjects": subjects,
        "actions": actions,
        "place": place,
        "time_of_day": _localize("time_of_day", time_key, target),
        "weather": _localize("weather", weather_key, target),
        "season": _localize("season", season_key, target),
        "light": light,
        "colors": colors,
        "symbols": symbols,
        "lyric_hooks": lyric_hooks,
        "tags": tags,
        "mood": mood,
        "setting": _localize("setting", setting_key or "other", target),
    }


class VisionModel:
    def __init__(
        self,
        cfg: OllamaConfig,
        model: str | None = None,
        language: str | None = None,
    ):
        self.cfg = cfg
        self.model = model or cfg.model
        self.language = language or cfg.output_language

    def analyze(self, path: str | Path, *, retries: int = 2) -> dict[str, Any]:
        image_b64 = encode_image(path, self.cfg.max_image_px)
        payload = {
            "model": self.model,
            "messages": [
                {"role": "user", "content": build_prompt(self.language), "images": [image_b64]},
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
                    raise ValueError("model did not return valid JSON")
                analysis = normalize_analysis(data, self.language)
                if len(analysis["tags"]) < 4 and len(analysis["lyric_hooks"]) < 4:
                    raise ValueError("analysis tags/lyric hooks are missing")
                return analysis
            except Exception as error:  # noqa: BLE001
                last_error = error
                log.warning("VLM denemesi %d başarısız (%s): %s", attempt + 1, Path(str(path)).name, error)
        raise RuntimeError(f"VLM analysis failed: {last_error}")
