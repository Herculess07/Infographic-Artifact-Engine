"""Infographic planner.

Primary path: ask the configured LLM provider for structured JSON.
Fallback path: deterministic local planner so development works without keys.
"""

import re
from typing import Any

import logging

from pydantic import ValidationError

from app.models.infographic import (
    ContentScaffold,
    InfographicSpec,
    InfographicType,
    RenderPath,
    TypeCategory,
    VisualStyle,
)
from app.services.llm.factory import get_llm_provider
from app.services.llm.provider import LLMProviderError, LLMProviderNotConfigured


PLANNER_SYSTEM_PROMPT = """
You are the Infographic Planner for a teacher artifact engine.

Convert the teacher request into one JSON object for an InfographicSpec.
Do not return markdown. Do not explain. Return JSON only.

Allowed enum values:
- infographic_type: cycle_diagram, concept_map, labeled_diagram, flowchart, timeline,
  comparison_table, bar_chart, pie_chart
- type_category: process_flow, structural, comparison, data_viz, conceptual
- render_path: image_gen, code_path, chart_path

JSON shape:
{
  "title": "short classroom-ready title",
  "topic": "main topic",
  "class_level": "Class 7 or null",
  "subject": "subject or null",
  "chapter": "chapter or null",
  "infographic_type": "one allowed infographic_type",
  "type_category": "one allowed type_category",
  "render_path": "one allowed render_path",
  "visual_style": {
    "age_group": "target age group or null",
    "color_palette": "short palette name",
    "density": "low | medium | high",
    "layout": "short layout name",
    "label_style": "short label style"
  },
  "content_scaffold": {
    "key_nodes": ["important visual nodes"],
    "relationships": "how nodes connect",
    "key_facts": ["important facts"],
    "sections": ["major sections"]
  },
  "prompt_template_id": "short template id or null",
  "additional_instructions": "extra renderer guidance or null"
}

Pick the render_path by artifact need:
- image_gen for natural illustrated diagrams and labeled visuals
- code_path for timelines, flowcharts, comparison tables, and structured layouts
- chart_path for numeric/data charts
""".strip()


def create_infographic_spec(prompt: str) -> InfographicSpec:
    # LLM path is the real planner direction. Fallback is only for local dev/tests.
    try:
        provider = get_llm_provider()
        
        payload = provider.generate_json(
            system_prompt=PLANNER_SYSTEM_PROMPT,
            user_prompt=prompt,
        )
        return _spec_from_llm_payload(payload, prompt)
    except (LLMProviderNotConfigured, LLMProviderError, ValidationError):
        return create_fallback_infographic_spec(prompt)


def create_fallback_infographic_spec(prompt: str) -> InfographicSpec:
    # Deterministic fallback keeps the API usable without model credentials.
    topic = _extract_topic(prompt)
    class_level = _extract_class_level(prompt)
    infographic_type = _choose_infographic_type(prompt)
    render_path = _choose_render_path(infographic_type)

    return InfographicSpec(
        title=topic.title(),
        topic=topic,
        class_level=class_level,
        infographic_type=infographic_type,
        type_category=_choose_type_category(infographic_type),
        render_path=render_path,
        visual_style=VisualStyle(
            age_group=class_level,
            color_palette="classroom_bright",
            density="medium",
            layout="auto",
            label_style="clear_short_labels",
        ),
        content_scaffold=ContentScaffold(
            key_nodes=[topic.title()],
            relationships="auto",
            sections=["Overview", "Key Points"],
        ),
    )


def _spec_from_llm_payload(payload: dict[str, Any], prompt: str) -> InfographicSpec:
    topic = str(payload.get("topic") or _extract_topic(prompt)).strip()
    title = str(payload.get("title") or topic.title()).strip()

    normalized = {
        **payload,
        "title": title,
        "topic": topic,
        "infographic_type": _normalize_enum_value(
            payload.get("infographic_type"),
            InfographicType.CONCEPT_MAP,
        ),
        "type_category": _normalize_enum_value(
            payload.get("type_category"),
            TypeCategory.CONCEPTUAL,
        ),
        "render_path": _normalize_enum_value(
            payload.get("render_path"),
            RenderPath.IMAGE_GEN,
        ),
        "visual_style": payload.get("visual_style") or {},
        "content_scaffold": payload.get("content_scaffold") or {},
    }
    return InfographicSpec.model_validate(normalized)


def _normalize_enum_value(value: Any, fallback: Any) -> str:
    allowed = {item.value for item in type(fallback)}
    raw = str(value or "").strip().lower()
    return raw if raw in allowed else fallback.value


def _extract_class_level(prompt: str) -> str | None:
    # Example: "for Class 7" -> "Class 7"
    match = re.search(r"\bclass\s*(\d+)\b", prompt, flags=re.IGNORECASE)
    if match is None:
        return None
    return f"Class {match.group(1)}"


def _extract_topic(prompt: str) -> str:
    # Remove common command words so the remaining text becomes the topic.
    topic = re.sub(r"\bclass\s*\d+\b", "", prompt, flags=re.IGNORECASE)
    topic = re.sub(
        r"\b(generate|create|make|an|a|infographic|on|about|for)\b",
        "",
        topic,
        flags=re.IGNORECASE,
    )
    topic = re.sub(r"\s+", " ", topic).strip(" .")
    return topic.lower() or prompt.strip().lower()


def _choose_infographic_type(prompt: str) -> InfographicType:
    lower = prompt.lower()
    if "cycle" in lower:
        return InfographicType.CYCLE_DIAGRAM
    if "timeline" in lower:
        return InfographicType.TIMELINE
    if "compare" in lower or "difference" in lower or " vs " in lower:
        return InfographicType.COMPARISON_TABLE
    if "chart" in lower or "graph" in lower:
        return InfographicType.BAR_CHART
    if "flow" in lower or "steps" in lower or "process" in lower:
        return InfographicType.FLOWCHART
    if "diagram" in lower or "label" in lower:
        return InfographicType.LABELED_DIAGRAM
    return InfographicType.CONCEPT_MAP


def _choose_render_path(infographic_type: InfographicType) -> RenderPath:
    if infographic_type in {InfographicType.BAR_CHART, InfographicType.PIE_CHART}:
        return RenderPath.CHART_PATH
    if infographic_type in {
        InfographicType.FLOWCHART,
        InfographicType.TIMELINE,
        InfographicType.COMPARISON_TABLE,
    }:
        return RenderPath.CODE_PATH
    return RenderPath.IMAGE_GEN


def _choose_type_category(infographic_type: InfographicType) -> TypeCategory:
    if infographic_type in {InfographicType.CYCLE_DIAGRAM, InfographicType.FLOWCHART}:
        return TypeCategory.PROCESS_FLOW
    if infographic_type == InfographicType.COMPARISON_TABLE:
        return TypeCategory.COMPARISON
    if infographic_type in {InfographicType.BAR_CHART, InfographicType.PIE_CHART}:
        return TypeCategory.DATA_VIZ
    if infographic_type == InfographicType.LABELED_DIAGRAM:
        return TypeCategory.STRUCTURAL
    return TypeCategory.CONCEPTUAL
