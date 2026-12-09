from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.schemas.transcription import SegmentCreate, TranscriptionCreate
from app.services.language import analyze_multilingual_text
from app.services.stt_engine import has_voice_activity


ws_router = APIRouter()


@ws_router.websocket("/ws/transcribe")
async def websocket_transcribe(websocket: WebSocket) -> None:
    await websocket.accept()

    repo = websocket.app.state.repo
    stt_manager = websocket.app.state.stt_manager

    engine_name = "browser-web-speech"
    language_hint = "auto"
    sample_rate = 16000
    session_title = "Live Multilingual Session"
    tags = "live"
    api_key = ""
    started_at = time.monotonic()

    pcm_buffer = bytearray()
    segments: list[SegmentCreate] = []
    sequence_no = 0
    chunk_byte_threshold = sample_rate * 2 * 2  # ~2 seconds of 16kHz PCM16 mono

    chunk_queue: asyncio.Queue[tuple[bytes, str, str, int, str] | None] = asyncio.Queue()

    async def safe_send(payload: dict[str, Any]) -> None:
        try:
            await websocket.send_json(payload)
        except Exception:
            pass

    async def process_audio_chunk(
        audio_chunk: bytes,
        cur_engine: str,
        cur_lang: str,
        cur_sr: int,
        cur_key: str,
    ) -> None:
        nonlocal sequence_no
        if not has_voice_activity(audio_chunk):
            await safe_send({"type": "status", "message": "Listening for speech..."})
            return

        try:
            await safe_send({
                "type": "status",
                "message": f"Transcribing with {cur_engine}...",
            })
            engine = stt_manager.get_server_engine(cur_engine, api_key=cur_key or None)
            result = await asyncio.to_thread(
                engine.transcribe_pcm16,
                audio_chunk,
                cur_sr,
                cur_lang,
                cur_key or None,
            )
        except Exception as exc:
            await safe_send({"type": "error", "message": str(exc)})
            return

        if not result.text.strip():
            await safe_send({"type": "status", "message": "Listening for speech..."})
            return

        sequence_no += 1
        elapsed = round(time.monotonic() - started_at, 2)
        seg_start = max(0.0, round(elapsed - result.duration_seconds, 2))
        segment = SegmentCreate(
            sequence_no=sequence_no,
            text=result.text.strip(),
            language=result.language,
            start_sec=seg_start,
            end_sec=elapsed,
            confidence=result.confidence,
            is_final=True,
        )
        segments.append(segment)

        await safe_send({
            "type": "segment",
            "sequence_no": sequence_no,
            "text": segment.text,
            "language": segment.language,
            "detected_languages": result.detected_languages,
            "confidence": segment.confidence,
            "start_sec": segment.start_sec,
            "end_sec": segment.end_sec,
            "is_final": True,
            "engine": result.engine,
        })

    async def worker_loop() -> None:
        while True:
            item = await chunk_queue.get()
            try:
                if item is None:
                    break
                await process_audio_chunk(*item)
            finally:
                chunk_queue.task_done()

    worker_task = asyncio.create_task(worker_loop())

    def enqueue_pcm_buffer(min_bytes: int = 3200) -> None:
        if len(pcm_buffer) < min_bytes:
            pcm_buffer.clear()
            return
        audio_chunk = bytes(pcm_buffer)
        pcm_buffer.clear()
        chunk_queue.put_nowait((audio_chunk, engine_name, language_hint, sample_rate, api_key))

    await websocket.send_json({
        "type": "ready",
        "message": "WebSocket connected. Send 'start' to begin live transcription.",
    })

    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break

            if message.get("bytes") is not None:
                pcm_buffer.extend(message["bytes"])
                if len(pcm_buffer) >= chunk_byte_threshold:
                    enqueue_pcm_buffer(min_bytes=3200)
                continue

            raw_text = message.get("text")
            if raw_text is None:
                continue

            try:
                data: dict[str, Any] = json.loads(raw_text)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "message": "Invalid JSON frame."})
                continue

            msg_type = data.get("type", "")

            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            if msg_type == "switch_engine":
                engine_name = str(data.get("engine") or engine_name)
                chunk_seconds = 10 if engine_name == "groq-whisper" else 2
                chunk_byte_threshold = max(16000, sample_rate * 2 * chunk_seconds)
                if data.get("api_key"):
                    api_key = str(data["api_key"]).strip()
                await websocket.send_json({"type": "engine_switched", "engine": engine_name})
                continue

            if msg_type == "start":
                engine_name = str(data.get("engine") or "browser-web-speech")
                language_hint = str(data.get("language") or "auto")
                sample_rate = int(data.get("sample_rate") or 16000)
                chunk_seconds = 10 if engine_name == "groq-whisper" else 2
                chunk_byte_threshold = max(16000, sample_rate * 2 * chunk_seconds)
                session_title = str(data.get("title") or "Live Multilingual Session")
                tags = str(data.get("tags") or "live")
                api_key = str(data.get("api_key") or "").strip()
                started_at = time.monotonic()
                pcm_buffer.clear()
                segments.clear()
                sequence_no = 0
                await websocket.send_json({
                    "type": "started",
                    "engine": engine_name,
                    "language": language_hint,
                    "sample_rate": sample_rate,
                })
                continue

            if msg_type == "client_transcript":
                text = str(data.get("text") or "").strip()
                if not text:
                    continue
                is_final = bool(data.get("is_final", True))
                confidence = float(data.get("confidence", 0.92))
                analysis = analyze_multilingual_text(text)

                if is_final:
                    sequence_no += 1
                    elapsed = round(time.monotonic() - started_at, 2)
                    seg = SegmentCreate(
                        sequence_no=sequence_no,
                        text=text,
                        language=analysis.primary_language,
                        start_sec=float(data.get("start_sec", max(0.0, elapsed - 1.5))),
                        end_sec=float(data.get("end_sec", elapsed)),
                        confidence=confidence,
                        is_final=True,
                    )
                    segments.append(seg)

                await websocket.send_json({
                    "type": "segment",
                    "sequence_no": sequence_no,
                    "text": text,
                    "language": analysis.primary_language,
                    "detected_languages": analysis.detected_languages,
                    "confidence": confidence,
                    "is_final": is_final,
                    "engine": engine_name,
                })
                continue

            if msg_type == "stop":
                enqueue_pcm_buffer(min_bytes=3200)
                await chunk_queue.join()
                should_save = bool(data.get("save", True))
                final_title = str(data.get("title") or session_title).strip() or "Live Multilingual Session"
                full_text = str(data.get("full_text") or "").strip()
                if not full_text:
                    full_text = " ".join(seg.text for seg in segments).strip()

                saved_record = None
                if should_save and full_text:
                    duration = round(max(0.0, time.monotonic() - started_at), 2)
                    avg_conf = (
                        round(sum(s.confidence for s in segments) / len(segments), 3)
                        if segments
                        else 0.92
                    )
                    created = repo.create(
                        TranscriptionCreate(
                            title=final_title,
                            raw_text=full_text,
                            engine=engine_name,
                            duration_seconds=duration,
                            confidence=avg_conf,
                            tags=tags,
                            segments=segments,
                        )
                    )
                    saved_record = created.model_dump()

                await websocket.send_json({
                    "type": "stopped",
                    "saved": saved_record is not None,
                    "transcription": saved_record,
                })
                continue

            await websocket.send_json({"type": "error", "message": f"Unknown message type: {msg_type}"})

    except WebSocketDisconnect:
        pass
    finally:
        await chunk_queue.put(None)
        await worker_task
