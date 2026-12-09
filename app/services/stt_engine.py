from __future__ import annotations

import io
import os
import wave
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import httpx
import numpy as np

from app.config import Settings
from app.services.language import analyze_multilingual_text


@dataclass
class STTResult:
    text: str
    language: str
    detected_languages: list[str]
    confidence: float
    engine: str
    duration_seconds: float


def pcm16_to_wav_bytes(pcm_bytes: bytes, sample_rate: int = 16000, channels: int = 1) -> bytes:
    """Wrap raw 16-bit signed little-endian PCM bytes into a valid WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def has_voice_activity(pcm_bytes: bytes, rms_threshold: float = 0.0015) -> bool:
    """Simple energy-based VAD so pure silence is not sent to STT."""
    if not pcm_bytes or len(pcm_bytes) < 320:
        return False
    samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
    rms = float(np.sqrt(np.mean(np.square(samples))))
    return rms >= rms_threshold


class BaseSTTEngine(ABC):
    name: str

    @abstractmethod
    def is_available(self) -> bool:
        ...

    @abstractmethod
    def transcribe_pcm16(
        self,
        pcm_bytes: bytes,
        sample_rate: int = 16000,
        language_hint: str = "auto",
        api_key: str | None = None,
    ) -> STTResult:
        ...

    @abstractmethod
    def transcribe_audio_bytes(
        self,
        audio_bytes: bytes,
        filename: str,
        language_hint: str = "auto",
        api_key: str | None = None,
    ) -> STTResult:
        ...


class GeminiSTTEngine(BaseSTTEngine):
    """Gemini API multilingual Speech-to-Text adapter."""

    name = "gemini-live"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def has_sdk(self) -> bool:
        try:
            from google import genai  # type: ignore  # noqa: F401
            return True
        except ImportError:
            return False

    def _resolve_api_key(self, api_key: str | None = None) -> str:
        if api_key and api_key.strip():
            return api_key.strip()
        if self.settings.gemini_api_key.strip():
            return self.settings.gemini_api_key.strip()
        env_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if env_key:
            return env_key
        try:
            from dotenv import dotenv_values  # type: ignore

            return str(dotenv_values(".env").get("GEMINI_API_KEY") or "").strip()
        except Exception:
            return ""

    def is_available(self, api_key: str | None = None) -> bool:
        return bool(self._resolve_api_key(api_key)) and self.has_sdk()

    def transcribe_pcm16(
        self,
        pcm_bytes: bytes,
        sample_rate: int = 16000,
        language_hint: str = "auto",
        api_key: str | None = None,
    ) -> STTResult:
        wav_bytes = pcm16_to_wav_bytes(pcm_bytes, sample_rate=sample_rate)
        duration = len(pcm_bytes) / float(sample_rate * 2) if sample_rate > 0 else 0.0
        result = self._transcribe_inline_bytes(
            wav_bytes,
            "audio/wav",
            language_hint,
            api_key=api_key,
        )
        result.duration_seconds = round(duration, 2)
        return result

    def transcribe_audio_bytes(
        self,
        audio_bytes: bytes,
        filename: str,
        language_hint: str = "auto",
        api_key: str | None = None,
    ) -> STTResult:
        ext = os.path.splitext(filename)[1].lower()
        mime_map = {
            ".wav": "audio/wav",
            ".mp3": "audio/mp3",
            ".webm": "audio/webm",
            ".ogg": "audio/ogg",
            ".m4a": "audio/mp4",
        }
        mime_type = mime_map.get(ext, "audio/wav")
        return self._transcribe_inline_bytes(
            audio_bytes,
            mime_type,
            language_hint,
            api_key=api_key,
        )

    def _transcribe_inline_bytes(
        self,
        audio_bytes: bytes,
        mime_type: str,
        language_hint: str,
        api_key: str | None = None,
    ) -> STTResult:
        from google import genai  # type: ignore
        from google.genai import types  # type: ignore

        effective_key = self._resolve_api_key(api_key)
        if not effective_key:
            raise RuntimeError(
                "Gemini API Key is required. Paste it in the Gemini API Key box or set GEMINI_API_KEY in .env."
            )

        client = genai.Client(api_key=effective_key)
        prompt = (
            "Transcribe the spoken audio verbatim in real time. "
            "The speaker may switch between Hindi and English (Hinglish). "
            "Write Hindi words in Devanagari script and English words in English script. "
            f"Language hint: {language_hint}. "
            "If the audio contains only silence or background noise, return an empty string. "
            "Return ONLY the transcribed text."
        )
        models_to_try = [self.settings.gemini_model]
        for fallback in ("gemini-3.8-flash", "gemini-2.5-flash"):
            if fallback not in models_to_try:
                models_to_try.append(fallback)

        response = None
        last_err: Exception | None = None
        for model_name in models_to_try:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=[
                        prompt,
                        types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
                    ],
                )
                break
            except Exception as exc:
                error_text = str(exc).lower()
                if "api_key_invalid" in error_text or "api key not valid" in error_text:
                    raise RuntimeError(
                        "Gemini rejected this API key. Use a valid Gemini API key from "
                        "https://aistudio.google.com/apikey, remove any quotes or extra spaces, "
                        "or clear the key box to use GEMINI_API_KEY from .env."
                    ) from exc
                if "resource_exhausted" in error_text or "quota exceeded" in error_text:
                    raise RuntimeError(
                        "Gemini quota is exhausted for this API key/project. Wait for the quota "
                        "reset or review Google AI Studio usage and billing. Use Browser Live "
                        "Speech for live transcription without Gemini requests."
                    ) from exc
                if "currently experiencing high demand" in error_text or "503 unavailable" in error_text:
                    raise RuntimeError(
                        "Gemini is temporarily unavailable due to high demand. Wait a few minutes "
                        "and try again, or use Browser Live Speech for live transcription."
                    ) from exc
                last_err = exc
                if "404" in str(exc) or "not found" in str(exc).lower():
                    continue
                raise

        if response is None:
            raise last_err or RuntimeError("Gemini transcription failed.")

        text = (response.text or "").strip()
        if text.lower() in {"...", "[silence]", "silence", "no speech", "(silence)"}:
            text = ""

        analysis = analyze_multilingual_text(text)
        return STTResult(
            text=text,
            language=analysis.primary_language,
            detected_languages=analysis.detected_languages,
            confidence=0.95 if text else 0.0,
            engine=self.name,
            duration_seconds=0.0,
        )


class GroqWhisperSTTEngine(BaseSTTEngine):
    """Groq-hosted Whisper multilingual transcription adapter."""

    name = "groq-whisper"
    endpoint = "https://api.groq.com/openai/v1/audio/transcriptions"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def is_available(self) -> bool:
        return True

    def _resolve_api_key(self, api_key: str | None = None) -> str:
        if api_key and api_key.strip():
            return api_key.strip()
        if self.settings.groq_api_key.strip():
            return self.settings.groq_api_key.strip()
        env_key = os.environ.get("GROQ_API_KEY", "").strip()
        if env_key:
            return env_key
        try:
            from dotenv import dotenv_values

            return str(dotenv_values(".env").get("GROQ_API_KEY") or "").strip()
        except Exception:
            return ""

    def has_api_key(self, api_key: str | None = None) -> bool:
        return bool(self._resolve_api_key(api_key))

    def transcribe_pcm16(
        self,
        pcm_bytes: bytes,
        sample_rate: int = 16000,
        language_hint: str = "auto",
        api_key: str | None = None,
    ) -> STTResult:
        duration = len(pcm_bytes) / float(sample_rate * 2) if sample_rate > 0 else 0.0
        result = self._transcribe_audio(
            pcm16_to_wav_bytes(pcm_bytes, sample_rate=sample_rate),
            "audio.wav",
            language_hint,
            api_key,
        )
        result.duration_seconds = round(duration, 2)
        return result

    def transcribe_audio_bytes(
        self,
        audio_bytes: bytes,
        filename: str,
        language_hint: str = "auto",
        api_key: str | None = None,
    ) -> STTResult:
        return self._transcribe_audio(audio_bytes, filename, language_hint, api_key)

    def _transcribe_audio(
        self,
        audio_bytes: bytes,
        filename: str,
        language_hint: str,
        api_key: str | None,
    ) -> STTResult:
        effective_key = self._resolve_api_key(api_key)
        if not effective_key:
            raise RuntimeError(
                "Groq API key is required. Enter it in the provider API key box or set GROQ_API_KEY in .env."
            )

        extension = os.path.splitext(filename)[1].lower()
        mime_type = {
            ".mp3": "audio/mpeg",
            ".wav": "audio/wav",
            ".webm": "audio/webm",
            ".ogg": "audio/ogg",
            ".m4a": "audio/mp4",
            ".mp4": "audio/mp4",
            ".mpeg": "audio/mpeg",
            ".mpga": "audio/mpeg",
            ".flac": "audio/flac",
        }.get(extension, "application/octet-stream")
        form_data = {
            "model": self.settings.groq_model,
            "response_format": "verbose_json",
            "temperature": "0",
            "prompt": (
                "Transcribe Hindi and English speech verbatim. Write Hindi in Devanagari "
                "and English in English script. Preserve language switching."
            ),
        }
        if language_hint in ("hi", "en"):
            form_data["language"] = language_hint

        try:
            response = httpx.post(
                self.endpoint,
                headers={"Authorization": f"Bearer {effective_key}"},
                data=form_data,
                files={"file": (filename, audio_bytes, mime_type)},
                timeout=90.0,
            )
        except httpx.TimeoutException as exc:
            raise RuntimeError("Groq transcription timed out. Try again or use a shorter audio file.") from exc
        except httpx.RequestError as exc:
            raise RuntimeError(f"Could not reach the Groq transcription API: {exc}") from exc

        if not response.is_success:
            detail = response.text
            try:
                body = response.json()
                error = body.get("error") if isinstance(body, dict) else None
                if isinstance(error, dict):
                    detail = str(error.get("message") or detail)
            except ValueError:
                pass

            if response.status_code in (401, 403):
                raise RuntimeError(
                    "Groq rejected this API key. Create a valid key at https://console.groq.com/keys "
                    "or clear the key box to use GROQ_API_KEY from .env."
                )
            if response.status_code == 429:
                raise RuntimeError(
                    "Groq request limit or quota reached. Check your Groq console usage and limits."
                )
            if response.status_code >= 500:
                raise RuntimeError(
                    "Groq transcription is temporarily unavailable. Try again shortly."
                )
            raise RuntimeError(f"Groq transcription failed (HTTP {response.status_code}): {detail}")

        try:
            payload = response.json()
        except ValueError as exc:
            raise RuntimeError("Groq returned an invalid transcription response.") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("text"), str):
            raise RuntimeError("Groq returned an invalid transcription response.")

        text = payload["text"].strip()
        analysis = analyze_multilingual_text(text)
        duration = float(payload.get("duration") or 0.0)
        return STTResult(
            text=text,
            language=analysis.primary_language,
            detected_languages=analysis.detected_languages,
            confidence=0.9 if text else 0.0,
            engine=self.name,
            duration_seconds=round(duration, 2),
        )


class STTEngineManager:
    """Selects and manages active browser and server-side STT engines."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.gemini = GeminiSTTEngine(settings)
        self.groq = GroqWhisperSTTEngine(settings)

    def available_engines(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "browser-web-speech",
                "label": "Browser Live Speech (en-IN / hi-IN)",
                "type": "client-realtime",
                "available": True,
                "configured": True,
                "description": "Real-time browser speech recognition streamed over WebSocket.",
            },
            {
                "id": "gemini-live",
                "label": f"Gemini Live / API ({self.settings.gemini_model})",
                "type": "cloud-api",
                "available": self.gemini.has_sdk(),
                "configured": self.gemini.is_available(),
                "description": "Multilingual Hindi+English transcription using an on-the-spot or .env Gemini API key.",
            },
            {
                "id": "groq-whisper",
                "label": f"Groq Whisper ({self.settings.groq_model})",
                "type": "cloud-api",
                "available": self.groq.is_available(),
                "configured": self.groq.has_api_key(),
                "description": "Multilingual Whisper transcription for audio uploads and live audio chunks.",
            },
        ]

    def get_server_engine(self, preferred: str | None = None, api_key: str | None = None) -> BaseSTTEngine:
        choice = (preferred or self.settings.stt_engine or "gemini").lower()
        if choice == "auto":
            if self.gemini.is_available(api_key=api_key):
                return self.gemini
            if self.groq.has_api_key(api_key=api_key):
                return self.groq
            raise RuntimeError(
                "Select Gemini or Groq Whisper and enter its API key, or configure the key in .env."
            )
        if choice in ("gemini", "gemini-live"):
            if self.gemini.is_available(api_key=api_key):
                return self.gemini
            raise RuntimeError(
                "Gemini API Key is required. Enter it in the Gemini API Key box or set GEMINI_API_KEY in .env."
            )
        if choice in ("groq", "groq-whisper"):
            if self.groq.has_api_key(api_key=api_key):
                return self.groq
            raise RuntimeError(
                "Groq API key is required. Enter it in the provider API key box or set GROQ_API_KEY in .env."
            )
        raise RuntimeError(
            f"Unsupported server STT engine '{choice}'. Select Gemini Live or Groq Whisper."
        )
