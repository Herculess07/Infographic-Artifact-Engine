"""Factory for selecting the configured LLM provider."""

from __future__ import annotations

import os

from app.services.llm.gemini_provider import GeminiProvider
from app.services.llm.openai_provider import OpenAIProvider
from app.services.llm.provider import LLMProvider, LLMProviderNotConfigured

ANTHROPIC_OPENAI_BASE_URL = "https://api.anthropic.com/v1/"


def get_llm_provider() -> LLMProvider:
    """Create the configured provider.

    Environment:
    - LLM_PROVIDER=gemini | openai | anthropic
    - GEMINI_API_KEY / GEMINI_MODEL
    - OPENAI_API_KEY / OPENAI_MODEL / OPENAI_BASE_URL
    - ANTHROPIC_API_KEY / ANTHROPIC_MODEL / ANTHROPIC_BASE_URL
    """
    provider = os.getenv("LLM_PROVIDER", "openai").strip().lower()

    if provider == "gemini":
        api_key = os.getenv("GEMINI_API_KEY", "")
        model = os.getenv("GEMINI_MODEL", "gemini-3-flash")
        if not api_key:
            raise LLMProviderNotConfigured("Missing GEMINI_API_KEY.")
        return GeminiProvider(api_key=api_key, model=model)

    if provider == "anthropic":
        api_key = os.getenv("ANTHROPIC_API_KEY", "")
        model = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6")
        base_url = os.getenv("ANTHROPIC_BASE_URL") or ANTHROPIC_OPENAI_BASE_URL
        if not api_key:
            raise LLMProviderNotConfigured("Missing ANTHROPIC_API_KEY.")
        return OpenAIProvider(api_key=api_key, model=model, base_url=base_url)

    if provider == "openai":
        api_key = os.getenv("OPENAI_API_KEY", "")
        model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        base_url = os.getenv("OPENAI_BASE_URL")
        if not api_key:
            raise LLMProviderNotConfigured("Missing OPENAI_API_KEY.")
        return OpenAIProvider(api_key=api_key, model=model, base_url=base_url)

    raise LLMProviderNotConfigured(
        f"Unsupported LLM_PROVIDER={provider!r}. Use 'gemini', 'openai', or 'anthropic'."
    )
