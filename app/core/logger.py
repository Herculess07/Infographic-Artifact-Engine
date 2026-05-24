"""Centralized logging configuration and pretty-print helpers.

Usage:
    from app.core.logger import setup_logging, log
    setup_logging()
    log.info("...")
"""

from __future__ import annotations

import json
import logging
import sys
from typing import Any

# ── ANSI colour tokens ─────────────────────────────────────────────────────
R   = "\033[0m"   # reset
B   = "\033[1m"   # bold
DIM = "\033[2m"   # dim
CY  = "\033[36m"  # cyan       – info / api
GR  = "\033[32m"  # green      – success / LLM response
YE  = "\033[33m"  # yellow     – warning
RE  = "\033[31m"  # red        – error
MA  = "\033[35m"  # magenta    – LLM send
BL  = "\033[34m"  # blue       – pipeline stages
WH  = "\033[97m"  # bright white


# ── Module-level logger used everywhere ───────────────────────────────────
log = logging.getLogger("cosmicq")


# ── Formatter ─────────────────────────────────────────────────────────────
class _Fmt(logging.Formatter):
    _MAP = {
        logging.DEBUG:    DIM,
        logging.INFO:     CY,
        logging.WARNING:  YE,
        logging.ERROR:    RE,
        logging.CRITICAL: B + RE,
    }

    def format(self, record: logging.LogRecord) -> str:  # noqa: A003
        col   = self._MAP.get(record.levelno, "")
        level = f"{col}{record.levelname:<8}{R}"
        name  = f"{DIM}{record.name}{R}"
        return f"{level} {name}  {record.getMessage()}"


def setup_logging(level: int = logging.INFO) -> None:
    """Call once at startup. Replaces all handlers on the root logger."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_Fmt())
    root = logging.getLogger()
    root.setLevel(level)
    root.handlers = [handler]
    # Quiet noisy third-party loggers
        # Allow debug for HTTP and Google SDK while keeping others reasonable
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.DEBUG)
    logging.getLogger("google").setLevel(logging.DEBUG)
    logging.getLogger("google.genai").setLevel(logging.DEBUG)
    logging.getLogger("openai").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.DEBUG)


# ── Pretty helpers ─────────────────────────────────────────────────────────
def pjson(data: Any, indent: int = 2) -> str:
    """Return indented JSON string, safe for arbitrary objects."""
    try:
        return json.dumps(data, indent=indent, ensure_ascii=False, default=str)
    except Exception:
        return str(data)


def div(label: str = "", width: int = 68, col: str = DIM) -> str:
    """A horizontal divider with optional centred label."""
    if not label:
        return f"{col}{'─' * width}{R}"
    pad = width - len(label) - 2
    left = pad // 2
    right = pad - left
    return f"{col}{'─' * left} {B}{label}{R}{col} {'─' * right}{R}"


def indent(text: str, spaces: int = 4) -> str:
    prefix = " " * spaces
    return "\n".join(prefix + line for line in text.splitlines())
