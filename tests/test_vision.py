import unittest

from app.vision import build_prompt, language_name, normalize_analysis


class VisionLanguageTest(unittest.TestCase):
    def test_language_names(self):
        self.assertEqual(language_name("en"), "English")
        self.assertEqual(language_name("tr"), "Turkish")
        self.assertEqual(language_name("de"), "German")
        self.assertEqual(language_name("german"), "German")
        self.assertEqual(language_name("Japanese"), "Japanese")

    def test_english_prompt_uses_english_categories(self):
        prompt = build_prompt("en")
        self.assertIn('"time_of_day": "morning|noon|afternoon|evening|night|day|unknown"', prompt)
        self.assertIn('"weather": "sunny|cloudy|rainy|snowy|foggy|stormy|unknown"', prompt)
        self.assertIn("All free-text values and list items must be in English.", prompt)
        self.assertIn("midnight, city lights", prompt)

    def test_turkish_prompt_uses_turkish_categories(self):
        prompt = build_prompt("tr")
        self.assertIn('"time_of_day": "sabah|öğle|ikindi|akşam|gece|gündüz|belirsiz"', prompt)
        self.assertIn('"weather": "güneşli|bulutlu|yağmurlu|karlı|sisli|fırtınalı|belirsiz"', prompt)
        self.assertIn("All free-text values and list items must be in Turkish.", prompt)
        self.assertIn("gece yarısı, şehir ışıkları", prompt)

    def test_normalize_english_output(self):
        result = normalize_analysis(
            {
                "caption": "A rainy city at night",
                "description": "A person walks alone under neon lights.",
                "time_of_day": "night",
                "weather": "rainy",
                "season": "winter",
                "setting": "city",
                "mood": ["melancholic", "lonely"],
                "tags": ["rain", "neon", "street", "night"],
                "lyric_hooks": ["city lights", "empty street", "rain", "midnight"],
            },
            "en",
        )
        self.assertEqual(result["time_of_day"], "night")
        self.assertEqual(result["weather"], "rainy")
        self.assertEqual(result["season"], "winter")
        self.assertEqual(result["setting"], "city")
        self.assertEqual(result["mood"], ["melancholic", "lonely"])
        self.assertEqual(result["caption"], "A rainy city at night")

    def test_normalize_turkish_output_from_english_values(self):
        result = normalize_analysis(
            {
                "caption": "Gece yağmurda bir şehir",
                "description": "Bir kişi neon ışıkların altında yalnız yürüyor.",
                "time_of_day": "night",
                "weather": "rainy",
                "season": "winter",
                "setting": "city",
                "mood": ["melancholic", "lonely"],
                "tags": ["yağmur", "neon", "sokak", "gece"],
                "lyric_hooks": ["şehir ışıkları", "boş sokak", "yağmur", "gece yarısı"],
            },
            "tr",
        )
        self.assertEqual(result["time_of_day"], "gece")
        self.assertEqual(result["weather"], "yağmurlu")
        self.assertEqual(result["season"], "kış")
        self.assertEqual(result["setting"], "şehir")
        self.assertEqual(result["mood"], ["melankolik", "yalnız"])

    def test_normalize_legacy_turkish_values_to_english(self):
        result = normalize_analysis(
            {
                "time_of_day": "sabah",
                "weather": "güneşli",
                "season": "ilkbahar",
                "setting": "deniz",
                "mood": ["hüzünlü"],
            },
            "en",
        )
        self.assertEqual(result["time_of_day"], "morning")
        self.assertEqual(result["weather"], "sunny")
        self.assertEqual(result["season"], "spring")
        self.assertEqual(result["setting"], "sea")
        self.assertEqual(result["mood"], ["sad"])

    def test_unknown_fallbacks(self):
        result = normalize_analysis({}, "en")
        self.assertEqual(result["time_of_day"], "unknown")
        self.assertEqual(result["weather"], "unknown")
        self.assertEqual(result["season"], "unknown")
        self.assertEqual(result["setting"], "other")
        self.assertEqual(result["caption"], "Photo")

        turkish = normalize_analysis({}, "tr")
        self.assertEqual(turkish["time_of_day"], "belirsiz")
        self.assertEqual(turkish["setting"], "diğer")
        self.assertEqual(turkish["caption"], "Fotoğraf")

    def test_setting_is_inferred_from_place(self):
        result = normalize_analysis({"place": "a rooftop terrace in the city"}, "en")
        self.assertEqual(result["setting"], "city")

    def test_turkish_afternoon_hint(self):
        result = normalize_analysis({"time_of_day": "öğleden sonra"}, "tr")
        self.assertEqual(result["time_of_day"], "ikindi")

    def test_mood_can_fall_back_to_tags(self):
        result = normalize_analysis({"tags": ["love", "night"]}, "en")
        self.assertEqual(result["mood"], ["romantic"])


if __name__ == "__main__":
    unittest.main()
