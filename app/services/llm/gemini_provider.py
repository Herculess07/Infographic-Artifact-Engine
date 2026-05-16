"""Gemini implementation of the shared LLMProvider contract."""

from __future__ import annotations

from typing import Any

from app.services.llm.provider import LLMProviderError, parse_json_object


class GeminiProvider:
    def __init__(self, *, api_key: str, model: str) -> None:
        if not api_key:
            raise LLMProviderError("GEMINI_API_KEY or LLM_API_KEY is required.")
        self._api_key = api_key
        self._model = model

    def generate_text(self, *, system_prompt: str, user_prompt: str) -> str:
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=self._api_key)
            response = client.models.generate_content(
                model=self._model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                ),
            )
        except Exception as exc:  # noqa: BLE001
            raise LLMProviderError(f"Gemini text generation failed: {exc}") from exc

        text = getattr(response, "text", None)
        if not text:
            raise LLMProviderError("Gemini returned no text.")
        return str(text)

    def generate_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=self._api_key)
            response = client.models.generate_content(
                model=self._model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    response_mime_type="application/json",
                ),
            )
        except Exception as exc:  # noqa: BLE001
            raise LLMProviderError(f"Gemini JSON generation failed: {exc}") from exc

        text = getattr(response, "text", None)
        if not text:
            raise LLMProviderError("Gemini returned no JSON text.")
        return parse_json_object(str(text))

