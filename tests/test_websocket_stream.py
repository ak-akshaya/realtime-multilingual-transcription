import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.stt_engine import STTResult


class TestWebSocketStreaming(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp_dir.name) / "ws_test.db"
        settings = Settings(database_url=f"sqlite:///{db_path.as_posix()}", app_env="testing")
        self.app = create_app(settings)
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self.tmp_dir.cleanup()

    def test_realtime_client_transcript_flow_and_persistence(self) -> None:
        with self.client.websocket_connect("/ws/transcribe") as ws:
            ready = ws.receive_json()
            self.assertEqual(ready["type"], "ready")

            ws.send_json({"type": "ping"})
            self.assertEqual(ws.receive_json()["type"], "pong")

            ws.send_json({
                "type": "start",
                "engine": "browser-web-speech",
                "language": "auto",
                "title": "Live WS Hinglish Test",
                "tags": "ws,live",
            })
            started = ws.receive_json()
            self.assertEqual(started["type"], "started")

            ws.send_json({"type": "client_transcript", "text": "नमस्ते सभी को", "is_final": True, "confidence": 0.94})
            seg1 = ws.receive_json()
            self.assertEqual(seg1["type"], "segment")
            self.assertEqual(seg1["language"], "hi")

            ws.send_json({"type": "client_transcript", "text": "we are testing WebSockets.", "is_final": True, "confidence": 0.96})
            seg2 = ws.receive_json()
            self.assertEqual(seg2["type"], "segment")
            self.assertEqual(seg2["language"], "en")

            ws.send_json({"type": "stop", "save": True})
            stopped = ws.receive_json()
            self.assertEqual(stopped["type"], "stopped")
            self.assertTrue(stopped["saved"])
            saved = stopped["transcription"]
            self.assertEqual(saved["primary_language"], "hi-en")
            self.assertEqual(len(saved["segments"]), 2)

        # Verify persisted via REST API
        res = self.client.get(f"/api/transcriptions/{saved['id']}")
        self.assertEqual(res.status_code, 200)
        self.assertIn("नमस्ते", res.json()["display_text"])

    def test_realtime_binary_pcm16_audio_streaming(self) -> None:
        mock_engine = MagicMock()
        mock_engine.transcribe_pcm16.return_value = STTResult(
            text="नमस्ते, audio stream active है",
            language="hi-en",
            detected_languages=["hi", "en"],
            confidence=0.91,
            engine="whisper-local",
            duration_seconds=2.0,
        )
        self.app.state.stt_manager.get_server_engine = MagicMock(return_value=mock_engine)

        # Generate 2.2 seconds of non-silent 16kHz PCM16 audio
        t = np.linspace(0, 2.2, int(16000 * 2.2), endpoint=False)
        pcm_bytes = (0.25 * np.sin(2 * np.pi * 300 * t) * 32767).astype(np.int16).tobytes()

        with self.client.websocket_connect("/ws/transcribe") as ws:
            ws.receive_json()  # ready
            ws.send_json({
                "type": "start",
                "engine": "whisper-local",
                "sample_rate": 16000,
                "title": "PCM Stream",
                "api_key": "test-gemini-key",
            })
            ws.receive_json()  # started

            ws.send_bytes(pcm_bytes)
            msg = ws.receive_json()
            if msg["type"] == "status":
                msg = ws.receive_json()
            self.assertEqual(msg["type"], "segment")
            self.assertEqual(msg["language"], "hi-en")
            self.app.state.stt_manager.get_server_engine.assert_called_with(
                "whisper-local",
                api_key="test-gemini-key",
            )

            ws.send_json({"type": "stop", "save": True})
            stopped = ws.receive_json()
            self.assertTrue(stopped["saved"])
            self.assertEqual(stopped["transcription"]["engine"], "whisper-local")

    def test_groq_whisper_live_audio_receives_api_key(self) -> None:
        mock_engine = MagicMock()
        mock_engine.transcribe_pcm16.return_value = STTResult(
            text="नमस्ते, Groq live test.",
            language="hi-en",
            detected_languages=["en", "hi"],
            confidence=0.9,
            engine="groq-whisper",
            duration_seconds=10.0,
        )
        self.app.state.stt_manager.get_server_engine = MagicMock(return_value=mock_engine)

        samples = np.zeros(16000 * 10, dtype=np.int16)
        samples[1000:16000] = 10000
        pcm_bytes = samples.tobytes()

        with self.client.websocket_connect("/ws/transcribe") as ws:
            ws.receive_json()
            ws.send_json({
                "type": "start",
                "engine": "groq-whisper",
                "sample_rate": 16000,
                "api_key": "test-groq-key",
            })
            ws.receive_json()
            ws.send_bytes(pcm_bytes)

            message = ws.receive_json()
            if message["type"] == "status":
                message = ws.receive_json()
            self.assertEqual(message["type"], "segment")
            self.assertEqual(message["engine"], "groq-whisper")
            mock_engine.transcribe_pcm16.assert_called_once()
            self.assertEqual(mock_engine.transcribe_pcm16.call_args.args[3], "test-groq-key")
            self.app.state.stt_manager.get_server_engine.assert_called_with(
                "groq-whisper",
                api_key="test-groq-key",
            )

            ws.send_json({"type": "stop", "save": False})
            self.assertEqual(ws.receive_json()["type"], "stopped")


if __name__ == "__main__":
    unittest.main()

