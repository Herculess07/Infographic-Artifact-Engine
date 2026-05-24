"""SQLite-backed job store.

Persists every pipeline run so jobs survive server restarts.
Uses Python's built-in sqlite3 — no external dependencies.
Thread-safe: each thread gets its own connection via threading.local().

DB location: data/jobs.db (inside repo root, gitignored).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from app.core.logger import log
from app.models.job import JobRecord

if TYPE_CHECKING:
    from app.models.infographic import CreateInfographicResponse

# ── DB path ────────────────────────────────────────────────────────────────
_DB_PATH = Path("data/jobs.db")

# ── Schema ─────────────────────────────────────────────────────────────────
_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id           TEXT PRIMARY KEY,
    status           TEXT NOT NULL,
    infographic_type TEXT,
    render_path      TEXT,
    output_path      TEXT,
    quality_score    REAL,
    quality_passed   INTEGER,
    quality_flag     INTEGER NOT NULL DEFAULT 0,
    spec_json        TEXT,
    created_at       TEXT NOT NULL
);
"""


class JobStore:
    """Thread-safe SQLite job store with a simple key-value-ish interface."""

    def __init__(self, db_path: Path = _DB_PATH) -> None:
        self._db_path = db_path
        self._local = threading.local()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        # Init schema on the calling thread's connection
        self._init_schema()
        log.info("[job_store] Initialised at %s", db_path)

    # ── Public API ──────────────────────────────────────────────────────────

    def save(self, record: JobRecord) -> None:
        """Insert or replace a job record."""
        conn = self._conn()
        conn.execute(
            """
            INSERT OR REPLACE INTO jobs
              (job_id, status, infographic_type, render_path, output_path,
               quality_score, quality_passed, quality_flag, spec_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.job_id,
                record.status,
                record.infographic_type,
                record.render_path,
                record.output_path,
                record.quality_score,
                int(record.quality_passed) if record.quality_passed is not None else None,
                int(record.quality_flag),
                record.spec_json,
                record.created_at,
            ),
        )
        conn.commit()
        log.info("[job_store] Saved job %s  status=%s", record.job_id, record.status)

    def get(self, job_id: str) -> JobRecord | None:
        """Return the JobRecord for *job_id*, or None if not found."""
        row = self._conn().execute(
            "SELECT * FROM jobs WHERE job_id = ?", (job_id,)
        ).fetchone()
        return JobRecord.from_row(dict(row)) if row else None

    def list_recent(self, limit: int = 20) -> list[JobRecord]:
        """Return the most recent *limit* jobs, newest first."""
        rows = self._conn().execute(
            "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [JobRecord.from_row(dict(r)) for r in rows]

    # ── Convenience factory ─────────────────────────────────────────────────

    @staticmethod
    def record_from_response(response: "CreateInfographicResponse") -> JobRecord:
        """Build a JobRecord from a completed pipeline response."""
        return JobRecord(
            job_id=response.job_id,
            status=response.status.value,
            infographic_type=response.spec.infographic_type.value,
            render_path=response.spec.render_path.value,
            output_path=response.output_path,
            quality_score=response.quality.score if response.quality else None,
            quality_passed=response.quality.passed if response.quality else None,
            quality_flag=response.quality_flag,
            spec_json=response.spec.model_dump_json(),
            created_at=datetime.now(timezone.utc).isoformat(),
        )

    # ── Internal ────────────────────────────────────────────────────────────

    def _conn(self) -> sqlite3.Connection:
        """Return the thread-local SQLite connection, creating it if needed."""
        if not getattr(self._local, "conn", None):
            conn = sqlite3.connect(str(self._db_path))
            conn.row_factory = sqlite3.Row
            self._local.conn = conn
            self._init_schema()
        return self._local.conn

    def _init_schema(self) -> None:
        conn = self._conn() if hasattr(self._local, "conn") and self._local.conn else \
               sqlite3.connect(str(self._db_path))
        conn.row_factory = sqlite3.Row
        self._local.conn = conn
        conn.execute(_CREATE_TABLE)
        conn.commit()


# ── Singleton ───────────────────────────────────────────────────────────────
_store: JobStore | None = None


def get_job_store() -> JobStore:
    """Return the process-wide JobStore singleton (lazily initialised)."""
    global _store
    if _store is None:
        _store = JobStore()
    return _store
