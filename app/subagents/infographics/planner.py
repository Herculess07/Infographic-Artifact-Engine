"""Infographic planner.

Primary path: ask the configured LLM provider for structured JSON.
Fallback path: deterministic local planner so development works without keys.
"""

import logging
import re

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
Return every key shown in the JSON shape.

Planning rules:
- You must decide title, topic, infographic_type, type_category, and render_path.
- Use JSON null for optional context that is not present or safely inferable.
- Do not invent subject, chapter, board, or medium when the request does not say it.
- Keep title short and classroom-ready.
- Make content_scaffold renderer-ready: include concrete key_nodes, key_facts, and sections.
- Always set color_palette to "auto" unless the teacher explicitly asks for 
  a specific color. The renderer generates subject-appropriate colors automatically.
  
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
  "subject_family": "classify the subject into exactly one of:
  life_sciences, physical_sciences, humanities, language_arts,
  formal_sciences, earth_space, social_studies, technology, unknown",
  "infographic_type": "one allowed infographic_type",
  "type_category": "one allowed type_category",
  "render_path": "one allowed render_path",
  "visual_style": {
    "age_group": "target age group or null",
    "color_palette": "auto",
    "density": "low or medium or high",
    "layout": "short layout name",
    "label_style": "short label style"
  },
  "content_scaffold": {
    "key_nodes": ["important visual nodes or labels"],
    "relationships": "how nodes connect",
    "key_facts": ["important facts"],
    "sections": ["major sections or column headers for comparison_table"],
    "chart_data": {"Label": 42.0}
  },
  "prompt_template_id": "short template id or null",
  "additional_instructions": "extra renderer guidance or null"
}

Pick the render_path by infographic_type:
- image_gen only for labeled_diagram, where the final artifact needs a real illustration
- code_path for flowchart, timeline, comparison_table, cycle_diagram, and concept_map
- chart_path for bar_chart and pie_chart

Do not combine concept_map, cycle_diagram, flowchart, timeline, or comparison_table
with image_gen. Those should stay as clean HTML/SVG layouts.

Examples:
  Biology, Botany, Zoology, EVS, Health Science → life_sciences
  Physics, Chemistry, Earth Science             → physical_sciences
  History, Civics, Economics, Philosophy        → humanities
  English, Hindi, Gujarati, Tamil, Literature   → language_arts
  Mathematics, Statistics, Computer Science     → formal_sciences
  Geography, Geology, Astronomy, Environment    → earth_space
  Sociology, Political Science, Psychology      → social_studies
  ICT, Engineering, Technology                  → technology
  Anything else or unknown                      → unknown

This works for ALL curricula: CBSE, ICSE, US, Canada, IB, IGCSE, any state board.

The renderer will consume this spec directly, so do not leave required planning
decisions for Python code or the renderer to guess later.
""".strip()


def create_infographic_spec(prompt: str) -> InfographicSpec:
    # LLM path is the real planner direction. Fallback is only for local dev/tests.
    try:
        provider = get_llm_provider()
        payload = provider.generate_json(
            system_prompt=PLANNER_SYSTEM_PROMPT,
            user_prompt=prompt,
        )
        logging.info("[planner] LLM returned payload: %s", payload)
        return _spec_from_llm_payload(payload)
    except (LLMProviderNotConfigured, LLMProviderError, ValidationError) as exc:
        logging.warning("[planner] LLM path failed (%s: %s) — using deterministic fallback.", type(exc).__name__, exc)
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


def _spec_from_llm_payload(payload: dict) -> InfographicSpec:
    # The AI path should own topic/type/path decisions. If required fields are
    # missing or invalid, validation fails and the caller uses the fallback path.
    return InfographicSpec.model_validate(payload)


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
    if infographic_type == InfographicType.LABELED_DIAGRAM:
        return RenderPath.IMAGE_GEN
    if infographic_type in {
        InfographicType.CYCLE_DIAGRAM,
        InfographicType.CONCEPT_MAP,
        InfographicType.FLOWCHART,
        InfographicType.TIMELINE,
        InfographicType.COMPARISON_TABLE,
    }:
        return RenderPath.CODE_PATH
    return RenderPath.CODE_PATH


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
