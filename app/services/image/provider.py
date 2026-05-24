"""Image generation provider contract and shared errors."""

from __future__ import annotations

from typing import Protocol


class ImageProviderError(RuntimeError):
    """Raised when an image generation call fails."""


class ImageProviderNotConfigured(ImageProviderError):
    """Raised when the image provider is missing required config."""


class ImageProvider(Protocol):
    """Common contract for DALL-E, Stability, Flux, and future providers."""

    def generate_image_b64(self, *, prompt: str, size: str = "1024x1024") -> str:
        """Generate an image and return it as a base64-encoded PNG string.

        Args:
            prompt: The image generation prompt.
            size:   WxH string — provider-specific values apply.

        Returns:
            Base64-encoded PNG (no data-URI prefix).

        Raises:
            ImageProviderError: if the generation fails.
        """
        ...
