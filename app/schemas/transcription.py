from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field, field_validator


LanguageCode = Literal["hi", "en", "hi-en", "other"]
TranscriptStatus = Literal["recording", "completed", "archived"]


class SegmentCreate(BaseModel):
    sequence_no: int = Field(default=0, ge=0)
    text: str = Field(..., min_length=1, max_length=10000)
    language: str = Field(default="hi-en", max_length=16)
    start_sec: float = Field(default=0.0, ge=0.0)
    end_sec: float = Field(default=0.0, ge=0.0)
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    is_final: bool = True


class SegmentResponse(SegmentCreate):
    id: int
    transcription_id: str


class TranscriptionCreate(BaseModel):
    title: str = Field(default="Untitled Session", min_length=1, max_length=255)
    raw_text: str = Field(..., min_length=1, max_length=100000)
    edited_text: str | None = Field(default=None, max_length=100000)
    primary_language: str | None = Field(default=None, max_length=32)
    detected_languages: list[str] | None = None
    engine: str = Field(default="browser-web-speech", min_length=1, max_length=64)
    duration_seconds: float = Field(default=0.0, ge=0.0, le=86400.0)
    confidence: float = Field(default=0.92, ge=0.0, le=1.0)
    status: TranscriptStatus = "completed"
    tags: str = Field(default="", max_length=255)
    segments: list[SegmentCreate] = Field(default_factory=list)

    @field_validator("title", "raw_text", mode="before")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        if isinstance(value, str):
            cleaned = value.strip()
            if not cleaned:
                raise ValueError("Field cannot be empty or whitespace only.")
            return cleaned
        return value


class TranscriptionUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    edited_text: str | None = Field(default=None, min_length=1, max_length=100000)
    primary_language: str | None = Field(default=None, max_length=32)
    status: TranscriptStatus | None = None
    tags: str | None = Field(default=None, max_length=255)

    @field_validator("title", "edited_text", mode="before")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            cleaned = value.strip()
            if not cleaned:
                raise ValueError("Field cannot be empty or whitespace only.")
            return cleaned
        return value


class TranscriptionResponse(BaseModel):
    id: str
    title: str
    raw_text: str
    edited_text: str | None
    display_text: str
    primary_language: str
    detected_languages: list[str]
    engine: str
    duration_seconds: float
    word_count: int
    confidence: float
    status: str
    tags: str
    created_at: str
    updated_at: str
    segments: list[SegmentResponse] = Field(default_factory=list)


class TranscriptionListResponse(BaseModel):
    items: list[TranscriptionResponse]
    total: int
    limit: int
    offset: int


class DashboardStats(BaseModel):
    total_transcriptions: int
    total_words: int
    multilingual_count: int
    hindi_count: int
    english_count: int
    avg_confidence: float
    total_duration_seconds: float


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=5000)
    language: str = Field(default="hi-IN", max_length=16)

