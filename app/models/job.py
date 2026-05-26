"""Job persistence models.

JobRecord is the on-disk representation of a completed pipeline run.
It is stored in SQLite and returned by GET /v1/jobs/{job_id}.
"""

from __future__ import annotations

from pydantic import BaseModel


class JobRecord(BaseModel):
    """One row in the jobs table."""

    job_id: str
    status: str
    infographic_type: str | None = None
    render_path: str | None = None
    output_path: str | None = None
    quality_score: float | None = None
    quality_passed: bool | None = None
    quality_flag: bool = False
    # Full InfographicSpec serialised as JSON string — re-parse when needed.
    spec_json: str | None = None
    # Draft review state for multi-step full mode jobs.
    teacher_payload_json: str | None = None
    content_plan_json: str | None = None
    current_stage: str | None = None
    stage_message: str | None = None
    section_versions_json: str | None = None
    feedback_events_json: str | None = None
    created_at: str  # ISO-8601 UTC timestamp

    @classmethod
    def from_row(cls, row: dict) -> "JobRecord":
        """Build a JobRecord from a sqlite3.Row dict."""
        return cls(
            job_id=row["job_id"],
            status=row["status"],
            infographic_type=row.get("infographic_type"),
            render_path=row.get("render_path"),
            output_path=row.get("output_path"),
            quality_score=row.get("quality_score"),
            quality_passed=(
                bool(row["quality_passed"])
                if row.get("quality_passed") is not None
                else None
            ),
            quality_flag=bool(row.get("quality_flag", 0)),
            spec_json=row.get("spec_json"),
            teacher_payload_json=row.get("teacher_payload_json"),
            content_plan_json=row.get("content_plan_json"),
            current_stage=row.get("current_stage"),
            stage_message=row.get("stage_message"),
            section_versions_json=row.get("section_versions_json"),
            feedback_events_json=row.get("feedback_events_json"),
            created_at=row["created_at"],
        )


class HealthResponse(BaseModel):
    """Response shape for GET /health."""

    status: str = "ok"
    version: str
    llm_provider: str
    llm_configured: bool
