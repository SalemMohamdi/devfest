"""FastAPI entry point.  Run from the repo root:  uvicorn backend.app.main:app --reload --port 8000
Swagger (live API contract): http://localhost:8000/docs
"""
from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.app.config import ROOT, settings
from backend.app import models  # noqa: F401  (registers every table on Base)
from backend.app.db import Base, engine
from backend.app.routers import admin, alerts, assistant, audit, auth, deviations, events, forecasts, history, meta, model
from backend.app.timeutil import to_iso

app = FastAPI(
    title="Transaction Forecast API",
    description="DevFest Algiers 2026 — SATIM challenge. Synthetic data only. Forecasts are estimates, not certainties.",
    version="0.1.0",
)

# Creates only the tables that don't exist yet (e.g. forecast_explanations, added in BE-11) so an
# existing app.db keeps working without a reseed. It never changes or empties an existing table.
Base.metadata.create_all(engine)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

api = APIRouter(prefix="/api")


@api.get("/health", tags=["meta"])
def health() -> dict:
    """Is the API up, which demo clock and model it uses, and can it reach the database."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:  # noqa: BLE001
        db_ok = False
    return {
        "status": "ok",
        "as_of": to_iso(settings.as_of),
        "forecast_model": settings.forecast_model,
        "database": "ok" if db_ok else "unreachable",
        "demo_mode": settings.demo_mode,
    }


api.include_router(auth.router)
api.include_router(meta.router)
api.include_router(history.router)
api.include_router(forecasts.router)
api.include_router(events.router)
api.include_router(alerts.router)
api.include_router(deviations.router)
api.include_router(admin.router)
api.include_router(audit.router)
api.include_router(model.router)
api.include_router(assistant.router)

app.include_router(api)


class WebApp(StaticFiles):
    """The built React app. Its pages (/calendar, /alerts...) only exist in the browser, so reloading one must
    return index.html. A missing API route or a missing file (with an extension) stays a real 404."""

    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            url = scope["path"]
            if exc.status_code == 404 and not url.startswith("/api") and not Path(url).suffix:
                return await super().get_response("index.html", scope)
            raise


# Docker: serve the built React app from the same server (after `npm run build`).
_dist = ROOT / "frontend" / "dist"
if Path(_dist).is_dir():
    app.mount("/", WebApp(directory=_dist, html=True), name="frontend")
