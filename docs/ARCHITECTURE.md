# Architecture Overview — Audexa

## 1. High-Level Flow

```
Browser (Mic / Web Audio API / Web Speech API)
   │
   ├──► WebSocket (/ws/transcribe)
   │       ├── Binary Mode: 16kHz PCM16 audio ──► VAD Check ──► Groq Whisper / Gemini STT
   │       └── Hybrid Mode: Live speech events ────────────────► Language Analyzer (HI/EN/HI-EN)
   │                                                                   │
   │                                                                   ▼
   │                                                        Relational Database
   │                                                  (PostgreSQL / MySQL / SQLite)
   │
   └──► REST API (/api/*)
           ├── CRUD: /api/transcriptions (Create, Read, Search/Filter, Update, Delete)
           ├── File Upload: /api/transcribe/file (.wav, .mp3, .webm)
           ├── Export: /api/transcriptions/{id}/export?fmt=txt|json|csv
           ├── Analytics: /api/stats
           └── Open-Source TTS: /api/tts (piper / espeak-ng / browser speechSynthesis)
```

## 2. Relational Database Design

- **`transcriptions`**: Stores session metadata (`id`, `title`, `raw_text`, `edited_text`, `primary_language`, `detected_languages`, `engine`, `duration_seconds`, `word_count`, `confidence`, `status`, `tags`, `created_at`, `updated_at`).
- **`transcription_segments`**: Child table linked via `transcription_id` (`ON DELETE CASCADE`) storing timestamped multilingual segments (`sequence_no`, `text`, `language`, `start_sec`, `end_sec`, `confidence`, `is_final`).
- **`DatabaseManager`** abstracts SQL dialects and parameter placeholders across **PostgreSQL**, **MySQL (`PyMySQL`)**, and **SQLite**.

## 3. Pluggable STT & TTS Strategy
- **Self-Deployed Open-Source STT (`WhisperLocalEngine`)**: Supports `faster-whisper` or Hugging Face `transformers` Whisper with bilingual Hindi+English prompting and zero `ffmpeg` requirement for live PCM16 streams.
- **Cloud Multimodal STT (`GeminiSTTEngine`)**: Uses `google-genai` when `GEMINI_API_KEY` is provided.
- **Cloud Whisper STT (`GroqWhisperSTTEngine`)**: Uses Groq's multilingual Whisper transcription endpoint for uploads and live audio chunks; `GROQ_API_KEY` can be supplied in the UI or environment.
- **Groq live chunking**: PCM audio is sent in approximately 10-second requests to align with the endpoint's minimum billable duration; uploads support MP3 and other accepted audio formats.
- **Browser Live Speech (`browser-web-speech`)**: Enables zero-latency live demos on constrained cloud containers without GPU/high RAM.
- **Open-Source TTS (`TTSEngine`)**: Uses `piper` or `espeak-ng` if available on the host, falling back cleanly to browser `window.speechSynthesis` (`hi-IN` / `en-IN`).

