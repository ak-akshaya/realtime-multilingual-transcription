-- Relational Database Schema for Real-Time Multilingual Speech-to-Text
-- Compatible with PostgreSQL 14+, MySQL 8+, and SQLite 3.35+

CREATE TABLE IF NOT EXISTS transcriptions (
    id VARCHAR(36) PRIMARY KEY,
    title VARCHAR(255) NOT NULL,
    raw_text TEXT NOT NULL,
    edited_text TEXT,
    primary_language VARCHAR(32) NOT NULL DEFAULT 'hi-en',
    detected_languages TEXT NOT NULL DEFAULT '[]',
    engine VARCHAR(64) NOT NULL DEFAULT 'browser-web-speech',
    duration_seconds DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    word_count INTEGER NOT NULL DEFAULT 0,
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    status VARCHAR(32) NOT NULL DEFAULT 'completed',
    tags VARCHAR(255) NOT NULL DEFAULT '',
    created_at VARCHAR(40) NOT NULL,
    updated_at VARCHAR(40) NOT NULL
);

CREATE TABLE IF NOT EXISTS transcription_segments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transcription_id VARCHAR(36) NOT NULL,
    sequence_no INTEGER NOT NULL DEFAULT 0,
    text TEXT NOT NULL,
    language VARCHAR(16) NOT NULL DEFAULT 'hi-en',
    start_sec DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    end_sec DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    is_final INTEGER NOT NULL DEFAULT 1,
    CONSTRAINT fk_transcription
        FOREIGN KEY (transcription_id)
        REFERENCES transcriptions (id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_transcriptions_created_at
    ON transcriptions (created_at);

CREATE INDEX IF NOT EXISTS idx_transcriptions_language
    ON transcriptions (primary_language);

CREATE INDEX IF NOT EXISTS idx_transcriptions_status
    ON transcriptions (status);

CREATE INDEX IF NOT EXISTS idx_segments_transcription_id
    ON transcription_segments (transcription_id);

