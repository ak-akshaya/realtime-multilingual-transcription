import unittest

from app.services.language import analyze_multilingual_text


class TestLanguageAnalyzer(unittest.TestCase):
    def test_pure_english(self) -> None:
        res = analyze_multilingual_text("Automated integration testing is passing today.")
        self.assertEqual(res.primary_language, "en")
        self.assertEqual(res.detected_languages, ["en"])
        self.assertEqual(res.word_count, 6)
        self.assertEqual(res.hindi_ratio, 0.0)
        self.assertEqual(res.english_ratio, 1.0)

    def test_pure_hindi_devanagari(self) -> None:
        res = analyze_multilingual_text("नमस्ते, आज का मौसम बहुत अच्छा है।")
        self.assertEqual(res.primary_language, "hi")
        self.assertEqual(res.detected_languages, ["hi"])
        self.assertGreater(res.word_count, 0)
        self.assertEqual(res.hindi_ratio, 1.0)

    def test_mixed_hindi_devanagari_and_english(self) -> None:
        res = analyze_multilingual_text("नमस्ते team, आज sprint review काफी smooth रहा।")
        self.assertEqual(res.primary_language, "hi-en")
        self.assertEqual(sorted(res.detected_languages), ["en", "hi"])
        self.assertGreater(res.hindi_ratio, 0.0)
        self.assertGreater(res.english_ratio, 0.0)

    def test_romanized_hinglish_code_switching(self) -> None:
        res = analyze_multilingual_text("Namaste, aaj ka deployment bahut fast hai")
        self.assertEqual(res.primary_language, "hi-en")
        self.assertIn("hi", res.detected_languages)
        self.assertIn("en", res.detected_languages)

    def test_empty_and_punctuation_only(self) -> None:
        empty = analyze_multilingual_text("")
        self.assertEqual(empty.word_count, 0)
        self.assertEqual(empty.detected_languages, [])

        punct = analyze_multilingual_text("... !!! ???")
        self.assertEqual(punct.word_count, 0)


if __name__ == "__main__":
    unittest.main()

