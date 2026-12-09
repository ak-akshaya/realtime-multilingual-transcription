# QA Test Plan — Audexa Real-Time Multilingual Speech-to-Text

**Role Alignment:** IT Tester Intern — Procucev Enterprise Solutions Pvt. Ltd.  
**Scope:** Real-time multilingual transcription (Hindi + English / Hinglish), WebSocket audio & text streaming, Relational Database CRUD integrity, TTS playback, and UI/API error handling.

---

## 1. Test Strategy & Levels
1. **Unit Testing (`tests/test_language.py`)**
   - Validate Unicode Devanagari (`\u0900-\u097F`) and Latin script detection.
   - Validate code-switching detection (`hi`, `en`, `hi-en`) for mixed Devanagari+English and Romanized Hinglish.
   - Boundary checks on empty strings, whitespace, and punctuation-only input.
2. **Database & Repository Integration Testing (`tests/test_database_crud.py`)**
   - Verify relational schema creation (`transcriptions`, `transcription_segments`) and foreign key enforcement.
   - Verify CRUD operations: Create with nested segments, Read by ID, Search/Filter/Pagination, Update (`edited_text` recalculates `word_count` & `primary_language` while preserving `raw_text`), and Cascade Delete.
   - Verify aggregate analytics (`total_transcriptions`, `total_words`, `multilingual_count`, `avg_confidence`).
3. **REST API Contract & Negative Testing (`tests/test_api_endpoints.py`)**
   - HTTP status codes (`200`, `201`, `400`, `404`, `422`).
   - Input validation (whitespace-only fields rejected with `422`, empty upload rejected with `400`, invalid export format rejected with `422`).
   - UTF-8 preservation across `.txt`, `.json`, and `.csv` exports for Devanagari text.
   - Audio file upload (`POST /api/transcribe/file`) and TTS synthesis (`POST /api/tts`).
4. **Real-Time WebSocket Streaming Testing (`tests/test_websocket_stream.py`)**
   - Connection handshake (`ready`), heartbeat (`ping`/`pong`), `start`/`stop` session lifecycle.
   - Streaming multilingual `client_transcript` events and verifying real-time language enrichment.
   - Streaming binary PCM16 16kHz audio buffers, voice-activity filtering, and end-of-session database persistence.

---

## 2. Test Case Matrix

| ID | Category | Test Scenario | Expected Result | Automation |
|---|---|---|---|---|
| TC-01 | Language | Pure English sentence | `primary_language == "en"`, `english_ratio == 1.0` | `test_pure_english` |
| TC-02 | Language | Pure Hindi Devanagari sentence | `primary_language == "hi"`, `hindi_ratio == 1.0` | `test_pure_hindi_devanagari` |
| TC-03 | Language | Mixed Devanagari + English (`नमस्ते team, आज sprint...`) | `primary_language == "hi-en"`, `["en", "hi"]` | `test_mixed_hindi_devanagari_and_english` |
| TC-04 | Language | Romanized Hinglish (`Namaste, aaj ka deployment...`) | `primary_language == "hi-en"` | `test_romanized_hinglish_code_switching` |
| TC-05 | Language | Empty / punctuation-only string | `word_count == 0`, no crash | `test_empty_and_punctuation_only` |
| TC-06 | DB CRUD | Create session with 2 segments, edit text, delete | `raw_text` preserved; `word_count` updated; 0 orphan segments on delete | `test_create_read_update_delete_cascade` |
| TC-07 | DB Query | Search by keyword + filter by `hi-en` + compute stats | Matching records returned; KPI counts accurate | `test_search_filter_and_stats` |
| TC-08 | API Health | `GET /`, `GET /api/health`, `GET /api/engines` | `200 OK`, dialect & engine list returned | `test_health_and_frontend` |
| TC-09 | API CRUD | Full `POST -> GET -> PATCH -> EXPORT -> DELETE -> 404` | All transitions succeed; UTF-8 intact in TXT/JSON/CSV | `test_crud_and_export_lifecycle` |
| TC-10 | Negative | Blank title/text, missing ID, invalid format, empty WAV | `422` / `404` / `400` returned gracefully | `test_negative_validation_cases` |
| TC-11 | Audio/TTS | Upload `.wav` file + call `POST /api/tts` | `201 Created` on upload; `200 OK` on TTS | `test_audio_upload_and_tts` |
| TC-12 | WebSocket | Real-time `client_transcript` + `stop(save=True)` | Segments enriched live & persisted with segments in DB | `test_realtime_client_transcript_flow_and_persistence` |
| TC-13 | WebSocket | Binary PCM16 16kHz audio stream | Transcribed via STT engine and saved on stop | `test_realtime_binary_pcm16_audio_streaming` |

---

## 3. Running the Test Suite

```bash
# Built-in unittest runner (zero extra dependencies)
python -m unittest discover -s tests -v

# Or with pytest
pytest -v
```

