"""Core flow for creating an infographic artifact job.

Flow:
    request → planner (InfographicSpec) → renderer (HTML) → evaluator (QualityResult) → response
"""

from pathlib import Path
from uuid import uuid4

from app.core.logger import B, BL, DIM, GR, R, RE, YE, div, log
from app.models.artifact import JobStage, JobStatus
from app.models.infographic import (
    ContentPlan,
    CreateInfographicRequest,
    CreateInfographicResponse,
    InfographicSpec,
    PipelineMode,
    QualityResult,
    TeacherPayload,
    VisualFormatOption,
    VisualFormatSelection,
)
from app.storage.job_store import get_job_store
from app.subagents.artifacts.agent import create_artifact_spec
from app.subagents.infographics.content_planner import create_content_plan
from app.subagents.infographics.format_recommender import recommend_visual_formats
from app.subagents.infographics.quality.evaluator import PASS_THRESHOLD, evaluate
from app.subagents.infographics.quality.reviser import revise_spec_from_quality
from app.subagents.infographics.renderers.router import RendererNotFound, render_infographic

MAX_RENDER_RETRIES = 1


def create_infographic(request: CreateInfographicRequest) -> CreateInfographicResponse:
    job_id = f"job_{uuid4().hex[:8]}"
    teacher_payload = request.to_teacher_payload()
    planner_prompt = teacher_payload.source_prompt or teacher_payload.topic

    log.info(
        "\n%s\n%s  job_id : %s%s%s\n%s  topic  : %s%.120s%s\n%s  mode   : %s",
        div("Pipeline START", col=BL),
        DIM, BL + B, job_id, R,
        DIM, R, teacher_payload.topic, "…" if len(teacher_payload.topic) > 120 else "",
        DIM, teacher_payload.pipeline_mode,
    )

    # ── Stage 1: Content planning ──────────────────────────────────────────
    content_plan = create_content_plan(teacher_payload)

    if teacher_payload.pipeline_mode == PipelineMode.FULL:
        log.info(
            "\n%s\n%s  sections : %d\n%s  status   : waiting for teacher review",
            div("Content Review", col=YE),
            DIM, len(content_plan.sections),
            DIM,
        )
        response = CreateInfographicResponse(
            job_id=job_id,
            status=JobStatus.REVIEWING,
            artifact_type="infographic",
            teacher_payload=teacher_payload,
            content_plan=content_plan,
        )
        _persist_response(response)
        return response

    # ── Stage 2: Spec planning ─────────────────────────────────────────────
    spec = create_artifact_spec(artifact_type="infographic", prompt=planner_prompt)
    auto_select_format = teacher_payload.pipeline_mode == PipelineMode.FAST

    if auto_select_format:
        content_plan = _approve_content_plan(content_plan)

    visual_format_selection = recommend_visual_formats(
        payload=teacher_payload,
        content_plan=content_plan,
        recommended_spec=spec,
        auto_select=auto_select_format,
    )
    visual_format = _selected_visual_format(visual_format_selection)

    spec = spec.model_copy(
        update={
            "content_plan": content_plan,
            "visual_format": visual_format,
            "visual_format_selection": visual_format_selection,
        },
    )

    log.info(
        "\n%s\n%s  sections : %d\n%s  approved : %s\n%s  formats  : %d\n%s  selected : %s",
        div("Content Plan", col=GR),
        DIM, len(content_plan.sections),
        DIM, content_plan.approved,
        DIM, len(visual_format_selection.options),
        DIM, visual_format.title if visual_format else "pending teacher choice",
    )

    return render_planned_infographic(
        job_id=job_id,
        teacher_payload=teacher_payload,
        content_plan=content_plan,
        spec=spec,
        persist=True,
    )


def prepare_visual_format_review(
    *,
    job_id: str,
    teacher_payload: TeacherPayload,
    content_plan: ContentPlan,
) -> CreateInfographicResponse:
    """Create and persist full-mode visual format options after content approval."""
    if not content_plan.approved:
        raise ValueError("Content plan must be approved before visual format selection.")

    planner_prompt = teacher_payload.source_prompt or teacher_payload.topic
    spec = create_artifact_spec(artifact_type="infographic", prompt=planner_prompt)
    visual_format_selection = recommend_visual_formats(
        payload=teacher_payload,
        content_plan=content_plan,
        recommended_spec=spec,
        auto_select=False,
    )
    spec = spec.model_copy(
        update={
            "content_plan": content_plan,
            "visual_format": None,
            "visual_format_selection": visual_format_selection,
        },
    )
    response = CreateInfographicResponse(
        job_id=job_id,
        status=JobStatus.REVIEWING,
        artifact_type="infographic",
        teacher_payload=teacher_payload,
        content_plan=content_plan,
        spec=spec,
    )
    _persist_response(response)
    return response


def render_selected_visual_format(
    *,
    job_id: str,
    teacher_payload: TeacherPayload,
    content_plan: ContentPlan,
    spec: InfographicSpec,
    selected_option_id: str | None,
) -> CreateInfographicResponse:
    """Apply a selected full-mode visual format and render the infographic."""
    if not content_plan.approved:
        raise ValueError("Content plan must be approved before rendering.")
    if spec.visual_format_selection is None:
        raise ValueError("Visual format options are not ready for this job.")

    visual_format = _selected_or_recommended_visual_format(
        spec.visual_format_selection,
        selected_option_id,
    )
    visual_format_selection = spec.visual_format_selection.model_copy(
        update={
            "selected_option_id": visual_format.option_id,
            "auto_selected": selected_option_id is None,
        },
    )
    locked_spec = spec.model_copy(
        update={
            "infographic_type": visual_format.infographic_type,
            "type_category": visual_format.type_category,
            "render_path": visual_format.render_path,
            "visual_style": visual_format.visual_style,
            "content_plan": content_plan,
            "visual_format": visual_format,
            "visual_format_selection": visual_format_selection,
        },
    )
    return render_planned_infographic(
        job_id=job_id,
        teacher_payload=teacher_payload,
        content_plan=content_plan,
        spec=locked_spec,
        persist=True,
    )


def render_planned_infographic(
    *,
    job_id: str,
    teacher_payload: TeacherPayload,
    content_plan: ContentPlan,
    spec: InfographicSpec,
    persist: bool,
) -> CreateInfographicResponse:
    """Render a fully planned spec and return the normal create response."""
    store = get_job_store()
    store.update_stage(
        job_id,
        JobStage.RENDERING,
        "Rendering infographic.",
        status=JobStatus.GENERATING,
    )
    log.info(
        "\n%s\n%s  type    : %s%s%s\n%s  render  : %s\n%s  palette : %s\n%s  nodes   : %d",
        div("✓ Planning", col=GR),
        DIM, GR + B, spec.infographic_type, R,
        DIM, spec.render_path,
        DIM, spec.visual_style.color_palette,
        DIM, len(spec.content_scaffold.key_nodes),
    )

    # ── Rendering + Quality ────────────────────────────────────────────────
    output_path: str | None = None
    quality: QualityResult | None = None
    quality_flag: bool = False
    status = JobStatus.COMPLETED

    try:
        for attempt in range(MAX_RENDER_RETRIES + 1):
            output_path = render_infographic(spec, job_id)
            html_content = Path(output_path).read_text(encoding="utf-8")
            store.update_stage(
                job_id,
                JobStage.QUALITY,
                "Checking quality.",
                status=JobStatus.GENERATING,
            )
            quality = evaluate(spec, html_content)

            q_col = GR if quality.passed else YE
            log.info(
                "\n%s\n%s  attempt : %d / %d\n%s  score   : %s%.4f%s  passed=%s\n%s  output  : %s",
                div(f"{'✓' if quality.passed else '⚠'} Render + Quality (attempt {attempt+1})", col=q_col),
                DIM, attempt + 1, MAX_RENDER_RETRIES + 1,
                DIM, q_col + B, quality.score, R, quality.passed,
                DIM, output_path,
            )
            if quality.issues:
                for issue in quality.issues:
                    log.info("  %s⚠ %s%s", YE, issue, R)

            if quality.passed:
                break
            if attempt < MAX_RENDER_RETRIES:
                spec = revise_spec_from_quality(spec, quality)
                log.info("  %sRetrying render with revised spec.%s", YE, R)
                continue
            quality_flag = True
            log.info("  %sDelivering with quality_flag=True after %d retries.%s", YE, MAX_RENDER_RETRIES, R)

    except RendererNotFound as e:
        log.info("  %sNo renderer for type=%s — returning spec only.%s", DIM, spec.infographic_type, R)

    except Exception as exc:
        log.error("\n%s\n  %s", div("✕ Pipeline ERROR", col=RE), exc)
        status = JobStatus.FAILED

    log.info(
        "\n%s\n%s  status : %s%s%s  quality=%s",
        div("Pipeline END", col=BL),
        DIM, BL + B, status, R,
        f"{quality.score:.4f}" if quality else "—",
    )

    response = CreateInfographicResponse(
        job_id=job_id,
        status=status,
        artifact_type="infographic",
        teacher_payload=teacher_payload,
        content_plan=content_plan,
        spec=spec,
        output_path=output_path,
        quality=quality,
        quality_flag=quality_flag,
    )

    # ── Persist to SQLite ──────────────────────────────────────────────────
    if persist:
        _persist_response(response)

    return response


def _persist_response(response: CreateInfographicResponse) -> None:
    try:
        store = get_job_store()
        record = store.record_from_response(response)
        existing = store.get(response.job_id)
        if existing is not None:
            record = record.model_copy(
                update={
                    "created_at": existing.created_at,
                    "section_versions_json": existing.section_versions_json,
                    "feedback_events_json": existing.feedback_events_json,
                },
            )
        store.save(record)
    except Exception as exc:
        log.warning("[job_store] Failed to persist job %s: %s", response.job_id, exc)


def _approve_content_plan(content_plan: ContentPlan) -> ContentPlan:
    """Mark all generated draft sections approved for fast mode."""
    return content_plan.model_copy(
        update={
            "approved": True,
            "sections": [
                section.model_copy(update={"approved": True})
                for section in content_plan.sections
            ],
        },
    )


def _selected_visual_format(
    selection: VisualFormatSelection,
) -> VisualFormatOption | None:
    """Return the selected option from a format selection, when one exists."""
    if selection.selected_option_id is None:
        return None
    for option in selection.options:
        if option.option_id == selection.selected_option_id:
            return option
    return None


def _selected_or_recommended_visual_format(
    selection: VisualFormatSelection,
    selected_option_id: str | None,
) -> VisualFormatOption:
    if not selection.options:
        raise ValueError("Visual format selection has no options.")

    option_id = selected_option_id
    if option_id is None:
        recommended = next((option for option in selection.options if option.recommended), None)
        return recommended or selection.options[0]

    for option in selection.options:
        if option.option_id == option_id:
            return option
    raise ValueError(f"Visual format option '{option_id}' was not found.")
