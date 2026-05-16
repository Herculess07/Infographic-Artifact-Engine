"""OpenAI and OpenAI-compatible implementation of LLMProvider."""

from __future__ import annotations

from typing import Any

from app.services.llm.provider import LLMProviderError, parse_json_object


class OpenAIProvider:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str | None = None,
    ) -> None:
        if not api_key:
            raise LLMProviderError("OPENAI_API_KEY or LLM_API_KEY is required.")
        self._api_key = api_key
        self._model = model
        self._base_url = base_url or None

    def generate_text(self, *, system_prompt: str, user_prompt: str) -> str:
        message = self._chat_completion(system_prompt=system_prompt, user_prompt=user_prompt)
        return message

    def generate_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        message = self._chat_completion(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_format={"type": "json_object"},
        )
        return parse_json_object(message)

    def _chat_completion(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_format: dict[str, str] | None = None,
    ) -> str:
        try:
            from openai import OpenAI

            client = OpenAI(api_key=self._api_key, base_url=self._base_url)
            request_kwargs: dict[str, Any] = {
                "model": self._model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            if response_format is not None:
                request_kwargs["response_format"] = response_format

            response = client.chat.completions.create(**request_kwargs)
        except Exception as exc:  # noqa: BLE001
            raise LLMProviderError(f"OpenAI text generation failed: {exc}") from exc

        message = response.choices[0].message.content
        if not message:
            raise LLMProviderError("OpenAI returned no text.")
        return message
