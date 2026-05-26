"""Teacher review actions for draft infographic content plans."""

from __future__ import annotations

import json
import logging

from pydantic import ValidationError

from app.models.infographic import (
    ContentPlan,
    ContentPlanSectionAction,
    ContentPlanSectionReviewRequest,
    SectionNode,
    TeacherPayload,
)
from app.services.llm.factory import get_llm_provider
from app.services.llm.provider import LLMProviderError, LLMProviderNotConfigured


SECTION_REVIEW_SYSTEM_PROMPT = """
You revise one draft section for a K-12 infographic content review UI.

Return one JSON object for SectionNode only. Do not return markdown.

Rules:
- Preserve the same section_id.
- Do not include HTML, CSS, SVG, or renderer instructions.
- Keep key_content as 1 to 3 concise teaching points.
- For simplify, keep only the essential idea.
- For expand, add useful classroom detail without making the section long.
- For regenerate, rewrite the section around the same topic and teacher goal.
- Set approved to false.

JSON shape:
{
  "section_id": "section-1",
  "title": "short section title",
  "teaching_purpose": "why this helps the lesson",
  "key_content": ["one concise point"],
  "visual_hint": "simple visual idea",
  "difficulty_level": "low or medium or high",
  "version": 2,
  "approved": false
}
""".strip()


def apply_content_review_action(
    *,
    content_plan: ContentPlan,
    section_id: str,
    request: ContentPlanSectionReviewRequest,
    teacher_payload: TeacherPayload | None = None,
) -> ContentPlan:
    """Apply one teacher review action to a content plan."""
    index = _section_index(content_plan, section_id)
    current_section = content_plan.sections[index]

    match request.action:
        case ContentPlanSectionAction.APPROVE:
            next_sections = _replace_section(
                content_plan.sections,
                index,
                current_section.model_copy(update={"approved": True}),
            )
        case ContentPlanSectionAction.REMOVE:
            if len(content_plan.sections) <= 1:
                raise ValueError("Content plan must keep at least one section.")
            next_sections = [
                section
                for section in content_plan.sections
                if section.section_id != section_id
            ]
        case ContentPlanSectionAction.UPDATE:
            next_sections = _replace_section(
                content_plan.sections,
                index,
                _update_section(current_section, request),
            )
        case (
            ContentPlanSectionAction.SIMPLIFY
            | ContentPlanSectionAction.EXPAND
            | ContentPlanSectionAction.REGENERATE
        ):
            next_sections = _replace_section(
                content_plan.sections,
                index,
                _rewrite_section(
                    content_plan=content_plan,
                    current_section=current_section,
                    action=request.action,
                    teacher_payload=teacher_payload,
                ),
            )

    return _with_approval_state(content_plan, next_sections)


def _section_index(content_plan: ContentPlan, section_id: str) -> int:
    for index, section in enumerate(content_plan.sections):
        if section.section_id == section_id:
            return index
    raise KeyError(section_id)


def _replace_section(
    sections: list[SectionNode],
    index: int,
    next_section: SectionNode,
) -> list[SectionNode]:
    next_sections = list(sections)
    next_sections[index] = next_section
    return next_sections


def _update_section(
    section: SectionNode,
    request: ContentPlanSectionReviewRequest,
) -> SectionNode:
    updates = request.model_dump(
        exclude={"action"},
        exclude_none=True,
    )
    return section.model_copy(
        update={
            **updates,
            "approved": False,
            "version": section.version + 1,
        },
    )


def _rewrite_section(
    *,
    content_plan: ContentPlan,
    current_section: SectionNode,
    action: ContentPlanSectionAction,
    teacher_payload: TeacherPayload | None,
) -> SectionNode:
    try:
        provider = get_llm_provider()
        raw = provider.generate_json(
            system_prompt=SECTION_REVIEW_SYSTEM_PROMPT,
            user_prompt=_review_user_prompt(
                content_plan=content_plan,
                current_section=current_section,
                action=action,
                teacher_payload=teacher_payload,
            ),
        )
        return _section_from_llm_payload(raw, current_section)
    except (LLMProviderNotConfigured, LLMProviderError, ValidationError, ValueError) as exc:
        logging.warning(
            "[content_review] LLM section rewrite failed (%s: %s) - using fallback.",
            type(exc).__name__,
            exc,
        )
        return _fallback_rewrite(current_section, content_plan.topic, action)


def _review_user_prompt(
    *,
    content_plan: ContentPlan,
    current_section: SectionNode,
    action: ContentPlanSectionAction,
    teacher_payload: TeacherPayload | None,
) -> str:
    body = {
        "action": action.value,
        "teacher_payload": (
            teacher_payload.model_dump(mode="json", exclude_none=True)
            if teacher_payload
            else None
        ),
        "content_plan": content_plan.model_dump(mode="json", exclude_none=True),
        "current_section": current_section.model_dump(mode="json", exclude_none=True),
    }
    return json.dumps(body, ensure_ascii=True)


def _section_from_llm_payload(raw: dict, current_section: SectionNode) -> SectionNode:
    normalized = dict(raw)
    normalized["section_id"] = current_section.section_id
    normalized["version"] = current_section.version + 1
    normalized["approved"] = False
    return SectionNode.model_validate(normalized)


def _fallback_rewrite(
    section: SectionNode,
    topic: str,
    action: ContentPlanSectionAction,
) -> SectionNode:
    if action == ContentPlanSectionAction.SIMPLIFY:
        key_content = section.key_content[:1] or [f"Explain the essential idea of {topic}."]
        teaching_purpose = "Keep the section focused on the single most important classroom point."
        title = section.title
    elif action == ContentPlanSectionAction.EXPAND:
        key_content = list(section.key_content)
        key_content.append(f"Add one classroom example that connects this point to {topic}.")
        teaching_purpose = section.teaching_purpose or "Add enough detail for students to connect the idea."
        title = section.title
    else:
        key_content = [
            f"Explain how this part supports the main topic: {topic}.",
            "Use one familiar classroom example.",
        ]
        teaching_purpose = "Replace the section with a clearer teaching angle."
        title = f"{topic} focus"

    return section.model_copy(
        update={
            "title": title,
            "teaching_purpose": teaching_purpose,
            "key_content": key_content[:3],
            "visual_hint": section.visual_hint or "simple labeled visual",
            "version": section.version + 1,
            "approved": False,
        },
    )


def _with_approval_state(
    content_plan: ContentPlan,
    sections: list[SectionNode],
) -> ContentPlan:
    return content_plan.model_copy(
        update={
            "sections": sections,
            "approved": bool(sections) and all(section.approved for section in sections),
        },
    )
