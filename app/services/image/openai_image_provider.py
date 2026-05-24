"""OpenAI image generation provider.

Uses the same OPENAI_API_KEY as the LLM provider.
Model: gpt-image-1 (current), gpt-image-1-mini (fast/cheap), gpt-image-2 (best quality).
Returns base64-encoded PNG — no temp files, no download URLs where possible.
"""

from __future__ import annotations

import time

from app.core.logger import GR, MA, R, DIM, div, log
from app.services.image.provider import ImageProviderError


class OpenAIImageProvider:
    """gpt-image series image generation via the OpenAI Python SDK."""

    def __init__(self, *, api_key: str, model: str = "gpt-image-1") -> None:
        if not api_key:
            raise ImageProviderError("OPENAI_API_KEY is required for image generation.")
        self._api_key = api_key
        self._model = model

    def generate_image_b64(self, *, prompt: str, size: str = "1024x1024") -> str:
        """Return base64-encoded PNG for *prompt*.

        gpt-image-1 supported sizes: 1024x1024, 1536x1024, 1024x1536, auto.
        gpt-image-1-mini: 1024x1024 only.
        """
        log.info(
            "\n%s\n%s  model  : %s%s%s\n%s  size   : %s\n%s  prompt : %s%.150s%s%s",
            div(f"ImageGen → {self._model}", col=MA),
            DIM, MA, self._model, R,
            DIM, size,
            DIM, R, prompt, "…" if len(prompt) > 150 else "", R,
        )

        try:
            import base64
            import urllib.request

            from openai import OpenAI

            client = OpenAI(api_key=self._api_key)
            t0 = time.perf_counter()

            # gpt-image-1 returns b64_json natively without response_format.
            # Do NOT pass response_format= — newer models reject unknown params.
            response = client.images.generate(
                model=self._model,
                prompt=prompt,
                n=1,
                size=size,  # type: ignore[arg-type]
            )
            data = response.data[0]

            if data.b64_json:
                b64: str = data.b64_json
            elif data.url:
                # Older or different model returned a URL — download and convert
                with urllib.request.urlopen(data.url) as http_resp:  # noqa: S310
                    b64 = base64.b64encode(http_resp.read()).decode()
            else:
                raise ImageProviderError("Image API returned neither b64_json nor a URL.")

            elapsed = time.perf_counter() - t0

        except ImageProviderError:
            raise
        except Exception as exc:
            raise ImageProviderError(f"Image generation failed: {exc}") from exc

        log.info(
            "\n%s\n%s  time   : %s%.0fms%s\n%s  bytes  : ~%d",
            div(f"ImageGen ← {self._model}", col=GR),
            DIM, GR, elapsed * 1000, R,
            DIM, len(b64) * 3 // 4,  # approximate decoded byte size
        )

        return b64
