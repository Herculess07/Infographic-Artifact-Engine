"""Shared LLM provider contract used by planners and future agents."""

from __future__ import annotations

import json
from typing import Any, Protocol


class LLMProviderError(RuntimeError):
    """Raised when an LLM provider call fails."""


class LLMProviderNotConfigured(LLMProviderError):
    """Raised when selected provider is missing required config."""


class LLMProvider(Protocol):
    """Common contract for Gemini, OpenAI, and future providers."""

    def generate_text(self, *, system_prompt: str, user_prompt: str) -> str:
        """Return plain model text."""

    def generate_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        """Return one JSON object parsed into a dict."""


def parse_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object even if a provider wraps it in extra text."""
    text = raw_text.strip()
    if not text:
        raise LLMProviderError("Model returned empty text, expected JSON object.")

    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise LLMProviderError(f"Model did not return JSON object: {text}") from None
        value = json.loads(text[start : end + 1])

    if not isinstance(value, dict):
        raise LLMProviderError("Model JSON response must be an object.")
    return value

