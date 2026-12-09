import sys
import types
import unittest
from unittest.mock import MagicMock, patch

from app.config import Settings
from app.services.stt_engine import (
    GeminiSTTEngine,
    GroqWhisperSTTEngine,
    STTEngineManager,
    STTResult,
)


class TestGeminiSTTEngine(unittest.TestCase):
    def _install_mock_genai(self, genai_client):
        google_module = types.ModuleType("google")
        genai_module = types.ModuleType("google.genai")
        genai_module.Client = MagicMock(return_value=genai_client)
        genai_module.types = types.SimpleNamespace(
            Part=types.SimpleNamespace(from_bytes=MagicMock(return_value="audio-part"))
        )
        google_module.genai = genai_module
        return patch.dict(
            sys.modules,
            {
                "google": google_module,
                "google.genai": genai_module,
            },
        )

    def test_uses_current_model_after_configured_model_returns_404(self) -> None:
        genai_client = MagicMock()
        attempted_models = []

        def generate_content(*, model, contents):
            attempted_models.append(model)
            if model == "gemini-2.0-flash":
                raise RuntimeError("404 model not found")
            return types.SimpleNamespace(text="Transcription succeeded.")

        genai_client.models.generate_content.side_effect = generate_content

        with self._install_mock_genai(genai_client):
            engine = GeminiSTTEngine(
                Settings(gemini_api_key="test-key", gemini_model="gemini-2.0-flash")
            )
            result = engine._transcribe_inline_bytes(b"audio", "audio/wav", "auto")

        self.assertEqual(result.text, "Transcription succeeded.")
        self.assertEqual(attempted_models, ["gemini-2.0-flash", "gemini-3.8-flash"])

    def test_invalid_api_key_error_is_actionable_without_echoing_key(self) -> None:
        genai_client = MagicMock()
        genai_client.models.generate_content.side_effect = RuntimeError(
            "400 INVALID_ARGUMENT API_KEY_INVALID API key not valid"
        )
        api_key = "private-test-key"

        with self._install_mock_genai(genai_client):
            engine = GeminiSTTEngine(Settings(gemini_api_key=api_key))
            with self.assertRaisesRegex(RuntimeError, "Gemini rejected this API key") as error:
                engine._transcribe_inline_bytes(b"audio", "audio/wav", "auto")

        self.assertIn("aistudio.google.com/apikey", str(error.exception))
        self.assertNotIn(api_key, str(error.exception))

    def test_quota_error_explains_wait_and_browser_alternative(self) -> None:
        genai_client = MagicMock()
        genai_client.models.generate_content.side_effect = RuntimeError(
            "429 RESOURCE_EXHAUSTED: daily quota exceeded"
        )

        with self._install_mock_genai(genai_client):
            engine = GeminiSTTEngine(Settings(gemini_api_key="test-key"))
            with self.assertRaisesRegex(RuntimeError, "Gemini quota is exhausted") as error:
                engine._transcribe_inline_bytes(b"audio", "audio/wav", "auto")

        self.assertIn("Browser Live Speech", str(error.exception))

    def test_temporary_unavailable_error_explains_retry(self) -> None:
        genai_client = MagicMock()
        genai_client.models.generate_content.side_effect = RuntimeError(
            "503 UNAVAILABLE: This model is currently experiencing high demand."
        )

        with self._install_mock_genai(genai_client):
            engine = GeminiSTTEngine(Settings(gemini_api_key="test-key"))
            with self.assertRaisesRegex(RuntimeError, "temporarily unavailable") as error:
                engine._transcribe_inline_bytes(b"audio", "audio/wav", "auto")

        self.assertIn("Wait a few minutes", str(error.exception))


class TestGroqWhisperSTTEngine(unittest.TestCase):
    def test_manager_selects_groq_with_per_session_key(self) -> None:
        manager = STTEngineManager(Settings(groq_api_key=""))
        engine = manager.get_server_engine("groq-whisper", api_key="test-groq-key")
        self.assertIsInstance(engine, GroqWhisperSTTEngine)

    def test_mp3_transcription_uses_groq_api_and_maps_result(self) -> None:
        response = MagicMock()
        response.is_success = True
        response.json.return_value = {
            "text": "नमस्ते team",
            "duration": 12.5,
        }

        with patch("app.services.stt_engine.httpx.post", return_value=response) as post:
            engine = GroqWhisperSTTEngine(Settings(groq_api_key="test-groq-key"))
            result = engine.transcribe_audio_bytes(
                b"audio bytes",
                "meeting.mp3",
                "auto",
            )

        self.assertEqual(
            result,
            STTResult(
                text="नमस्ते team",
                language="hi-en",
                detected_languages=["hi", "en"],
                confidence=0.9,
                engine="groq-whisper",
                duration_seconds=12.5,
            ),
        )
        args, kwargs = post.call_args
        self.assertEqual(args[0], engine.endpoint)
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-groq-key")
        self.assertEqual(kwargs["data"]["model"], "whisper-large-v3-turbo")
        self.assertEqual(kwargs["files"]["file"][:2], ("meeting.mp3", b"audio bytes"))

    def test_requires_groq_api_key(self) -> None:
        engine = GroqWhisperSTTEngine(Settings(groq_api_key=""))
        with patch.object(engine, "_resolve_api_key", return_value=""):
            with self.assertRaisesRegex(RuntimeError, "Groq API key is required"):
                engine.transcribe_audio_bytes(b"audio bytes", "meeting.mp3")


if __name__ == "__main__":
    unittest.main()
