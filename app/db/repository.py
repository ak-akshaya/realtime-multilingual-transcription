from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.db.database import DatabaseManager
from app.schemas.transcription import (
    DashboardStats,
    SegmentResponse,
    TranscriptionCreate,
    TranscriptionListResponse,
    TranscriptionResponse,
    TranscriptionUpdate,
)
from app.services.language import analyze_multilingual_text


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class TranscriptionRepository:
    """Relational CRUD and analytics repository for transcriptions and segments."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def create(self, payload: TranscriptionCreate) -> TranscriptionResponse:
        record_id = str(uuid.uuid4())
        now = utc_now_iso()
        effective_text = payload.edited_text or payload.raw_text
        analysis = analyze_multilingual_text(effective_text)

        primary_lang = payload.primary_language or analysis.primary_language
        detected_langs = (
            payload.detected_languages
            if payload.detected_languages is not None
            else analysis.detected_languages
        )

        self.db.execute(
            """
            INSERT INTO transcriptions (
                id, title, raw_text, edited_text, primary_language,
                detected_languages, engine, duration_seconds, word_count,
                confidence, status, tags, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                payload.title,
                payload.raw_text,
                payload.edited_text,
                primary_lang,
                json.dumps(detected_langs),
                payload.engine,
                float(payload.duration_seconds),
                analysis.word_count,
                float(payload.confidence),
                payload.status,
                payload.tags.strip(),
                now,
                now,
            ),
        )

        for idx, seg in enumerate(payload.segments):
            seg_lang = seg.language or analyze_multilingual_text(seg.text).primary_language
            self.db.execute(
                """
                INSERT INTO transcription_segments (
                    transcription_id, sequence_no, text, language,
                    start_sec, end_sec, confidence, is_final
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    seg.sequence_no if seg.sequence_no else idx,
                    seg.text,
                    seg_lang,
                    float(seg.start_sec),
                    float(seg.end_sec),
                    float(seg.confidence),
                    1 if seg.is_final else 0,
                ),
            )

        created = self.get_by_id(record_id)
        assert created is not None
        return created

    def get_by_id(self, record_id: str) -> TranscriptionResponse | None:
        row = self.db.fetch_one(
            "SELECT * FROM transcriptions WHERE id = ?",
            (record_id,),
        )
        if row is None:
            return None

        seg_rows = self.db.fetch_all(
            """
            SELECT * FROM transcription_segments
            WHERE transcription_id = ?
            ORDER BY sequence_no ASC, id ASC
            """,
            (record_id,),
        )
        return self._row_to_response(row, seg_rows)

    def list_transcriptions(
        self,
        search: str = "",
        language: str = "",
        status: str = "",
        limit: int = 25,
        offset: int = 0,
    ) -> TranscriptionListResponse:
        clauses: list[str] = []
        params: list[Any] = []

        if search.strip():
            like_term = f"%{search.strip().lower()}%"
            clauses.append(
                "(LOWER(title) LIKE ? OR LOWER(raw_text) LIKE ? "
                "OR LOWER(COALESCE(edited_text, '')) LIKE ? OR LOWER(tags) LIKE ?)"
            )
            params.extend([like_term, like_term, like_term, like_term])

        if language.strip() and language != "all":
            clauses.append("primary_language = ?")
            params.append(language.strip())

        if status.strip() and status != "all":
            clauses.append("status = ?")
            params.append(status.strip())

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        count_row = self.db.fetch_one(
            f"SELECT COUNT(*) AS cnt FROM transcriptions {where_sql}",
            params,
        )
        total = int(count_row["cnt"]) if count_row else 0

        rows = self.db.fetch_all(
            f"""
            SELECT * FROM transcriptions
            {where_sql}
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        )

        items = [self._row_to_response(row, []) for row in rows]
        return TranscriptionListResponse(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
        )

    def update(self, record_id: str, payload: TranscriptionUpdate) -> TranscriptionResponse | None:
        existing = self.get_by_id(record_id)
        if existing is None:
            return None

        updates: dict[str, Any] = {"updated_at": utc_now_iso()}

        if payload.title is not None:
            updates["title"] = payload.title

        if payload.edited_text is not None:
            updates["edited_text"] = payload.edited_text
            analysis = analyze_multilingual_text(payload.edited_text)
            updates["word_count"] = analysis.word_count
            if payload.primary_language is None:
                updates["primary_language"] = analysis.primary_language
            updates["detected_languages"] = json.dumps(analysis.detected_languages)

        if payload.primary_language is not None:
            updates["primary_language"] = payload.primary_language

        if payload.status is not None:
            updates["status"] = payload.status

        if payload.tags is not None:
            updates["tags"] = payload.tags.strip()

        set_clause = ", ".join(f"{col} = ?" for col in updates)
        params = list(updates.values()) + [record_id]

        self.db.execute(
            f"UPDATE transcriptions SET {set_clause} WHERE id = ?",
            params,
        )
        return self.get_by_id(record_id)

    def delete(self, record_id: str) -> bool:
        # Delete child segments explicitly as well in case foreign key cascade is disabled
        self.db.execute(
            "DELETE FROM transcription_segments WHERE transcription_id = ?",
            (record_id,),
        )
        deleted = self.db.execute(
            "DELETE FROM transcriptions WHERE id = ?",
            (record_id,),
        )
        return deleted > 0

    def get_stats(self) -> DashboardStats:
        row = self.db.fetch_one(
            """
            SELECT
                COUNT(*) AS total_transcriptions,
                COALESCE(SUM(word_count), 0) AS total_words,
                SUM(CASE WHEN primary_language = 'hi-en' THEN 1 ELSE 0 END) AS multilingual_count,
                SUM(CASE WHEN primary_language = 'hi' THEN 1 ELSE 0 END) AS hindi_count,
                SUM(CASE WHEN primary_language = 'en' THEN 1 ELSE 0 END) AS english_count,
                COALESCE(AVG(confidence), 0.0) AS avg_confidence,
                COALESCE(SUM(duration_seconds), 0.0) AS total_duration_seconds
            FROM transcriptions
            """
        )
        if row is None:
            return DashboardStats(
                total_transcriptions=0,
                total_words=0,
                multilingual_count=0,
                hindi_count=0,
                english_count=0,
                avg_confidence=0.0,
                total_duration_seconds=0.0,
            )

        return DashboardStats(
            total_transcriptions=int(row["total_transcriptions"] or 0),
            total_words=int(row["total_words"] or 0),
            multilingual_count=int(row["multilingual_count"] or 0),
            hindi_count=int(row["hindi_count"] or 0),
            english_count=int(row["english_count"] or 0),
            avg_confidence=round(float(row["avg_confidence"] or 0.0), 3),
            total_duration_seconds=round(float(row["total_duration_seconds"] or 0.0), 2),
        )

    @staticmethod
    def _row_to_response(
        row: dict[str, Any],
        seg_rows: list[dict[str, Any]],
    ) -> TranscriptionResponse:
        raw_langs = row.get("detected_languages") or "[]"
        try:
            detected_languages = json.loads(raw_langs) if isinstance(raw_langs, str) else list(raw_langs)
        except json.JSONDecodeError:
            detected_languages = []

        segments = [
            SegmentResponse(
                id=int(seg["id"]),
                transcription_id=str(seg["transcription_id"]),
                sequence_no=int(seg["sequence_no"]),
                text=str(seg["text"]),
                language=str(seg["language"]),
                start_sec=float(seg["start_sec"]),
                end_sec=float(seg["end_sec"]),
                confidence=float(seg["confidence"]),
                is_final=bool(seg["is_final"]),
            )
            for seg in seg_rows
        ]

        raw_text = str(row["raw_text"])
        edited_text = str(row["edited_text"]) if row.get("edited_text") is not None else None
        return TranscriptionResponse(
            id=str(row["id"]),
            title=str(row["title"]),
            raw_text=raw_text,
            edited_text=edited_text,
            display_text=edited_text or raw_text,
            primary_language=str(row["primary_language"]),
            detected_languages=detected_languages,
            engine=str(row["engine"]),
            duration_seconds=float(row["duration_seconds"]),
            word_count=int(row["word_count"]),
            confidence=float(row["confidence"]),
            status=str(row["status"]),
            tags=str(row.get("tags") or ""),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            segments=segments,
        )

