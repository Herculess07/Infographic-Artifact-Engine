"""Content planning for infographic generation.

This stage creates teacher-reviewable section cards before the renderer-facing
InfographicSpec is created. It does not block generation yet.
"""

from __future__ import annotations

import logging
import re

from pydantic import ValidationError

from app.models.infographic import ContentPlan, SectionNode, TeacherPayload
from app.services.llm.factory import get_llm_provider
from app.services.llm.provider import LLMProviderError, LLMProviderNotConfigured


CONTENT_PLAN_SYSTEM_PROMPT = """
You are the Content Planner for a K-12 educational infographic agent.

Convert the TeacherPayload into one JSON object for a ContentPlan.
Do not return markdown. Do not explain. Return JSON only.

Planning rules:
- Create 3 to 6 sections.
- Each section must be useful as one visual concept card for a teacher review UI.
- Keep language appropriate for the requested class level.
- Use short, stable section_id values like section-1, section-2, section-3.
- teaching_purpose should explain why the section belongs in the lesson.
- key_content should contain 1 to 3 concise teaching points.
- visual_hint should suggest what visual element fits that section.
- difficulty_level should be low, medium, or high.
- Do not include HTML, CSS, SVG, or renderer instructions.
- Set approved to false. Approval is handled by later pipeline steps.

JSON shape:
{
  "topic": "main topic",
  "class_level": "Class 7 or null",
  "bloom_level": "Remember, Understand, Apply, Analyze, or null",
  "teaching_goal": "teacher goal or null",
  "sections": [
    {
      "section_id": "section-1",
      "title": "short section title",
      "teaching_purpose": "why this section helps the lesson",
      "key_content": ["one concise point", "optional second point"],
      "visual_hint": "simple visual idea",
      "difficulty_level": "low or medium or high"
    }
  ],
  "approved": false
}
""".strip()


def create_content_plan(payload: TeacherPayload) -> ContentPlan:
    """Create a structured teaching plan from the normalized teacher payload."""
    try:
        provider = get_llm_provider()
        raw = provider.generate_json(
            system_prompt=CONTENT_PLAN_SYSTEM_PROMPT,
            user_prompt=payload.model_dump_json(exclude_none=True),
        )
        logging.info("[content_plan] LLM returned payload: %s", raw)
        return _content_plan_from_llm_payload(raw, payload)
    except (LLMProviderNotConfigured, LLMProviderError, ValidationError, ValueError) as exc:
        logging.warning(
            "[content_plan] LLM path failed (%s: %s) - using deterministic fallback.",
            type(exc).__name__,
            exc,
        )
        return create_fallback_content_plan(payload)


def create_fallback_content_plan(payload: TeacherPayload) -> ContentPlan:
    """Deterministic plan so the pipeline works without model credentials."""
    topic = payload.topic.strip()
    sections = [
        SectionNode(
            section_id="section-1",
            title=f"What is {topic}?",
            teaching_purpose="Introduce the core idea before adding details.",
            key_content=[f"Define {topic} in simple classroom language."],
            visual_hint="main title card or central concept bubble",
            difficulty_level="low",
        ),
        SectionNode(
            section_id="section-2",
            title="Key parts",
            teaching_purpose="Break the topic into the most important learnable pieces.",
            key_content=[f"Show the main parts, stages, or facts of {topic}."],
            visual_hint="3 to 5 labeled nodes",
            difficulty_level="medium",
        ),
        SectionNode(
            section_id="section-3",
            title="Classroom connection",
            teaching_purpose="Help students connect the idea to an example or use case.",
            key_content=[f"Add one familiar example related to {topic}."],
            visual_hint="example callout or quick fact card",
            difficulty_level="medium",
        ),
    ]
    return ContentPlan(
        topic=topic,
        class_level=payload.class_level,
        bloom_level=payload.bloom_level,
        teaching_goal=payload.teaching_goal,
        sections=sections,
        approved=False,
    )


def _content_plan_from_llm_payload(
    raw: dict,
    source_payload: TeacherPayload,
) -> ContentPlan:
    normalized = dict(raw)
    normalized["topic"] = normalized.get("topic") or source_payload.topic
    normalized["class_level"] = normalized.get("class_level") or source_payload.class_level
    normalized["bloom_level"] = normalized.get("bloom_level") or source_payload.bloom_level
    normalized["teaching_goal"] = normalized.get("teaching_goal") or source_payload.teaching_goal
    normalized["approved"] = False

    sections = normalized.get("sections")
    if not isinstance(sections, list) or not sections:
        raise ValueError("ContentPlan requires at least one section")

    normalized["sections"] = [
        _normalize_section(section, index)
        for index, section in enumerate(sections, start=1)
    ]
    return ContentPlan.model_validate(normalized)


def _normalize_section(section: object, index: int) -> dict:
    if not isinstance(section, dict):
        raise ValueError("ContentPlan sections must be objects")

    normalized = dict(section)
    section_id = str(normalized.get("section_id") or f"section-{index}")
    normalized["section_id"] = _slug(section_id, fallback=f"section-{index}")
    normalized["title"] = str(normalized.get("title") or f"Section {index}").strip()
    normalized["difficulty_level"] = _difficulty(normalized.get("difficulty_level"))
    return normalized


def _slug(value: str, *, fallback: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or fallback


def _difficulty(value: object) -> str:
    text = str(value or "medium").strip().lower()
    if text in {"low", "medium", "high"}:
        return text
    return "medium"
