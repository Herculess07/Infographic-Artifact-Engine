"""FastAPI application entry point.

Env loading order (first file found wins):
  .env.local  → developer local overrides (gitignored, has real API keys)
  .env        → shared defaults / example values
"""

from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.infographics import health_router, router as infographic_router
from app.core.logger import setup_logging, log
from app.middleware.request_logger import RequestResponseLogger

# ── 1. Logging setup (must be first so every subsequent import can use log) ──
import logging
setup_logging(logging.DEBUG)

# ── 2. Load env vars (.env.local beats .env) ─────────────────────────────────
_root = Path(__file__).resolve().parent.parent
_loaded = False
for _env_file in [".env.local", ".env"]:
    _env_path = _root / _env_file
    if _env_path.exists():
        load_dotenv(dotenv_path=_env_path, override=True)
        log.info("Loaded env from %s", _env_file)
        _loaded = True
        break

if not _loaded:
    log.warning("No .env or .env.local found — env vars must be set manually.")

# ── 3. App ────────────────────────────────────────────────────────────────────
app = FastAPI(title="CosmicQ Artifact Engine", version="0.1.0")

# Request / response logging middleware
app.add_middleware(RequestResponseLogger)

# CORS — allow ui-studio/index.html (file://) and any localhost port
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(infographic_router)
