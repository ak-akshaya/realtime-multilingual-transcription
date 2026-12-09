from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator, Iterable
from urllib.parse import urlparse


class DatabaseManager:
    """Portable relational DB manager supporting SQLite, PostgreSQL, and MySQL."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.dialect = self._detect_dialect(database_url)
        self._ensure_sqlite_dir()

    @staticmethod
    def _detect_dialect(database_url: str) -> str:
        lowered = database_url.lower()
        if lowered.startswith("postgresql://") or lowered.startswith("postgres://"):
            return "postgresql"
        if lowered.startswith("mysql"):
            return "mysql"
        if lowered.startswith("sqlite:///"):
            return "sqlite"
        raise ValueError(f"Unsupported DATABASE_URL dialect: {database_url}")

    def _ensure_sqlite_dir(self) -> None:
        if self.dialect != "sqlite":
            return
        db_path = self._sqlite_path()
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    def _sqlite_path(self) -> str:
        raw = self.database_url[len("sqlite:///"):]
        return raw or ":memory:"

    def _connect(self) -> Any:
        if self.dialect == "sqlite":
            conn = sqlite3.connect(self._sqlite_path(), check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            return conn

        if self.dialect == "postgresql":
            try:
                import psycopg  # type: ignore
                from psycopg.rows import dict_row  # type: ignore

                return psycopg.connect(self.database_url, row_factory=dict_row)
            except ImportError:
                import psycopg2  # type: ignore
                from psycopg2.extras import RealDictCursor  # type: ignore

                conn = psycopg2.connect(self.database_url, cursor_factory=RealDictCursor)
                return conn

        if self.dialect == "mysql":
            import pymysql  # type: ignore
            from pymysql.cursors import DictCursor  # type: ignore

            normalized = self.database_url.replace("mysql+pymysql://", "mysql://", 1)
            parsed = urlparse(normalized)
            return pymysql.connect(
                host=parsed.hostname or "localhost",
                port=parsed.port or 3306,
                user=parsed.username or "root",
                password=parsed.password or "",
                database=(parsed.path or "/").lstrip("/"),
                charset="utf8mb4",
                cursorclass=DictCursor,
            )

        raise ValueError(f"Unsupported dialect: {self.dialect}")

    def _adapt_query(self, query: str) -> str:
        if self.dialect == "sqlite":
            return query
        return query.replace("?", "%s")

    @contextmanager
    def connection(self) -> Generator[Any, None, None]:
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def execute(self, query: str, params: Iterable[Any] = ()) -> int:
        sql = self._adapt_query(query)
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(sql, tuple(params))
            return getattr(cur, "rowcount", 0)

    def fetch_one(self, query: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
        sql = self._adapt_query(query)
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(sql, tuple(params))
            row = cur.fetchone()
            return dict(row) if row is not None else None

    def fetch_all(self, query: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        sql = self._adapt_query(query)
        with self.connection() as conn:
            cur = conn.cursor()
            cur.execute(sql, tuple(params))
            rows = cur.fetchall()
            return [dict(r) for r in rows]

    def init_schema(self) -> None:
        """Create relational tables and indexes if they do not exist."""
        if self.dialect == "postgresql":
            segment_pk = "id SERIAL PRIMARY KEY"
            text_type = "TEXT"
        elif self.dialect == "mysql":
            segment_pk = "id INT AUTO_INCREMENT PRIMARY KEY"
            text_type = "LONGTEXT"
        else:
            segment_pk = "id INTEGER PRIMARY KEY AUTOINCREMENT"
            text_type = "TEXT"

        statements = [
            f"""
            CREATE TABLE IF NOT EXISTS transcriptions (
                id VARCHAR(36) PRIMARY KEY,
                title VARCHAR(255) NOT NULL,
                raw_text {text_type} NOT NULL,
                edited_text {text_type},
                primary_language VARCHAR(32) NOT NULL DEFAULT 'hi-en',
                detected_languages VARCHAR(255) NOT NULL DEFAULT '[]',
                engine VARCHAR(64) NOT NULL DEFAULT 'browser-web-speech',
                duration_seconds DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                word_count INTEGER NOT NULL DEFAULT 0,
                confidence DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                status VARCHAR(32) NOT NULL DEFAULT 'completed',
                tags VARCHAR(255) NOT NULL DEFAULT '',
                created_at VARCHAR(40) NOT NULL,
                updated_at VARCHAR(40) NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS transcription_segments (
                {segment_pk},
                transcription_id VARCHAR(36) NOT NULL,
                sequence_no INTEGER NOT NULL DEFAULT 0,
                text {text_type} NOT NULL,
                language VARCHAR(16) NOT NULL DEFAULT 'hi-en',
                start_sec DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                end_sec DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                confidence DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                is_final INTEGER NOT NULL DEFAULT 1,
                CONSTRAINT fk_transcription
                    FOREIGN KEY (transcription_id)
                    REFERENCES transcriptions (id)
                    ON DELETE CASCADE
            )
            """,
        ]

        index_statements = [
            "CREATE INDEX idx_transcriptions_created_at ON transcriptions (created_at)",
            "CREATE INDEX idx_transcriptions_language ON transcriptions (primary_language)",
            "CREATE INDEX idx_transcriptions_status ON transcriptions (status)",
            "CREATE INDEX idx_segments_transcription_id ON transcription_segments (transcription_id)",
        ]

        with self.connection() as conn:
            cur = conn.cursor()
            for stmt in statements:
                cur.execute(stmt)
            for idx in index_statements:
                if self.dialect == "mysql":
                    try:
                        cur.execute(idx)
                    except Exception:
                        # MySQL < 8.0.29 does not support CREATE INDEX IF NOT EXISTS
                        pass
                else:
                    cur.execute(idx.replace("CREATE INDEX ", "CREATE INDEX IF NOT EXISTS "))

