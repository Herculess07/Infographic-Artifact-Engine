"""OpenAI and OpenAI-compatible implementation of LLMProvider."""

from __future__ import annotations

import time
from urllib.parse import urlparse
from typing import Any

from app.core.logger import B, DIM, GR, MA, R, YE, div, indent, log, pjson
from app.services.llm.provider import LLMProviderError, parse_json_object


class OpenAIProvider:
    def __init__(self, *, api_key: str, model: str, base_url: str | None = None) -> None:
        if not api_key:
            raise LLMProviderError("OPENAI_API_KEY or LLM_API_KEY is required.")
        self._api_key = api_key
        self._model = model
        self._base_url = base_url or None

    def generate_text(self, *, system_prompt: str, user_prompt: str) -> str:
        return self._chat_completion(system_prompt=system_prompt, user_prompt=user_prompt)

    def generate_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        # Anthropic's OpenAI-compatible endpoint rejects `response_format={"type": "json_object"}`.
        # Keep structured output for OpenAI-compatible providers that support it, but fall back to
        # prompt-based JSON parsing for Anthropic-compatible endpoints.
        response_format = None if self._is_anthropic_compat() else {"type": "json_object"}
        message = self._chat_completion(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_format=response_format,
        )
        return parse_json_object(message)

    def _chat_completion(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_format: dict[str, str] | None = None,
    ) -> str:
        # ── Log outgoing request ──────────────────────────────────────────
        log.info(
            "\n%s\n%s  model : %s%s%s\n%s  user  : %s%.120s%s%s",
            div(f"LLM → {self._model}", col=MA),
            DIM, MA + B, self._model, R,
            DIM, R, user_prompt, "…" if len(user_prompt) > 120 else "", R,
        )

        try:
            from openai import OpenAI

            client = OpenAI(api_key=self._api_key, base_url=self._base_url)
            request_kwargs: dict[str, Any] = {
                "model": self._model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user",   "content": user_prompt},
                ],
            }
            if response_format is not None:
                request_kwargs["response_format"] = response_format

            t0 = time.perf_counter()
            response = client.chat.completions.create(**request_kwargs)
            elapsed = time.perf_counter() - t0

        except Exception as exc:
            log.error("%s LLM call failed: %s", div("LLM ✕", col="\033[31m"), exc)
            raise LLMProviderError(f"OpenAI text generation failed: {exc}") from exc

        message = response.choices[0].message.content
        if not message:
            raise LLMProviderError("OpenAI returned no text.")

        # ── Log raw response ───────────────────────────────────────────────
        tokens_in  = getattr(response.usage, "prompt_tokens", "?")
        tokens_out = getattr(response.usage, "completion_tokens", "?")
        log.info(
            "\n%s\n%s  time   : %s%.0fms%s\n%s  tokens : %s%s in / %s out%s\n%s  body   :\n%s",
            div(f"LLM ← {self._model}", col=GR),
            DIM, GR + B, elapsed * 1000, R,
            DIM, GR, tokens_in, tokens_out, R,
            DIM, indent(message[:1200] + ("…" if len(message) > 1200 else ""), 4),
        )

        return message

    def _is_anthropic_compat(self) -> bool:
        if not self._base_url:
            return False

        host = urlparse(self._base_url).netloc.lower()
        return "anthropic.com" in host
