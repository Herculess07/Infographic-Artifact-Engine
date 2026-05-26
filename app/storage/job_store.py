"""SQLite-backed job store.

Persists every pipeline run so jobs survive server restarts.
Uses Python's built-in sqlite3 — no external dependencies.
Thread-safe: each thread gets its own connection via threading.local().

DB location: data/jobs.db (inside repo root, gitignored).
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from typing import TYPE_CHECKING

from app.core.logger import log
from app.models.artifact import JobStage, JobStatus
from app.models.job import JobRecord

if TYPE_CHECKING:
    from app.models.infographic import CreateInfographicResponse, FeedbackEvent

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
    teacher_payload_json TEXT,
    content_plan_json TEXT,
    current_stage TEXT,
    stage_message TEXT,
    section_versions_json TEXT,
    feedback_events_json TEXT,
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
               quality_score, quality_passed, quality_flag, spec_json,
               teacher_payload_json, content_plan_json, current_stage,
               stage_message, section_versions_json, feedback_events_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                record.teacher_payload_json,
                record.content_plan_json,
                record.current_stage,
                record.stage_message,
                record.section_versions_json,
                record.feedback_events_json,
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

    def update_stage(
        self,
        job_id: str,
        stage: JobStage,
        message: str,
        *,
        status: JobStatus | None = None,
    ) -> JobRecord | None:
        """Update a job's progress stage and return the updated record."""
        record = self.get(job_id)
        if record is None:
            return None
        updated = record.model_copy(
            update={
                "status": status.value if status else record.status,
                "current_stage": stage.value,
                "stage_message": message,
            },
        )
        self.save(updated)
        return updated

    def append_feedback_event(
        self,
        job_id: str,
        event: "FeedbackEvent",
    ) -> JobRecord | None:
        """Append one feedback/analytics event to a job row."""
        record = self.get(job_id)
        if record is None:
            return None
        events = self.feedback_events_from_record(record)
        events.append(event.model_dump(mode="json"))
        updated = record.model_copy(
            update={"feedback_events_json": _json_dumps(events)},
        )
        self.save(updated)
        return updated

    @staticmethod
    def feedback_events_from_record(record: JobRecord) -> list[dict[str, Any]]:
        """Return feedback events from a job record as plain dictionaries."""
        return _json_loads_list(record.feedback_events_json)

    # ── Convenience factory ─────────────────────────────────────────────────

    @staticmethod
    def record_from_response(response: "CreateInfographicResponse") -> JobRecord:
        """Build a JobRecord from a completed pipeline response."""
        spec = response.spec
        content_plan = response.content_plan or (spec.content_plan if spec else None)
        current_stage, stage_message = _stage_for_response(response)
        return JobRecord(
            job_id=response.job_id,
            status=response.status.value,
            infographic_type=spec.infographic_type.value if spec else None,
            render_path=spec.render_path.value if spec else None,
            output_path=response.output_path,
            quality_score=response.quality.score if response.quality else None,
            quality_passed=response.quality.passed if response.quality else None,
            quality_flag=response.quality_flag,
            spec_json=spec.model_dump_json() if spec else None,
            teacher_payload_json=(
                response.teacher_payload.model_dump_json()
                if response.teacher_payload
                else None
            ),
            content_plan_json=content_plan.model_dump_json() if content_plan else None,
            current_stage=current_stage.value,
            stage_message=stage_message,
            section_versions_json=None,
            feedback_events_json=None,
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
        conn = (
            self._conn()
            if hasattr(self._local, "conn") and self._local.conn
            else sqlite3.connect(str(self._db_path))
        )
        conn.row_factory = sqlite3.Row
        self._local.conn = conn
        conn.execute(_CREATE_TABLE)
        self._ensure_column(conn, "teacher_payload_json", "TEXT")
        self._ensure_column(conn, "content_plan_json", "TEXT")
        self._ensure_column(conn, "current_stage", "TEXT")
        self._ensure_column(conn, "stage_message", "TEXT")
        self._ensure_column(conn, "section_versions_json", "TEXT")
        self._ensure_column(conn, "feedback_events_json", "TEXT")
        conn.commit()

    @staticmethod
    def _ensure_column(conn: sqlite3.Connection, name: str, definition: str) -> None:
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(jobs)").fetchall()
        }
        if name not in columns:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {name} {definition}")


def _stage_for_response(
    response: "CreateInfographicResponse",
) -> tuple[JobStage, str]:
    if response.status == JobStatus.FAILED:
        return JobStage.FAILED, "Generation failed."
    if response.status == JobStatus.COMPLETED:
        return JobStage.READY, "Artifact is ready."
    if response.spec and response.spec.visual_format_selection:
        return JobStage.FORMAT_SELECTION, "Choose visual format."
    return JobStage.CONTENT_REVIEW, "Review content plan."


def _json_loads_list(value: str | None) -> list[dict[str, Any]]:
    if not value:
        return []
    try:
        import json

        parsed = json.loads(value)
    except Exception:
        return []
    return parsed if isinstance(parsed, list) else []


def _json_dumps(value: object) -> str:
    import json

    return json.dumps(value, ensure_ascii=True)


# ── Singleton ───────────────────────────────────────────────────────────────
_store: JobStore | None = None


def get_job_store() -> JobStore:
    """Return the process-wide JobStore singleton (lazily initialised)."""
    global _store
    if _store is None:
        _store = JobStore()
    return _store
