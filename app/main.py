from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as api_router
from app.api.ws import ws_router
from app.config import Settings, get_settings
from app.db.database import DatabaseManager
from app.db.repository import TranscriptionRepository
from app.services.stt_engine import STTEngineManager
from app.services.tts_engine import TTSEngine


STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    settings = custom_settings or get_settings()

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        app_instance.state.db.init_schema()
        yield

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Real-time Multilingual (Hindi + English) Speech-to-Text service with relational DB CRUD dashboard.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    db = DatabaseManager(settings.database_url)
    db.init_schema()

    app.state.settings = settings
    app.state.db = db
    app.state.repo = TranscriptionRepository(db)
    app.state.stt_manager = STTEngineManager(settings)
    app.state.tts_engine = TTSEngine()

    app.include_router(api_router)
    app.include_router(ws_router)

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def serve_frontend() -> FileResponse:
        return FileResponse(str(STATIC_DIR / "index.html"))

    return app


app = create_app()

