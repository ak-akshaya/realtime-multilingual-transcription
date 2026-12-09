import io
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.stt_engine import STTResult, decode_audio_bytes_to_float32


def make_test_wav_bytes(duration_sec: float = 0.5, sample_rate: int = 16000) -> bytes:
    t = np.linspace(0, duration_sec, int(sample_rate * duration_sec), endpoint=False)
    samples = (0.3 * np.sin(2 * np.pi * 440 * t) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(samples.tobytes())
    return buf.getvalue()


class TestAPIEndpoints(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp_dir.name) / "api_test.db"
        settings = Settings(database_url=f"sqlite:///{db_path.as_posix()}", app_env="testing")
        self.app = create_app(settings)
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self.tmp_dir.cleanup()

    def test_health_and_frontend(self) -> None:
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("Audexa", home.text)
        self.assertIn('id="providerApiKey"', home.text)

        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["status"], "ok")
        self.assertEqual(health.json()["database_dialect"], "sqlite")

        engines = self.client.get("/api/engines")
        self.assertEqual(engines.status_code, 200)
        self.assertTrue(len(engines.json()["stt_engines"]) >= 3)

    def test_crud_and_export_lifecycle(self) -> None:
        create_res = self.client.post(
            "/api/transcriptions",
            json={
                "title": "API CRUD Test",
                "raw_text": "नमस्ते Procucev, integration tests pass हो गए।",
                "engine": "browser-web-speech",
                "duration_seconds": 3.2,
                "tags": "qa,api",
            },
        )
        self.assertEqual(create_res.status_code, 201)
        created = create_res.json()
        rec_id = created["id"]
        self.assertEqual(created["primary_language"], "hi-en")

        list_res = self.client.get("/api/transcriptions?search=Procucev")
        self.assertEqual(list_res.status_code, 200)
        self.assertEqual(list_res.json()["total"], 1)

        patch_res = self.client.patch(
            f"/api/transcriptions/{rec_id}",
            json={"title": "API CRUD Updated", "status": "archived"},
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertEqual(patch_res.json()["title"], "API CRUD Updated")
        self.assertEqual(patch_res.json()["status"], "archived")

        for fmt in ("txt", "json", "csv"):
            exp = self.client.get(f"/api/transcriptions/{rec_id}/export?fmt={fmt}")
            self.assertEqual(exp.status_code, 200)
            self.assertIn("Procucev", exp.text)

        del_res = self.client.delete(f"/api/transcriptions/{rec_id}")
        self.assertEqual(del_res.status_code, 200)

        missing = self.client.get(f"/api/transcriptions/{rec_id}")
        self.assertEqual(missing.status_code, 404)

    def test_negative_validation_cases(self) -> None:
        bad_create = self.client.post(
            "/api/transcriptions",
            json={"title": "   ", "raw_text": "   "},
        )
        self.assertEqual(bad_create.status_code, 422)

        missing_delete = self.client.delete("/api/transcriptions/non-existent-id")
        self.assertEqual(missing_delete.status_code, 404)

        bad_export = self.client.get("/api/transcriptions/any-id/export?fmt=xml")
        self.assertEqual(bad_export.status_code, 422)

        empty_upload = self.client.post(
            "/api/transcribe/file",
            files={"file": ("empty.wav", b"", "audio/wav")},
        )
        self.assertEqual(empty_upload.status_code, 400)

    def test_audio_upload_and_tts(self) -> None:
        mock_engine = MagicMock()
        mock_engine.transcribe_audio_bytes.return_value = STTResult(
            text="नमस्ते, audio upload verified.",
            language="hi-en",
            detected_languages=["hi", "en"],
            confidence=0.96,
            engine="whisper-local",
            duration_seconds=0.5,
        )
        self.app.state.stt_manager.get_server_engine = MagicMock(return_value=mock_engine)

        wav_bytes = make_test_wav_bytes()
        upload_res = self.client.post(
            "/api/transcribe/file",
            files={"file": ("sample.wav", wav_bytes, "audio/wav")},
            data={
                "title": "Uploaded WAV",
                "engine": "whisper-local",
                "language": "auto",
                "gemini_api_key": "test-gemini-key",
            },
        )
        self.assertEqual(upload_res.status_code, 201)
        self.app.state.stt_manager.get_server_engine.assert_called_once_with(
            "whisper-local",
            api_key="test-gemini-key",
        )
        body = upload_res.json()
        self.assertEqual(body["primary_language"], "hi-en")
        self.assertEqual(body["engine"], "whisper-local")

        tts_res = self.client.post(
            "/api/tts",
            json={"text": "नमस्ते, test completed.", "language": "hi-IN"},
        )
        self.assertEqual(tts_res.status_code, 200)

    def test_pyav_audio_decoder_regression(self) -> None:
        wav_bytes = make_test_wav_bytes(duration_sec=0.5, sample_rate=16000)
        # Force PyAV decode path by using non-.wav extension
        audio, duration = decode_audio_bytes_to_float32(wav_bytes, filename="clip.webm", target_sr=16000)
        self.assertEqual(audio.dtype, np.float32)
        self.assertAlmostEqual(duration, 0.5, places=2)


if __name__ == "__main__":
    unittest.main()

