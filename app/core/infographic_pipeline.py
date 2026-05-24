"""Core flow for creating an infographic artifact job.

Flow:
    request → planner (InfographicSpec) → renderer (HTML) → evaluator (QualityResult) → response
"""

from pathlib import Path
from uuid import uuid4

from app.core.logger import B, BL, DIM, GR, R, RE, YE, div, log
from app.models.artifact import JobStatus
from app.models.infographic import (
    CreateInfographicRequest,
    CreateInfographicResponse,
    QualityResult,
)
from app.storage.job_store import get_job_store
from app.subagents.artifacts.agent import create_artifact_spec
from app.subagents.infographics.quality.evaluator import PASS_THRESHOLD, evaluate
from app.subagents.infographics.renderers.router import RendererNotFound, render_infographic

MAX_RENDER_RETRIES = 2


def create_infographic(request: CreateInfographicRequest) -> CreateInfographicResponse:
    job_id = f"job_{uuid4().hex[:8]}"

    log.info(
        "\n%s\n%s  job_id : %s%s%s\n%s  prompt : %s%.120s%s",
        div("Pipeline START", col=BL),
        DIM, BL + B, job_id, R,
        DIM, R, request.prompt, "…" if len(request.prompt) > 120 else "",
    )

    # ── Stage 1: Planning ──────────────────────────────────────────────────
    spec = create_artifact_spec(artifact_type="infographic", prompt=request.prompt)

    log.info(
        "\n%s\n%s  type    : %s%s%s\n%s  render  : %s\n%s  palette : %s\n%s  nodes   : %d",
        div("✓ Planning", col=GR),
        DIM, GR + B, spec.infographic_type, R,
        DIM, spec.render_path,
        DIM, spec.visual_style.color_palette,
        DIM, len(spec.content_scaffold.key_nodes),
    )

    # ── Stage 2: Rendering + Quality ───────────────────────────────────────
    output_path: str | None = None
    quality: QualityResult | None = None
    quality_flag: bool = False
    status = JobStatus.COMPLETED

    try:
        for attempt in range(MAX_RENDER_RETRIES + 1):
            output_path = render_infographic(spec, job_id)
            html_content = Path(output_path).read_text(encoding="utf-8")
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
                log.info("  %sRetrying render…%s", YE, R)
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
        spec=spec,
        output_path=output_path,
        quality=quality,
        quality_flag=quality_flag,
    )

    # ── Persist to SQLite ──────────────────────────────────────────────────
    try:
        store = get_job_store()
        store.save(store.record_from_response(response))
    except Exception as exc:
        log.warning("[job_store] Failed to persist job %s: %s", job_id, exc)

    return response
