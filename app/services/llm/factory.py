"""Factory for selecting the configured LLM provider."""

from __future__ import annotations

import os

from app.services.llm.gemini_provider import GeminiProvider
from app.services.llm.openai_provider import OpenAIProvider
from app.services.llm.provider import LLMProvider, LLMProviderNotConfigured


def get_llm_provider() -> LLMProvider:
    """Create the configured provider.

    Environment:
    - LLM_PROVIDER=gemini | openai
    - LLM_MODEL=...
    - GEMINI_API_KEY or OPENAI_API_KEY or LLM_API_KEY
    - OPENAI_BASE_URL for OpenAI-compatible providers
    """
    provider = os.getenv("LLM_PROVIDER", "openai").strip().lower()

    if provider == "gemini":
        api_key = os.getenv("GEMINI_API_KEY") or os.getenv("LLM_API_KEY", "")
        model = os.getenv("LLM_MODEL", "gemini-3-flash")
        if not api_key:
            raise LLMProviderNotConfigured("Missing GEMINI_API_KEY or LLM_API_KEY.")
        return GeminiProvider(api_key=api_key, model=model)

    if provider == "openai":
        api_key = os.getenv("OPENAI_API_KEY") or os.getenv("LLM_API_KEY", "")
        model = os.getenv("LLM_MODEL", "gpt-4o-mini")
        base_url = os.getenv("OPENAI_BASE_URL") or os.getenv("LLM_BASE_URL")
        if not api_key:
            raise LLMProviderNotConfigured("Missing OPENAI_API_KEY or LLM_API_KEY.")
        return OpenAIProvider(api_key=api_key, model=model, base_url=base_url)

    raise LLMProviderNotConfigured(
        f"Unsupported LLM_PROVIDER={provider!r}. Use 'gemini' or 'openai'."
    )
