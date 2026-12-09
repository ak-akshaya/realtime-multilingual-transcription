from __future__ import annotations

import asyncio
import csv
import io
import json
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import JSONResponse, Response

from app.db.repository import TranscriptionRepository
from app.schemas.transcription import (
    DashboardStats,
    TTSRequest,
    TranscriptionCreate,
    TranscriptionListResponse,
    TranscriptionResponse,
    TranscriptionUpdate,
)
from app.services.language import analyze_multilingual_text
from app.services.stt_engine import STTEngineManager
from app.services.tts_engine import TTSEngine


router = APIRouter(prefix="/api", tags=["Transcriptions"])


def get_repo(request: Request) -> TranscriptionRepository:
    return request.app.state.repo


def get_stt_manager(request: Request) -> STTEngineManager:
    return request.app.state.stt_manager


def get_tts_engine(request: Request) -> TTSEngine:
    return request.app.state.tts_engine


@router.get("/health")
def health_check(request: Request) -> dict[str, Any]:
    db = request.app.state.db
    return {
        "status": "ok",
        "database_dialect": db.dialect,
        "app_env": request.app.state.settings.app_env,
    }


@router.get("/engines")
def list_engines(
    stt_manager: STTEngineManager = Depends(get_stt_manager),
    tts_engine: TTSEngine = Depends(get_tts_engine),
) -> dict[str, Any]:
    return {
        "stt_engines": stt_manager.available_engines(),
        "tts": tts_engine.status(),
    }


@router.get("/stats", response_model=DashboardStats)
def get_dashboard_stats(
    repo: TranscriptionRepository = Depends(get_repo),
) -> DashboardStats:
    return repo.get_stats()


@router.post("/analyze-language")
def analyze_text_endpoint(payload: dict[str, str]) -> dict[str, Any]:
    text = payload.get("text", "")
    analysis = analyze_multilingual_text(text)
    return {
        "primary_language": analysis.primary_language,
        "detected_languages": analysis.detected_languages,
        "word_count": analysis.word_count,
        "hindi_ratio": analysis.hindi_ratio,
        "english_ratio": analysis.english_ratio,
    }


@router.post(
    "/transcriptions",
    response_model=TranscriptionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_transcription(
    payload: TranscriptionCreate,
    repo: TranscriptionRepository = Depends(get_repo),
) -> TranscriptionResponse:
    return repo.create(payload)


@router.get("/transcriptions", response_model=TranscriptionListResponse)
def list_transcriptions(
    search: str = Query(default="", max_length=200),
    language: str = Query(default="all", max_length=32),
    status_filter: str = Query(default="all", alias="status", max_length=32),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    repo: TranscriptionRepository = Depends(get_repo),
) -> TranscriptionListResponse:
    return repo.list_transcriptions(
        search=search,
        language=language,
        status=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get("/transcriptions/{record_id}", response_model=TranscriptionResponse)
def get_transcription(
    record_id: str,
    repo: TranscriptionRepository = Depends(get_repo),
) -> TranscriptionResponse:
    item = repo.get_by_id(record_id)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Transcription '{record_id}' not found.",
        )
    return item


@router.patch("/transcriptions/{record_id}", response_model=TranscriptionResponse)
@router.put("/transcriptions/{record_id}", response_model=TranscriptionResponse)
def update_transcription(
    record_id: str,
    payload: TranscriptionUpdate,
    repo: TranscriptionRepository = Depends(get_repo),
) -> TranscriptionResponse:
    updated = repo.update(record_id, payload)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Transcription '{record_id}' not found.",
        )
    return updated


@router.delete("/transcriptions/{record_id}", status_code=status.HTTP_200_OK)
def delete_transcription(
    record_id: str,
    repo: TranscriptionRepository = Depends(get_repo),
) -> dict[str, Any]:
    deleted = repo.delete(record_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Transcription '{record_id}' not found.",
        )
    return {"deleted": True, "id": record_id}


@router.get("/transcriptions/{record_id}/export")
def export_transcription(
    record_id: str,
    fmt: str = Query(default="txt", pattern="^(txt|json|csv)$"),
    repo: TranscriptionRepository = Depends(get_repo),
) -> Response:
    item = repo.get_by_id(record_id)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Transcription '{record_id}' not found.",
        )

    safe_name = f"transcription-{record_id[:8]}"
    if fmt == "json":
        return Response(
            content=json.dumps(item.model_dump(), indent=2, ensure_ascii=False),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}.json"'},
        )

    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "title", "language", "engine", "word_count", "confidence", "created_at", "text"])
        writer.writerow([
            item.id,
            item.title,
            item.primary_language,
            item.engine,
            item.word_count,
            item.confidence,
            item.created_at,
            item.display_text,
        ])
        return Response(
            content=buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}.csv"'},
        )

    txt_content = (
        f"Title: {item.title}\n"
        f"Language: {item.primary_language} ({', '.join(item.detected_languages)})\n"
        f"Engine: {item.engine}\n"
        f"Created: {item.created_at}\n"
        f"Word Count: {item.word_count}\n"
        f"{'-' * 48}\n"
        f"{item.display_text}\n"
    )
    return Response(
        content=txt_content,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}.txt"'},
    )


@router.post("/transcribe/file", response_model=TranscriptionResponse, status_code=status.HTTP_201_CREATED)
async def transcribe_audio_file(
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(default=""),
    engine: str = Form(default="auto"),
    language: str = Form(default="auto"),
    tags: str = Form(default="audio-upload"),
    api_key: str = Form(default=""),
    gemini_api_key: str = Form(default=""),
    repo: TranscriptionRepository = Depends(get_repo),
    stt_manager: STTEngineManager = Depends(get_stt_manager),
) -> TranscriptionResponse:
    max_bytes = request.app.state.settings.max_upload_mb * 1024 * 1024
    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")
    if len(audio_bytes) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Audio file exceeds max limit of {request.app.state.settings.max_upload_mb} MB.",
        )

    provider_api_key = api_key.strip() or gemini_api_key.strip()
    try:
        stt_engine = stt_manager.get_server_engine(engine, api_key=provider_api_key or None)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    try:
        result = await asyncio.to_thread(
            stt_engine.transcribe_audio_bytes,
            audio_bytes,
            file.filename or "audio.wav",
            language,
            provider_api_key or None,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Transcription failed: {exc}") from exc

    if not result.text.strip():
        raise HTTPException(status_code=422, detail="No intelligible speech detected in audio.")

    session_title = title.strip() or f"Upload: {file.filename or 'audio'}"
    return repo.create(
        TranscriptionCreate(
            title=session_title,
            raw_text=result.text,
            primary_language=result.language,
            detected_languages=result.detected_languages,
            engine=result.engine,
            duration_seconds=result.duration_seconds,
            confidence=result.confidence,
            tags=tags,
        )
    )


@router.post("/tts")
async def text_to_speech(
    payload: TTSRequest,
    tts_engine: TTSEngine = Depends(get_tts_engine),
) -> Response:
    wav_bytes, backend = await asyncio.to_thread(
        tts_engine.synthesize_wav,
        payload.text,
        payload.language,
    )
    if wav_bytes is not None:
        return Response(
            content=wav_bytes,
            media_type="audio/wav",
            headers={"X-TTS-Backend": backend},
        )
    return JSONResponse(
        status_code=200,
        content={
            "mode": "browser",
            "backend": backend,
            "text": payload.text,
            "language": payload.language,
        },
    )

