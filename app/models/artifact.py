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
