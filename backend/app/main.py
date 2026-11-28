from __future__ import annotations
import os
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware

from .api import admin, auth, student, notes, library, quota_requests, ai_admin, flashcards, progress, plan, scene, chats, qa_review
from .core.config import get_settings


def create_app() -> FastAPI:
    docs = os.environ.get("MSP_ENABLE_DOCS") == "1"  # API docs are off unless explicitly enabled
    app = FastAPI(title="med-study-platform", docs_url="/api/docs" if docs else None, openapi_url="/api/openapi.json" if docs else None)
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
                       allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
    app.include_router(auth.router)
    app.include_router(student.router)
    app.include_router(notes.router)
    app.include_router(library.router)
    app.include_router(quota_requests.router)
    app.include_router(ai_admin.router)
    app.include_router(flashcards.router)
    app.include_router(progress.router)
    app.include_router(plan.router)
    app.include_router(scene.router)
    app.include_router(chats.router)
    app.include_router(qa_review.router)
    app.include_router(admin.router)

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True}  # liveness: the process is up

    @app.get("/api/ready")
    def ready() -> dict:
        from sqlalchemy import text
        from .core.db import get_engine
        try:
            with get_engine().connect() as c:
                c.execute(text("select 1"))
                rev = c.execute(text("select version_num from alembic_version")).scalar()
        except Exception:
            raise HTTPException(503, "not_ready")
        return {"ready": True, "schema": rev}

    dist = Path(os.environ.get("MSP_WEB_DIST", Path(__file__).resolve().parents[2] / "web" / "dist" / "web" / "browser"))
    if dist.is_dir():
        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                raise HTTPException(404)
            f = (dist / path).resolve()
            if path and f.is_file() and dist in f.parents:
                return FileResponse(f)
            return FileResponse(dist / "index.html")

    return app


app = create_app()
