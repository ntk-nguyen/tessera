"""FastAPI app: serves the dashboard + scan/setup/universe endpoints."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from tessera import __version__
from tessera.api.routes.scan import router as scan_router
from tessera.api.routes.universe import router as universe_router
from tessera.config import PROJECT_ROOT

app = FastAPI(title="Tessera", version=__version__)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(scan_router, prefix="/api")
app.include_router(universe_router, prefix="/api")


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "version": __version__, "today": date.today().isoformat()}


# Serve frontend
FRONTEND_DIR = PROJECT_ROOT / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/")
    def root() -> FileResponse:
        index = FRONTEND_DIR / "index.html"
        if not index.exists():
            raise HTTPException(404, "index.html missing")
        return FileResponse(str(index))
