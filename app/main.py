"""FastAPI entry point: the JSON API, the LinkedIn login pages, and (when built) the React app."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import analytics, auth, canva_auth, errors, jobs, media_library, posts, published, queue, settings_api, system
from app.config import get_settings
from app.database.session import init_db
from app.utils.logger import setup_logging

setup_logging()
logger = logging.getLogger(__name__)

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
API_PREFIXES = ("api/", "auth/", "docs", "openapi.json", "redoc", "health")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()  # safe on every start: only adds tables and columns that are missing
    yield


app = FastAPI(title="Job LinkedIn Automation", lifespan=lifespan)

# The React dev server (npm run dev) runs on another port. The built app is served from here instead.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
errors.register(app)

app.include_router(system.public)  # login: open to everyone
for router in (
    system.router, jobs.router, posts.router, queue.router, published.router,
    analytics.router, settings_api.router, media_library.router,
):
    app.include_router(router)  # every route here needs the dashboard password, when one is set
app.include_router(auth.router)  # LinkedIn login pages opened in the browser
app.include_router(canva_auth.router)  # Canva login pages opened in the browser


@app.get("/health")
def health() -> dict:
    """Simple check that the app is running. Returns no secrets."""
    settings = get_settings()
    return {
        "status": "ok",
        "env": settings.app_env,
        "timezone": settings.timezone,
        "auto_publish_enabled": settings.auto_publish_enabled,
    }


# ---------- the React app (after: cd frontend && npm run build) ----------

if (FRONTEND_DIST / "index.html").is_file():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        """Any other address belongs to the React app. Files that exist are served as they are."""
        if path.startswith(API_PREFIXES):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (FRONTEND_DIST / path).resolve()
        if path and candidate.is_file() and FRONTEND_DIST.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
