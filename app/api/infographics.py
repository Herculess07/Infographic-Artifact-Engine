"""API endpoints for infographic creation and job management."""

from __future__ import annotations

import json
import os

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse

from app.core.infographic_pipeline import (
    create_infographic,
    prepare_visual_format_review,
    render_selected_visual_format,
)
from app.core.logger import log
from app.models.artifact import JobStage, JobStatus
from app.models.infographic import (
    ContentPlan,
    ContentPlanReviewResponse,
    ContentPlanSectionReviewRequest,
    CreateInfographicRequest,
    CreateInfographicResponse,
    FeedbackEvent,
    InfographicSpec,
    JobProgressResponse,
    SectionPatchRequest,
    SectionPatchResponse,
    SectionRegenerateRequest,
    SectionRegenerateResponse,
    SectionVersion,
    SectionVersionHistory,
    TeacherPayload,
    VisualFormatReviewResponse,
    VisualFormatSelectionRequest,
)
from app.models.job import HealthResponse, JobRecord
from app.storage.job_store import get_job_store
from app.subagents.infographics.content_reviewer import apply_content_review_action
from app.subagents.infographics.html_safety import (
    HTMLSafetyError,
    PREVIEW_SECURITY_HEADERS,
    validate_generated_html,
)
from app.subagents.infographics.section_regenerator import (
    extract_section_block,
    regenerate_section_text,
)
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
    html = html_path.read_text(encoding="utf-8")
    try:
        html = validate_generated_html(
            html,
            allow_chart_scripts=record.render_path == "chart_path",
        )
    except HTMLSafetyError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Generated preview failed safety checks: {exc}",
        ) from exc

    return HTMLResponse(content=html, headers=PREVIEW_SECURITY_HEADERS)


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


# ── Full-mode content plan review ──────────────────────────────────────────

@router.get(
    "/infographics/{job_id}/content-plan",
    response_model=ContentPlanReviewResponse,
    summary="Get the draft content plan for a full-mode job",
)
def get_content_plan(job_id: str) -> ContentPlanReviewResponse:
    store = get_job_store()
    record = store.get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")

    content_plan = _content_plan_from_record(record)
    return ContentPlanReviewResponse(
        job_id=job_id,
        status=_status_from_record(record),
        content_plan=content_plan,
    )


@router.patch(
    "/infographics/{job_id}/content-plan/sections/{section_id}",
    response_model=ContentPlanReviewResponse,
    summary="Apply a teacher review action to one draft content section",
)
def review_content_plan_section(
    job_id: str,
    section_id: str,
    request: ContentPlanSectionReviewRequest,
) -> ContentPlanReviewResponse:
    store = get_job_store()
    record = store.get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")

    content_plan = _content_plan_from_record(record)
    teacher_payload = _teacher_payload_from_record(record)
    try:
        updated_plan = apply_content_review_action(
            content_plan=content_plan,
            section_id=section_id,
            request=request,
            teacher_payload=teacher_payload,
        )
    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail=f"Section '{section_id}' not found in job '{job_id}'.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    updated_record = _save_content_plan(record, updated_plan)
    _append_feedback_event(
        job_id,
        "content_section_reviewed",
        {
            "section_id": section_id,
            "action": request.action.value,
            "approved": updated_plan.approved,
        },
    )
    return ContentPlanReviewResponse(
        job_id=job_id,
        status=_status_from_record(updated_record),
        content_plan=updated_plan,
    )


@router.post(
    "/infographics/{job_id}/content-plan/approve",
    response_model=ContentPlanReviewResponse,
    summary="Approve the draft content plan for the next pipeline step",
)
def approve_content_plan(job_id: str) -> ContentPlanReviewResponse:
    store = get_job_store()
    record = store.get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")

    content_plan = _content_plan_from_record(record)
    if not content_plan.sections:
        raise HTTPException(status_code=400, detail="Content plan has no sections to approve.")

    updated_plan = content_plan.model_copy(
        update={
            "approved": True,
            "sections": [
                section.model_copy(update={"approved": True})
                for section in content_plan.sections
            ],
        },
    )
    updated_record = _save_content_plan(record, updated_plan)
    _append_feedback_event(
        job_id,
        "content_plan_approved",
        {"sections": len(updated_plan.sections)},
    )
    return ContentPlanReviewResponse(
        job_id=job_id,
        status=_status_from_record(updated_record),
        content_plan=updated_plan,
    )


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
    "/jobs/{job_id}/progress",
    response_model=JobProgressResponse,
    summary="Get current backend progress for a job",
)
def get_job_progress(job_id: str) -> JobProgressResponse:
    record = get_job_store().get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return _progress_from_record(record)


@router.get(
    "/jobs",
    response_model=list[JobRecord],
    summary="List recent jobs (newest first)",
)
def list_jobs(limit: int = 20) -> list[JobRecord]:
    if limit < 1 or limit > 100:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 100.")
    return get_job_store().list_recent(limit)


def _content_plan_from_record(record: JobRecord) -> ContentPlan:
    if record.content_plan_json:
        return ContentPlan.model_validate_json(record.content_plan_json)

    if record.spec_json:
        spec = InfographicSpec.model_validate_json(record.spec_json)
        if spec.content_plan is not None:
            return spec.content_plan

    raise HTTPException(
        status_code=400,
        detail=f"Job '{record.job_id}' has no draft content plan.",
    )


def _teacher_payload_from_record(record: JobRecord) -> TeacherPayload | None:
    if not record.teacher_payload_json:
        return None
    return TeacherPayload.model_validate_json(record.teacher_payload_json)


def _save_content_plan(record: JobRecord, content_plan: ContentPlan) -> JobRecord:
    updated_record = record.model_copy(
        update={
            "status": JobStatus.REVIEWING.value,
            "content_plan_json": content_plan.model_dump_json(),
            "spec_json": None,
            "current_stage": JobStage.CONTENT_REVIEW.value,
            "stage_message": (
                "Content approved. Choose visual format."
                if content_plan.approved
                else "Review content plan."
            ),
        },
    )
    get_job_store().save(updated_record)
    return updated_record


# ── Full-mode visual format selection ──────────────────────────────────────

@router.get(
    "/infographics/{job_id}/visual-formats",
    response_model=VisualFormatReviewResponse,
    summary="Get visual format options after content approval",
)
def get_visual_formats(job_id: str) -> VisualFormatReviewResponse:
    store = get_job_store()
    record = store.get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")

    content_plan = _content_plan_from_record(record)
    if not content_plan.approved:
        raise HTTPException(status_code=400, detail="Approve the content plan before choosing a visual format.")

    spec = _spec_from_record(record)
    if spec is None or spec.visual_format_selection is None:
        teacher_payload = _required_teacher_payload_from_record(record)
        try:
            response = prepare_visual_format_review(
                job_id=job_id,
                teacher_payload=teacher_payload,
                content_plan=content_plan,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if response.spec is None or response.spec.visual_format_selection is None:
            raise HTTPException(status_code=500, detail="Visual format options were not generated.")
        spec = response.spec

    return _visual_format_review_response(
        job_id=job_id,
        content_plan=content_plan,
        spec=spec,
        status=JobStatus.REVIEWING,
    )


@router.post(
    "/infographics/{job_id}/visual-formats/select",
    response_model=CreateInfographicResponse,
    summary="Select a visual format and render the infographic",
)
def select_visual_format(
    job_id: str,
    request: VisualFormatSelectionRequest,
) -> CreateInfographicResponse:
    store = get_job_store()
    record = store.get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")

    content_plan = _content_plan_from_record(record)
    teacher_payload = _required_teacher_payload_from_record(record)
    spec = _spec_from_record(record)
    if spec is None or spec.visual_format_selection is None:
        try:
            response = prepare_visual_format_review(
                job_id=job_id,
                teacher_payload=teacher_payload,
                content_plan=content_plan,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        spec = response.spec

    if spec is None:
        raise HTTPException(status_code=500, detail="Visual format options were not generated.")

    try:
        rendered = render_selected_visual_format(
            job_id=job_id,
            teacher_payload=teacher_payload,
            content_plan=content_plan,
            spec=spec,
            selected_option_id=request.selected_option_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    selected = rendered.spec.visual_format if rendered.spec else None
    _append_feedback_event(
        job_id,
        "visual_format_selected",
        {
            "selected_option_id": selected.option_id if selected else request.selected_option_id,
            "infographic_type": selected.infographic_type.value if selected else None,
            "render_path": selected.render_path.value if selected else None,
        },
    )
    _append_feedback_event(
        job_id,
        "quality_outcome",
        {
            "score": rendered.quality.score if rendered.quality else None,
            "passed": rendered.quality.passed if rendered.quality else None,
            "quality_flag": rendered.quality_flag,
        },
    )
    return rendered


def _status_from_record(record: JobRecord) -> JobStatus:
    try:
        return JobStatus(record.status)
    except ValueError:
        return JobStatus.REVIEWING


def _spec_from_record(record: JobRecord) -> InfographicSpec | None:
    if not record.spec_json:
        return None
    return InfographicSpec.model_validate_json(record.spec_json)


def _required_teacher_payload_from_record(record: JobRecord) -> TeacherPayload:
    teacher_payload = _teacher_payload_from_record(record)
    if teacher_payload is None:
        raise HTTPException(
            status_code=400,
            detail=f"Job '{record.job_id}' has no teacher payload.",
        )
    return teacher_payload


def _visual_format_review_response(
    *,
    job_id: str,
    content_plan: ContentPlan,
    spec: InfographicSpec,
    status: JobStatus,
) -> VisualFormatReviewResponse:
    if spec.visual_format_selection is None:
        raise HTTPException(status_code=500, detail="Visual format options were not generated.")
    return VisualFormatReviewResponse(
        job_id=job_id,
        status=status,
        content_plan=content_plan,
        spec=spec,
        visual_format_selection=spec.visual_format_selection,
    )


def _append_feedback_event(job_id: str, event_type: str, payload: dict) -> None:
    get_job_store().append_feedback_event(
        job_id,
        FeedbackEvent(event_type=event_type, payload=payload),
    )


def _feedback_events_from_record(record: JobRecord) -> list[FeedbackEvent]:
    events = []
    for item in get_job_store().feedback_events_from_record(record):
        try:
            events.append(FeedbackEvent.model_validate(item))
        except Exception:
            continue
    return events


def _progress_from_record(record: JobRecord) -> JobProgressResponse:
    status = _status_from_record(record)
    stage = _stage_from_record(record)
    return JobProgressResponse(
        job_id=record.job_id,
        status=status,
        current_stage=stage,
        stage_message=record.stage_message or _stage_message(stage),
        progress=_progress_value(stage),
        output_path=record.output_path,
        quality_flag=record.quality_flag,
        feedback_events=_feedback_events_from_record(record),
    )


def _stage_from_record(record: JobRecord) -> JobStage:
    if record.current_stage:
        try:
            return JobStage(record.current_stage)
        except ValueError:
            pass
    status = _status_from_record(record)
    if status == JobStatus.COMPLETED:
        return JobStage.READY
    if status == JobStatus.FAILED:
        return JobStage.FAILED
    if record.spec_json:
        return JobStage.FORMAT_SELECTION
    return JobStage.CONTENT_REVIEW


def _stage_message(stage: JobStage) -> str:
    return {
        JobStage.PLANNING: "Planning content.",
        JobStage.CONTENT_REVIEW: "Review content plan.",
        JobStage.FORMAT_SELECTION: "Choose visual format.",
        JobStage.RENDERING: "Rendering infographic.",
        JobStage.QUALITY: "Checking quality.",
        JobStage.READY: "Artifact is ready.",
        JobStage.FAILED: "Generation failed.",
    }[stage]


def _progress_value(stage: JobStage) -> int:
    return {
        JobStage.PLANNING: 10,
        JobStage.CONTENT_REVIEW: 35,
        JobStage.FORMAT_SELECTION: 55,
        JobStage.RENDERING: 75,
        JobStage.QUALITY: 90,
        JobStage.READY: 100,
        JobStage.FAILED: 100,
    }[stage]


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
    _save_section_version(
        record,
        SectionVersion(
            version_id=_next_section_version_id(record, section_id),
            section_id=section_id,
            text=request.new_content,
            source="manual_patch",
        ),
    )
    _append_feedback_event(
        job_id,
        "section_patched",
        {"section_id": section_id, "source": "manual_patch"},
    )
    log.info("[patch] job=%s  section=%s  patched OK", job_id, section_id)

    return SectionPatchResponse(
        job_id=job_id,
        section_id=section_id,
        updated=True,
        output_path=record.output_path,
        available_sections=list_section_ids(patched_html),
    )


@router.post(
    "/infographics/{job_id}/sections/{section_id}/regenerate",
    response_model=SectionRegenerateResponse,
    summary="Regenerate one rendered section and store version history",
)
def regenerate_section(
    job_id: str,
    section_id: str,
    request: SectionRegenerateRequest,
) -> SectionRegenerateResponse:
    store = get_job_store()
    record = store.get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    if not record.output_path:
        raise HTTPException(status_code=400, detail=f"Job '{job_id}' has no rendered output to regenerate.")

    html_path = Path(record.output_path)
    if not html_path.exists():
        raise HTTPException(status_code=404, detail=f"Output file for job '{job_id}' not found on disk.")

    current_html = html_path.read_text(encoding="utf-8")
    block = extract_section_block(current_html, section_id)
    if block is None:
        available = list_section_ids(current_html)
        raise HTTPException(
            status_code=404,
            detail={
                "message": f"Section '{section_id}' not found in job '{job_id}'.",
                "available_sections": available,
            },
        )

    regenerated_text = regenerate_section_text(
        spec=_spec_from_record(record),
        section_id=section_id,
        current_html_block=block,
        instruction=request.instruction,
    )
    patched_html, found = patch_section_text(current_html, section_id, regenerated_text)
    if not found:
        raise HTTPException(status_code=404, detail=f"Section '{section_id}' not found in job '{job_id}'.")

    html_path.write_text(patched_html, encoding="utf-8")
    version = SectionVersion(
        version_id=_next_section_version_id(record, section_id),
        section_id=section_id,
        text=regenerated_text,
        source="regeneration",
        instruction=request.instruction,
    )
    history = _save_section_version(record, version)
    _append_feedback_event(
        job_id,
        "section_regenerated",
        {
            "section_id": section_id,
            "version_id": version.version_id,
            "instruction": request.instruction,
        },
    )
    return SectionRegenerateResponse(
        job_id=job_id,
        section_id=section_id,
        output_path=record.output_path,
        regenerated_text=regenerated_text,
        version=version,
        history=history,
        available_sections=list_section_ids(patched_html),
    )


@router.get(
    "/infographics/{job_id}/sections/{section_id}/versions",
    response_model=SectionVersionHistory,
    summary="Get version history for one rendered section",
)
def get_section_versions(job_id: str, section_id: str) -> SectionVersionHistory:
    record = get_job_store().get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return _section_history_from_record(record, section_id)


def _section_histories_from_record(record: JobRecord) -> dict[str, SectionVersionHistory]:
    if not record.section_versions_json:
        return {}
    try:
        raw = json.loads(record.section_versions_json)
    except json.JSONDecodeError:
        return {}
    if not isinstance(raw, list):
        return {}

    histories: dict[str, SectionVersionHistory] = {}
    for item in raw:
        try:
            history = SectionVersionHistory.model_validate(item)
            histories[history.section_id] = history
        except Exception:
            continue
    return histories


def _section_history_from_record(record: JobRecord, section_id: str) -> SectionVersionHistory:
    histories = _section_histories_from_record(record)
    return histories.get(section_id) or SectionVersionHistory(section_id=section_id)


def _next_section_version_id(record: JobRecord, section_id: str) -> str:
    history = _section_history_from_record(record, section_id)
    return f"v{len(history.versions) + 1}"


def _save_section_version(record: JobRecord, version: SectionVersion) -> SectionVersionHistory:
    histories = _section_histories_from_record(record)
    history = histories.get(version.section_id) or SectionVersionHistory(section_id=version.section_id)
    history = history.model_copy(
        update={
            "versions": [*history.versions, version],
            "active_version_id": version.version_id,
        },
    )
    histories[version.section_id] = history
    updated = record.model_copy(
        update={
            "section_versions_json": json.dumps(
                [item.model_dump(mode="json") for item in histories.values()],
                ensure_ascii=True,
            ),
        },
    )
    get_job_store().save(updated)
    return history
