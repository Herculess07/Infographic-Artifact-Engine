"""Visual format recommendation for teacher-facing option cards."""

from __future__ import annotations

import json
import logging
import re

from pydantic import ValidationError

from app.models.infographic import (
    ContentPlan,
    InfographicSpec,
    InfographicType,
    RenderPath,
    TeacherPayload,
    TypeCategory,
    VisualFormatOption,
    VisualFormatSelection,
    VisualStyle,
)
from app.services.llm.factory import get_llm_provider
from app.services.llm.provider import LLMProviderError, LLMProviderNotConfigured


FORMAT_RECOMMENDER_SYSTEM_PROMPT = """
You are the Visual Format Recommender for a K-12 infographic agent.

Return 2 or 3 teacher-facing visual format option cards as one JSON object.
Do not return markdown. Do not explain. Return JSON only.

Each option must combine type, category, style, preview hint, and reason.
The teacher should choose one complete visual format, not raw settings.

Rules:
- The first option must be recommended=true and should usually match the current planner recommendation.
- Keep titles teacher-friendly: Cycle Diagram, Flowchart, Timeline, Concept Map, Labeled Diagram, Comparison Table, Bar Chart, Pie Chart.
- Use short reasons focused on teaching fit, not technical renderer details.
- Avoid duplicate infographic_type values.
- Use only allowed enum values.
- Set selected_option_id to null and auto_selected to false. The pipeline will fill these for fast mode.

Allowed enum values:
- infographic_type: cycle_diagram, concept_map, labeled_diagram, flowchart, timeline,
  comparison_table, bar_chart, pie_chart
- type_category: process_flow, structural, comparison, data_viz, conceptual
- render_path: image_gen, code_path, chart_path

Render path rules:
- labeled_diagram -> image_gen
- bar_chart, pie_chart -> chart_path
- cycle_diagram, concept_map, flowchart, timeline, comparison_table -> code_path

JSON shape:
{
  "options": [
    {
      "option_id": "cycle-diagram",
      "title": "Cycle Diagram",
      "infographic_type": "cycle_diagram",
      "type_category": "process_flow",
      "render_path": "code_path",
      "visual_style": {
        "age_group": "Class 7 or null",
        "color_palette": "auto",
        "density": "medium",
        "layout": "short layout name",
        "label_style": "short label style"
      },
      "reason": "Best for showing a repeating process.",
      "preview_hint": "Small circular process preview",
      "recommended": true
    }
  ],
  "selected_option_id": null,
  "auto_selected": false
}
""".strip()


def recommend_visual_formats(
    *,
    payload: TeacherPayload,
    content_plan: ContentPlan,
    recommended_spec: InfographicSpec,
    auto_select: bool,
) -> VisualFormatSelection:
    """Return 2-3 complete visual format option cards."""
    try:
        provider = get_llm_provider()
        raw = provider.generate_json(
            system_prompt=FORMAT_RECOMMENDER_SYSTEM_PROMPT,
            user_prompt=_build_user_prompt(payload, content_plan, recommended_spec),
        )
        logging.info("[format_recommender] LLM returned payload: %s", raw)
        selection = _selection_from_llm_payload(raw, recommended_spec)
    except (LLMProviderNotConfigured, LLMProviderError, ValidationError, ValueError) as exc:
        logging.warning(
            "[format_recommender] LLM path failed (%s: %s) - using deterministic fallback.",
            type(exc).__name__,
            exc,
        )
        selection = create_fallback_visual_format_selection(recommended_spec)

    if auto_select:
        top_option = _top_option(selection, recommended_spec)
        return selection.model_copy(
            update={
                "selected_option_id": top_option.option_id,
                "auto_selected": True,
            },
        )

    return selection.model_copy(
        update={
            "selected_option_id": None,
            "auto_selected": False,
        },
    )


def create_fallback_visual_format_selection(
    recommended_spec: InfographicSpec,
) -> VisualFormatSelection:
    """Deterministic option cards for local dev and malformed LLM output."""
    recommended_type = recommended_spec.infographic_type
    option_types = [recommended_type]
    option_types.extend(_alternative_types(recommended_type))

    options: list[VisualFormatOption] = []
    seen: set[InfographicType] = set()
    for infographic_type in option_types:
        if infographic_type in seen:
            continue
        seen.add(infographic_type)
        options.append(
            _build_option(
                infographic_type=infographic_type,
                base_spec=recommended_spec,
                recommended=infographic_type == recommended_type,
            ),
        )
        if len(options) == 3:
            break

    return VisualFormatSelection(options=options, selected_option_id=None, auto_selected=False)


def _build_user_prompt(
    payload: TeacherPayload,
    content_plan: ContentPlan,
    recommended_spec: InfographicSpec,
) -> str:
    body = {
        "teacher_payload": payload.model_dump(mode="json", exclude_none=True),
        "content_plan": content_plan.model_dump(mode="json", exclude_none=True),
        "current_recommendation": {
            "infographic_type": recommended_spec.infographic_type.value,
            "type_category": recommended_spec.type_category.value,
            "render_path": recommended_spec.render_path.value,
            "visual_style": recommended_spec.visual_style.model_dump(mode="json"),
        },
    }
    return json.dumps(body, ensure_ascii=True)


def _selection_from_llm_payload(
    raw: dict,
    recommended_spec: InfographicSpec,
) -> VisualFormatSelection:
    options = raw.get("options")
    if not isinstance(options, list) or not options:
        raise ValueError("VisualFormatSelection requires options")

    normalized_options = [
        _normalize_option(option, index)
        for index, option in enumerate(options, start=1)
        if isinstance(option, dict)
    ]
    if not normalized_options:
        raise ValueError("VisualFormatSelection requires object options")

    selection = VisualFormatSelection.model_validate(
        {
            "options": normalized_options,
            "selected_option_id": None,
            "auto_selected": False,
        },
    )
    selection = _dedupe_and_limit(selection)
    selection = _ensure_recommended_first(selection, recommended_spec)

    if len(selection.options) < 2:
        fallback = create_fallback_visual_format_selection(recommended_spec)
        merged = selection.options + [
            option
            for option in fallback.options
            if option.infographic_type not in {existing.infographic_type for existing in selection.options}
        ]
        selection = VisualFormatSelection(options=merged[:3])

    return selection


def _normalize_option(option: dict, index: int) -> dict:
    normalized = dict(option)
    raw_type = str(normalized.get("infographic_type") or "").strip()
    infographic_type = InfographicType(raw_type)
    normalized["infographic_type"] = infographic_type
    normalized["type_category"] = _type_category_for_type(infographic_type)
    normalized["render_path"] = _render_path_for_type(infographic_type)
    normalized["option_id"] = _slug(
        str(normalized.get("option_id") or normalized.get("title") or infographic_type.value),
        fallback=f"option-{index}",
    )
    normalized["title"] = str(normalized.get("title") or _title_for_type(infographic_type)).strip()
    normalized["reason"] = str(normalized.get("reason") or _reason_for_type(infographic_type)).strip()
    normalized["preview_hint"] = str(
        normalized.get("preview_hint") or _preview_hint_for_type(infographic_type),
    ).strip()
    normalized["recommended"] = bool(normalized.get("recommended", index == 1))
    return normalized


def _dedupe_and_limit(selection: VisualFormatSelection) -> VisualFormatSelection:
    seen: set[InfographicType] = set()
    options: list[VisualFormatOption] = []
    for option in selection.options:
        if option.infographic_type in seen:
            continue
        seen.add(option.infographic_type)
        options.append(option)
        if len(options) == 3:
            break
    return VisualFormatSelection(options=options, selected_option_id=None, auto_selected=False)


def _ensure_recommended_first(
    selection: VisualFormatSelection,
    recommended_spec: InfographicSpec,
) -> VisualFormatSelection:
    if not selection.options:
        return create_fallback_visual_format_selection(recommended_spec)

    recommended_type = recommended_spec.infographic_type
    existing_index = next(
        (
            index
            for index, option in enumerate(selection.options)
            if option.infographic_type == recommended_type
        ),
        None,
    )

    options = list(selection.options)
    if existing_index is None:
        options.insert(0, _build_option(recommended_type, recommended_spec, recommended=True))
    else:
        first = options.pop(existing_index)
        options.insert(0, first.model_copy(update={"recommended": True}))

    options = [
        option.model_copy(update={"recommended": index == 0})
        for index, option in enumerate(options[:3])
    ]
    return VisualFormatSelection(options=options, selected_option_id=None, auto_selected=False)


def _top_option(
    selection: VisualFormatSelection,
    recommended_spec: InfographicSpec,
) -> VisualFormatOption:
    if selection.options:
        return selection.options[0]
    return _build_option(recommended_spec.infographic_type, recommended_spec, recommended=True)


def _build_option(
    infographic_type: InfographicType,
    base_spec: InfographicSpec,
    recommended: bool,
) -> VisualFormatOption:
    title = _title_for_type(infographic_type)
    return VisualFormatOption(
        option_id=_slug(title, fallback=infographic_type.value),
        title=title,
        infographic_type=infographic_type,
        type_category=_type_category_for_type(infographic_type),
        render_path=_render_path_for_type(infographic_type),
        visual_style=_style_for_type(infographic_type, base_spec.visual_style),
        reason=_reason_for_type(infographic_type),
        preview_hint=_preview_hint_for_type(infographic_type),
        recommended=recommended,
    )


def _alternative_types(infographic_type: InfographicType) -> list[InfographicType]:
    match infographic_type:
        case InfographicType.CYCLE_DIAGRAM:
            return [InfographicType.FLOWCHART, InfographicType.LABELED_DIAGRAM]
        case InfographicType.FLOWCHART:
            return [InfographicType.CYCLE_DIAGRAM, InfographicType.TIMELINE]
        case InfographicType.TIMELINE:
            return [InfographicType.FLOWCHART, InfographicType.CONCEPT_MAP]
        case InfographicType.CONCEPT_MAP:
            return [InfographicType.FLOWCHART, InfographicType.LABELED_DIAGRAM]
        case InfographicType.LABELED_DIAGRAM:
            return [InfographicType.CONCEPT_MAP, InfographicType.FLOWCHART]
        case InfographicType.COMPARISON_TABLE:
            return [InfographicType.BAR_CHART, InfographicType.CONCEPT_MAP]
        case InfographicType.BAR_CHART:
            return [InfographicType.PIE_CHART, InfographicType.COMPARISON_TABLE]
        case InfographicType.PIE_CHART:
            return [InfographicType.BAR_CHART, InfographicType.COMPARISON_TABLE]
    return [InfographicType.CONCEPT_MAP, InfographicType.FLOWCHART]


def _type_category_for_type(infographic_type: InfographicType) -> TypeCategory:
    if infographic_type in {InfographicType.CYCLE_DIAGRAM, InfographicType.FLOWCHART, InfographicType.TIMELINE}:
        return TypeCategory.PROCESS_FLOW
    if infographic_type == InfographicType.LABELED_DIAGRAM:
        return TypeCategory.STRUCTURAL
    if infographic_type == InfographicType.COMPARISON_TABLE:
        return TypeCategory.COMPARISON
    if infographic_type in {InfographicType.BAR_CHART, InfographicType.PIE_CHART}:
        return TypeCategory.DATA_VIZ
    return TypeCategory.CONCEPTUAL


def _render_path_for_type(infographic_type: InfographicType) -> RenderPath:
    if infographic_type == InfographicType.LABELED_DIAGRAM:
        return RenderPath.IMAGE_GEN
    if infographic_type in {InfographicType.BAR_CHART, InfographicType.PIE_CHART}:
        return RenderPath.CHART_PATH
    return RenderPath.CODE_PATH


def _style_for_type(infographic_type: InfographicType, base_style: VisualStyle) -> VisualStyle:
    layout_by_type = {
        InfographicType.CYCLE_DIAGRAM: "circular process",
        InfographicType.FLOWCHART: "step-by-step flow",
        InfographicType.TIMELINE: "horizontal timeline",
        InfographicType.CONCEPT_MAP: "central idea map",
        InfographicType.LABELED_DIAGRAM: "illustration with labels",
        InfographicType.COMPARISON_TABLE: "side-by-side comparison",
        InfographicType.BAR_CHART: "simple bar chart",
        InfographicType.PIE_CHART: "simple part-whole chart",
    }
    return base_style.model_copy(update={"layout": layout_by_type[infographic_type]})


def _title_for_type(infographic_type: InfographicType) -> str:
    return infographic_type.value.replace("_", " ").title()


def _reason_for_type(infographic_type: InfographicType) -> str:
    reasons = {
        InfographicType.CYCLE_DIAGRAM: "Best for showing a repeating process.",
        InfographicType.FLOWCHART: "Best for showing ordered steps or cause and effect.",
        InfographicType.TIMELINE: "Best for showing events or stages across time.",
        InfographicType.CONCEPT_MAP: "Best for connecting ideas around one central concept.",
        InfographicType.LABELED_DIAGRAM: "Best when students need to identify visible parts.",
        InfographicType.COMPARISON_TABLE: "Best for comparing two or more ideas side by side.",
        InfographicType.BAR_CHART: "Best when values need quick visual comparison.",
        InfographicType.PIE_CHART: "Best for showing parts of one whole.",
    }
    return reasons[infographic_type]


def _preview_hint_for_type(infographic_type: InfographicType) -> str:
    hints = {
        InfographicType.CYCLE_DIAGRAM: "Circular arrows with short labels",
        InfographicType.FLOWCHART: "Connected step cards",
        InfographicType.TIMELINE: "Ordered line with milestones",
        InfographicType.CONCEPT_MAP: "Central bubble with connected branches",
        InfographicType.LABELED_DIAGRAM: "Illustration with callout labels",
        InfographicType.COMPARISON_TABLE: "Clean columns and rows",
        InfographicType.BAR_CHART: "Bars with value labels",
        InfographicType.PIE_CHART: "Segmented circle with legend",
    }
    return hints[infographic_type]


def _slug(value: str, *, fallback: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or fallback
