from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


class TTSEngine:
    """Open-source-first Text-to-Speech synthesizer with clean browser fallback."""

    @staticmethod
    def detect_server_backend() -> str:
        if shutil.which("piper"):
            return "piper"
        if shutil.which("espeak-ng"):
            return "espeak-ng"
        if shutil.which("espeak"):
            return "espeak"
        return "browser-speech-synthesis"

    def synthesize_wav(self, text: str, language: str = "hi-IN") -> tuple[bytes | None, str]:
        """Attempt open-source server-side WAV synthesis; return (None, 'browser') if unavailable."""
        backend = self.detect_server_backend()
        if backend in ("espeak-ng", "espeak"):
            voice = "hi" if language.lower().startswith("hi") else "en-in"
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                out_path = tmp.name
            try:
                subprocess.run(
                    [backend, "-v", voice, "-w", out_path, text],
                    check=True,
                    capture_output=True,
                    timeout=15,
                )
                wav_bytes = Path(out_path).read_bytes()
                return wav_bytes, backend
            except Exception:
                return None, "browser-speech-synthesis"
            finally:
                Path(out_path).unlink(missing_ok=True)

        return None, "browser-speech-synthesis"

    def status(self) -> dict[str, Any]:
        backend = self.detect_server_backend()
        return {
            "backend": backend,
            "server_audio_supported": backend != "browser-speech-synthesis",
            "fallback": "window.speechSynthesis (hi-IN / en-IN)",
        }

