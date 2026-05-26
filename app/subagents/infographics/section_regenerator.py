"""Regenerate one rendered infographic section as plain classroom text."""

from __future__ import annotations

import json
import logging
import re

from pydantic import BaseModel, Field, ValidationError

from app.models.infographic import InfographicSpec
from app.services.llm.factory import get_llm_provider
from app.services.llm.provider import LLMProviderError, LLMProviderNotConfigured


SECTION_REGEN_SYSTEM_PROMPT = """
You regenerate one editable section in a K-12 educational infographic.

Return JSON only. Do not return markdown, HTML, CSS, SVG, or JavaScript.

Rules:
- Return one concise replacement paragraph as plain text.
- Keep it teacher-safe and age appropriate.
- Preserve the meaning of the selected visual section.
- Follow the teacher instruction when provided.

JSON shape:
{
  "text": "replacement section text"
}
""".strip()


class RegeneratedSectionText(BaseModel):
    """Validated LLM output for section regeneration."""

    text: str = Field(..., min_length=1)


def regenerate_section_text(
    *,
    spec: InfographicSpec | None,
    section_id: str,
    current_html_block: str,
    instruction: str | None,
) -> str:
    """Return regenerated plain text for one rendered section."""
    current_text = _html_to_text(current_html_block)
    try:
        provider = get_llm_provider()
        raw = provider.generate_json(
            system_prompt=SECTION_REGEN_SYSTEM_PROMPT,
            user_prompt=_user_prompt(
                spec=spec,
                section_id=section_id,
                current_text=current_text,
                instruction=instruction,
            ),
        )
        generated = RegeneratedSectionText.model_validate(raw)
        return _clean_text(generated.text)
    except (LLMProviderNotConfigured, LLMProviderError, ValidationError, ValueError) as exc:
        logging.warning(
            "[section_regenerator] LLM failed (%s: %s) - using fallback.",
            type(exc).__name__,
            exc,
        )
        return _fallback_text(spec, section_id, current_text, instruction)


def extract_section_block(html_content: str, section_id: str) -> str | None:
    """Return the HTML block between editable section markers."""
    safe_id = re.escape(section_id)
    block_re = re.compile(
        rf"<!-- §{safe_id}§ -->(.*?)<!-- §/{safe_id}§ -->",
        re.DOTALL,
    )
    match = block_re.search(html_content)
    return match.group(1) if match else None


def _user_prompt(
    *,
    spec: InfographicSpec | None,
    section_id: str,
    current_text: str,
    instruction: str | None,
) -> str:
    body = {
        "section_id": section_id,
        "instruction": instruction,
        "current_text": current_text,
        "spec": spec.model_dump(mode="json", exclude_none=True) if spec else None,
    }
    return json.dumps(body, ensure_ascii=True)


def _html_to_text(html_block: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html_block)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _clean_text(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        raise ValueError("Regenerated text is empty.")
    return cleaned


def _fallback_text(
    spec: InfographicSpec | None,
    section_id: str,
    current_text: str,
    instruction: str | None,
) -> str:
    topic = spec.topic if spec else section_id.replace("-", " ")
    if instruction:
        return f"{current_text or topic}: {instruction}"
    return f"Explain this part of {topic} clearly with one simple classroom example."
