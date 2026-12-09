import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.stt_engine import STTResult


class TestGroqTranscriptionAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp_dir.name) / "groq_api_test.db"
        settings = Settings(
            database_url=f"sqlite:///{db_path.as_posix()}",
            app_env="testing",
            gemini_api_key="",
            groq_api_key="",
        )
        self.app = create_app(settings)
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self.tmp_dir.cleanup()

    def test_mp3_upload_passes_groq_key_and_saves_transcript(self) -> None:
        engine = MagicMock()
        engine.transcribe_audio_bytes.return_value = STTResult(
            text="नमस्ते team",
            language="hi-en",
            detected_languages=["en", "hi"],
            confidence=0.9,
            engine="groq-whisper",
            duration_seconds=4.2,
        )
        self.app.state.stt_manager.get_server_engine = MagicMock(return_value=engine)

        response = self.client.post(
            "/api/transcribe/file",
            files={"file": ("meeting.mp3", b"mock audio bytes", "audio/mpeg")},
            data={"engine": "groq-whisper", "api_key": "test-groq-key"},
        )

        self.assertEqual(response.status_code, 201, response.text)
        self.app.state.stt_manager.get_server_engine.assert_called_once_with(
            "groq-whisper",
            api_key="test-groq-key",
        )
        engine.transcribe_audio_bytes.assert_called_once_with(
            b"mock audio bytes",
            "meeting.mp3",
            "auto",
            "test-groq-key",
        )
        self.assertEqual(response.json()["engine"], "groq-whisper")


if __name__ == "__main__":
    unittest.main()
