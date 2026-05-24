"""Renderer router — picks and runs the correct renderer for a given spec.

Two-layer rendering pipeline (per ROADMAP):

  Layer 2 — LLM Renderer (dynamic):
    Sends InfographicSpec to the LLM which writes the full HTML/CSS/SVG.
    Content AND visual structure are generated fresh each time.
    Used for: code_path and chart_path types.

  Layer 4 — Static Python Renderer (fallback):
    Pre-built Python code that generates deterministic HTML from the spec.
    Guaranteed valid output. Used when LLM renderer fails or is unavailable.

  labeled_diagram uses LabeledDiagramRenderer (static + image model call).

All infographic types (Phases 1-8):
  flowchart         → LLM → FlowchartRenderer fallback
  timeline          → LLM → TimelineRenderer fallback
  comparison_table  → LLM → ComparisonTableRenderer fallback
  cycle_diagram     → LLM → CycleDiagramRenderer fallback
  concept_map       → LLM → ConceptMapRenderer fallback
  bar_chart         → LLM → BarChartRenderer fallback
  pie_chart         → LLM → PieChartRenderer fallback
  labeled_diagram   → LabeledDiagramRenderer (image_gen path, always static)
"""

from __future__ import annotations

from app.core.logger import log
from app.models.infographic import InfographicSpec, InfographicType, RenderPath
from app.subagents.infographics.renderers.bar_chart import BarChartRenderer
from app.subagents.infographics.renderers.base import BaseRenderer
from app.subagents.infographics.renderers.comparison_table import ComparisonTableRenderer
from app.subagents.infographics.renderers.concept_map import ConceptMapRenderer
from app.subagents.infographics.renderers.cycle_diagram import CycleDiagramRenderer
from app.subagents.infographics.renderers.flowchart import FlowchartRenderer
from app.subagents.infographics.renderers.labeled_diagram import LabeledDiagramRenderer
from app.subagents.infographics.renderers.llm_renderer import LLMRenderer, LLMRendererError
from app.subagents.infographics.renderers.pie_chart import PieChartRenderer
from app.subagents.infographics.renderers.timeline import TimelineRenderer


class RendererNotFound(ValueError):
    """Raised when no renderer supports the requested infographic_type."""


# ── Public entry point ─────────────────────────────────────────────────────

def render_infographic(spec: InfographicSpec, job_id: str) -> str:
    """Pick renderer and run it. Returns absolute output file path.

    Strategy:
      - labeled_diagram + image_gen → LabeledDiagramRenderer
      - code_path/chart → try LLMRenderer first; fall back to static on failure
    """
    # Only true labeled diagrams should use the hybrid image renderer.
    if (
        spec.render_path == RenderPath.IMAGE_GEN
        and spec.infographic_type == InfographicType.LABELED_DIAGRAM
    ):
        log.info("[router] image_gen → LabeledDiagramRenderer  job=%s", job_id)
        return LabeledDiagramRenderer().render(spec, job_id)

    if spec.render_path == RenderPath.IMAGE_GEN:
        log.warning(
            "[router] Ignoring image_gen for type=%s; using HTML renderer  job=%s",
            spec.infographic_type,
            job_id,
        )

    # Try dynamic LLM renderer
    try:
        log.info("[router] Trying LLMRenderer  job=%s  type=%s", job_id, spec.infographic_type)
        return LLMRenderer().render(spec, job_id)
    except LLMRendererError as exc:
        log.warning(
            "[router] LLMRenderer failed (job=%s): %s — falling back to static renderer",
            job_id, exc,
        )

    # Static Python renderer fallback
    static = _get_static_renderer(spec)
    log.info("[router] Static fallback: %s  job=%s", type(static).__name__, job_id)
    return static.render(spec, job_id)


# ── Static renderer registry ───────────────────────────────────────────────

def _get_static_renderer(spec: InfographicSpec) -> BaseRenderer:
    """Return the static Python renderer for this spec type.

    Raises:
        RendererNotFound: if the type has no static renderer.
    """
    match spec.infographic_type:
        case InfographicType.FLOWCHART:
            return FlowchartRenderer()
        case InfographicType.TIMELINE:
            return TimelineRenderer()
        case InfographicType.COMPARISON_TABLE:
            return ComparisonTableRenderer()
        case InfographicType.CYCLE_DIAGRAM:
            return CycleDiagramRenderer()
        case InfographicType.CONCEPT_MAP:
            return ConceptMapRenderer()
        case InfographicType.BAR_CHART:
            return BarChartRenderer()
        case InfographicType.PIE_CHART:
            return PieChartRenderer()
        case InfographicType.LABELED_DIAGRAM:
            return LabeledDiagramRenderer()
        case _:
            raise RendererNotFound(
                f"No static renderer for infographic_type={spec.infographic_type!r}. "
                "Supported: flowchart, timeline, comparison_table, cycle_diagram, "
                "concept_map, bar_chart, pie_chart, labeled_diagram"
            )
