"""API endpoints for infographic creation and job management."""

from __future__ import annotations

import os

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse

from app.core.infographic_pipeline import create_infographic
from app.core.logger import log
from app.models.infographic import (
    CreateInfographicRequest,
    CreateInfographicResponse,
    SectionPatchRequest,
    SectionPatchResponse,
)
from app.models.job import HealthResponse, JobRecord
from app.storage.job_store import get_job_store
from app.subagents.infographics.section_patcher import list_section_ids, patch_section_text

router = APIRouter(prefix="/v1", tags=["infographics"])
health_router = APIRouter(tags=["health"])


# ── Preview (serve generated HTML over HTTP) ───────────────────────────────

@router.get(
    "/infographics/{job_id}/preview",
    response_class=HTMLResponse,
    summary="Serve the generated infographic HTML over HTTP",
)
def preview_infographic(job_id: str) -> HTMLResponse:
    """Fetches stored HTML file and returns it directly — enables iframe preview."""
    record = get_job_store().get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    if not record.output_path:
        raise HTTPException(status_code=400, detail=f"Job '{job_id}' has no rendered output.")
    html_path = Path(record.output_path)
    if not html_path.exists():
        raise HTTPException(status_code=404, detail=f"Output file for job '{job_id}' not found on disk.")
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


# ── Health ─────────────────────────────────────────────────────────────────

@health_router.get("/health", response_model=HealthResponse, summary="Server health check")
def health() -> HealthResponse:
    """Returns server status and LLM provider configuration."""
    provider = os.getenv("LLM_PROVIDER", "not_set")
    key_set = bool(
        os.getenv("OPENAI_API_KEY")
        or os.getenv("GEMINI_API_KEY")
        or os.getenv("ANTHROPIC_API_KEY")
        or os.getenv("LLM_API_KEY")
    )
    return HealthResponse(
        status="ok",
        version="0.1.0",
        llm_provider=provider,
        llm_configured=key_set,
    )


# ── Infographic creation ────────────────────────────────────────────────────

@router.post(
    "/infographics",
    response_model=CreateInfographicResponse,
    summary="Generate a new infographic",
)
def create_infographic_endpoint(request: CreateInfographicRequest) -> CreateInfographicResponse:
    return create_infographic(request)


# ── Job lookup ─────────────────────────────────────────────────────────────

@router.get(
    "/jobs/{job_id}",
    response_model=JobRecord,
    summary="Get a past job by ID",
)
def get_job(job_id: str) -> JobRecord:
    record = get_job_store().get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return record


@router.get(
    "/jobs",
    response_model=list[JobRecord],
    summary="List recent jobs (newest first)",
)
def list_jobs(limit: int = 20) -> list[JobRecord]:
    if limit < 1 or limit > 100:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 100.")
    return get_job_store().list_recent(limit)


@router.patch(
    "/infographics/{job_id}/sections/{section_id}",
    response_model=SectionPatchResponse,
    summary="Update the text of one section without re-rendering the full infographic",
)
def patch_section(
    job_id: str,
    section_id: str,
    request: SectionPatchRequest,
) -> SectionPatchResponse:
    store = get_job_store()
    record = store.get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    if not record.output_path:
        raise HTTPException(status_code=400, detail=f"Job '{job_id}' has no rendered output to patch.")

    html_path = Path(record.output_path)
    if not html_path.exists():
        raise HTTPException(status_code=404, detail=f"Output file for job '{job_id}' not found on disk.")

    current_html = html_path.read_text(encoding="utf-8")

    patched_html, found = patch_section_text(current_html, section_id, request.new_content)
    if not found:
        available = list_section_ids(current_html)
        raise HTTPException(
            status_code=404,
            detail={
                "message": f"Section '{section_id}' not found in job '{job_id}'.",
                "available_sections": available,
            },
        )

    html_path.write_text(patched_html, encoding="utf-8")
    log.info("[patch] job=%s  section=%s  patched OK", job_id, section_id)

    return SectionPatchResponse(
        job_id=job_id,
        section_id=section_id,
        updated=True,
        output_path=record.output_path,
        available_sections=list_section_ids(patched_html),
    )
