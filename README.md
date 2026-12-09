# Audexa — Real-Time Multilingual Speech-to-Text & CRUD Dashboard

**Assignment:** Procucev Enterprise Solutions Pvt. Ltd. — IT Tester Intern / AI Tech Hiring Assignment  
**Tech Stack:** Python (FastAPI, WebSockets, Uvicorn) · PostgreSQL / MySQL / SQLite · Groq Whisper API + Optional Gemini API + Browser Web Speech Hybrid · Open-Source TTS (`espeak-ng` / Web SpeechSynthesis) · Vanilla HTML/CSS/JS

---

## Key Features

1. **Real-Time Multilingual Transcription (Hindi + English / Hinglish)**
   - Streams audio & speech events over **WebSocket (`/ws/transcribe`)** with live waveform visualization, word counter, elapsed timer, and inline language badges (`HI`, `EN`, `HI + EN`).
   - Supports **Groq Whisper** (`whisper-large-v3-turbo`) for multilingual audio uploads and live audio chunks, **Gemini API (`google-genai`)**, and **Browser Live Speech (`en-IN` / `hi-IN`)**.
   - Select Gemini or Groq to enter that provider's API key in the live studio. Keys are used for requests and are not saved by the page.
   - Groq live transcription is sent in approximately 10-second chunks; provider usage limits and charges may apply.
   - Automatic script & code-switching detection (`app/services/language.py`) recognizing Devanagari (`\u0900-\u097F`), English, and Romanized Hinglish.

2. **Relational Database & Full CRUD Dashboard**
   - Portable relational adapter (`app/db/database.py`) supporting **PostgreSQL**, **MySQL (`PyMySQL`)**, and **SQLite** with foreign-key cascading (`transcriptions` -> `transcription_segments`).
   - **Create:** Save live mic sessions, upload `.wav`/`.mp3`/`.webm` audio files (`POST /api/transcribe/file`), or create manual entries.
   - **Read:** Search across titles, transcripts, and tags; filter by language (`hi-en`, `hi`, `en`) and status; inspect segment-by-segment timelines.
   - **Update:** Edit titles, transcript text (automatically recalculates word count & language tags while preserving `raw_text`), status, and tags (`PATCH /api/transcriptions/{id}`).
   - **Delete:** Delete records with cascade cleanup of child segments (`DELETE /api/transcriptions/{id}`).
   - **Export & Open-Source TTS:** Download transcripts as `.txt`, `.json`, or `.csv`, and listen via open-source `espeak-ng` or browser `speechSynthesis`.

3. **IT Tester / QA Engineering Focus**
   - Automated unit, database integration, REST API contract, negative validation, and WebSocket streaming test suite (`tests/`).
   - Detailed QA Test Plan & Test Case Matrix in [`docs/TEST_PLAN.md`](docs/TEST_PLAN.md).
   - System Architecture notes in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## Project Structure

```text
audexa/
├── app/
│   ├── api/            # REST CRUD endpoints & /ws/transcribe WebSocket handler
│   ├── db/             # PostgreSQL / MySQL / SQLite database adapter & repository
│   ├── schemas/        # Pydantic v2 validation models
│   ├── services/       # Multilingual analyzer, Groq/Gemini STT, Open-source TTS
│   ├── config.py       # Environment configuration
│   └── main.py         # FastAPI entry point
├── docs/
│   ├── ARCHITECTURE.md
│   └── TEST_PLAN.md
├── sql/
│   └── schema.sql      # Relational DDL reference
├── static/             # Live studio & history CRUD dashboard UI
├── tests/              # Automated unit, DB, API, and WebSocket tests
├── Dockerfile
├── docker-compose.yml  # App + PostgreSQL 16
└── render.yaml         # Cloud deployment blueprint
```

---

## Quick Start (Local)

1. **Create & configure `.env`** (optional — defaults to local SQLite):
   ```bash
   cp .env.example .env
   ```
   Or enter a Gemini or Groq API key in the live studio when selecting its engine.
2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
3. **Run the application:**
   ```bash
   uvicorn app.main:app --reload --host 127.0.0.1 --port 8500
   ```
   *(If port `8000` is free on your system you can use `--port 8000`, though on Windows port `8000` is often reserved by Hyper-V/WSL2/existing services and raises `WinError 10013`.)*
4. Open **http://127.0.0.1:8500** (UI) or **http://127.0.0.1:8500/docs** (Swagger API Docs).

---

## Quick Start with Docker + PostgreSQL

```bash
docker compose up --build
```
This boots **PostgreSQL 16** + **Audexa** wired via `DATABASE_URL=postgresql://audexa:audexa_password@db:5432/audexa`.

---

## Running the Automated Test Suite

```bash
python -m unittest discover -s tests -v
```

---

## Publishing to GitHub & Deploying to Cloud

### 1. Publish to GitHub
```bash
git init
git add .
git commit -m "feat: real-time multilingual speech-to-text app with CRUD dashboard and QA suite"
git branch -M main
git remote add origin https://github.com/<your-username>/audexa-multilingual-stt.git
git push -u origin main
```

### 2. Deploy to Cloud (Render Blueprint — Free Tier with PostgreSQL)
1. Push this repository to GitHub.
2. Go to [Render Dashboard](https://dashboard.render.com/) -> **New +** -> **Blueprint**.
3. Connect your GitHub repository — Render automatically detects `render.yaml`, provisions a managed **PostgreSQL** database (`audexa-db`), builds the `Dockerfile`, and exposes the live HTTPS URL (required for browser microphone access!).
4. *(Optional)* Add `GROQ_API_KEY` or `GEMINI_API_KEY` in Render Environment Variables to enable cloud STT alongside Browser Live Speech.

