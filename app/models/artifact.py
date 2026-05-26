"""Shared artifact models used across different artifact types."""

from enum import StrEnum


class JobStatus(StrEnum):
    # Fixed lifecycle states for artifact jobs.
    PENDING = "pending"
    PLANNING = "planning"
    GENERATING = "generating"
    REVIEWING = "reviewing"
    COMPLETED = "completed"
    FAILED = "failed"


class JobStage(StrEnum):
    # More detailed UI-facing stage inside a job status.
    PLANNING = "planning"
    CONTENT_REVIEW = "content_review"
    FORMAT_SELECTION = "format_selection"
    RENDERING = "rendering"
    QUALITY = "quality"
    READY = "ready"
    FAILED = "failed"
