"""Gemini image generation provider.

Supports both native Gemini image models and Imagen models via google-genai.

Native Gemini image models use generateContent.
Imagen models use generateImages.
Returns base64-encoded PNG.
"""

from __future__ import annotations

import base64
import binascii
import time

from app.core.logger import GR, MA, R, DIM, div, log
from app.services.image.provider import ImageProviderError


# Map our size strings to Gemini/Imagen aspect ratios.
_SIZE_TO_RATIO: dict[str, str] = {
    "1024x1024": "1:1",
    "1536x1024": "16:9",
    "1024x1536": "9:16",
    "1344x768":  "16:9",
    "768x1344":  "9:16",
    "1280x720":  "16:9",
}


class GeminiImageProvider:
    """Google image generation via the google-genai SDK."""

    def __init__(self, *, api_key: str, model: str = "gemini-2.5-flash-image") -> None:
        if not api_key:
            raise ImageProviderError("GEMINI_API_KEY is required for image generation.")
        self._api_key = api_key
        self._model = model

    def generate_image_b64(self, *, prompt: str, size: str = "1536x1024") -> str:
        """Return base64-encoded PNG for *prompt*.

        Gemini and Imagen image models accept aspect ratios instead of exact
        pixel sizes, so we map common size strings to the nearest ratio.
        """
        aspect_ratio = _SIZE_TO_RATIO.get(size, "16:9")

        log.info(
            "\n%s\n%s  model  : %s%s%s\n%s  ratio  : %s (from size=%s)\n%s  prompt : %s%.150s%s%s",
            div(f"ImageGen → {self._model}", col=MA),
            DIM, MA, self._model, R,
            DIM, aspect_ratio, size,
            DIM, R, prompt, "…" if len(prompt) > 150 else "", R,
        )

        try:
            from google import genai
            from google.genai import types as gtypes

            client = genai.Client(api_key=self._api_key)
            t0 = time.perf_counter()

            if self._uses_imagen_api():
                img_bytes = self._generate_imagen_bytes(
                    client=client,
                    gtypes=gtypes,
                    prompt=prompt,
                    aspect_ratio=aspect_ratio,
                )
            else:
                img_bytes = self._generate_gemini_bytes(
                    client=client,
                    gtypes=gtypes,
                    prompt=prompt,
                    aspect_ratio=aspect_ratio,
                )
            elapsed = time.perf_counter() - t0

            b64 = base64.b64encode(img_bytes).decode()

        except ImageProviderError:
            raise
        except Exception as exc:
            raise ImageProviderError(f"Gemini image generation failed: {exc}") from exc

        log.info(
            "\n%s\n%s  time   : %s%.0fms%s\n%s  bytes  : ~%d",
            div(f"ImageGen ← {self._model}", col=GR),
            DIM, GR, elapsed * 1000, R,
            DIM, len(img_bytes),
        )
        return b64

    def _uses_imagen_api(self) -> bool:
        return self._model.startswith("imagen-")

    def _generate_imagen_bytes(
        self,
        *,
        client: object,
        gtypes: object,
        prompt: str,
        aspect_ratio: str,
    ) -> bytes:
        response = client.models.generate_images(
            model=self._model,
            prompt=prompt,
            config=gtypes.GenerateImagesConfig(
                number_of_images=1,
                aspect_ratio=aspect_ratio,
                output_mime_type="image/png",
            ),
        )

        if not response.generated_images:
            raise ImageProviderError("Gemini Imagen returned no images.")

        return response.generated_images[0].image.image_bytes

    def _generate_gemini_bytes(
        self,
        *,
        client: object,
        gtypes: object,
        prompt: str,
        aspect_ratio: str,
    ) -> bytes:
        response = client.models.generate_content(
            model=self._model,
            contents=[prompt],
            config=gtypes.GenerateContentConfig(
                response_modalities=[gtypes.Modality.IMAGE],
                image_config=gtypes.ImageConfig(aspect_ratio=aspect_ratio),
            ),
        )

        text_parts: list[str] = []
        for part in getattr(response, "parts", None) or []:
            inline_data = getattr(part, "inline_data", None)
            data = getattr(inline_data, "data", None)
            if data:
                return self._inline_data_to_bytes(data)

            text = getattr(part, "text", None)
            if text:
                text_parts.append(str(text))

        suffix = f" Text returned: {' '.join(text_parts)[:180]}" if text_parts else ""
        raise ImageProviderError(f"Gemini returned no image parts.{suffix}")

    @staticmethod
    def _inline_data_to_bytes(data: bytes | str) -> bytes:
        if isinstance(data, bytes):
            return data

        try:
            return base64.b64decode(data, validate=True)
        except binascii.Error:
            return data.encode()
