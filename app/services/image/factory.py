"""Image provider factory with smart model routing.

Model roles (per ROADMAP.md §6 — adapted to available providers):

  openai / gpt-image-1
    → Photorealistic, medical anatomy, detailed scientific diagrams.
    → When the spec needs precise composition with fine detail.
    → Equivalent to ROADMAP's "DALL-E 3 / photorealistic" slot.

  gemini / gemini-3.1-flash-image-preview or imagen-*
    → Educational illustrations, warm character visuals, general diagrams.
    → Clean illustration style — best for Indian K-12 classroom aesthetic.
    → Equivalent to ROADMAP's "Flux 1.1 Pro / illustrated_characters" slot.

Routing is automatic via select_image_provider(spec).
Override with env vars:
  IMAGE_PROVIDER=openai|gemini|auto   (default: auto)
  IMAGE_MODEL_OPENAI=<model-name>     (OpenAI image model)
  IMAGE_MODEL_GEMINI=<model-name>     (Gemini or Imagen image model)
  IMAGE_MODEL=<model-name>            (generic fallback when it matches provider)
  OPENAI_API_KEY                      (for openai provider)
  GEMINI_API_KEY                      (for gemini provider)
"""

from __future__ import annotations

import os

from app.services.image.gemini_image_provider import GeminiImageProvider
from app.services.image.openai_image_provider import OpenAIImageProvider
from app.services.image.provider import ImageProvider, ImageProviderNotConfigured

# Subjects/palettes that suggest photorealistic medical or anatomy style
_MEDICAL_SUBJECTS = {"biology", "anatomy", "medical", "health", "science"}
_MEDICAL_PALETTES = {"medical", "science_green", "clean medical", "red-blue medical",
                     "medical red and blue", "clean medical blue"}


def select_image_provider(spec: "InfographicSpec | None" = None) -> ImageProvider:  # type: ignore[name-defined]
    """Pick the best image provider for this spec.

    Routing logic (mirrors ROADMAP §6 model selection):

      auto mode:
        anatomy/medical subject or palette   → OpenAI gpt-image-1
          (photorealistic, reliable composition for precise diagrams)
        educational/illustrated/default      → Gemini image generation
          (warm, classroom-friendly illustration style)

      manual override:
        IMAGE_PROVIDER=openai  → always OpenAI
        IMAGE_PROVIDER=gemini  → always Gemini
    """
    override = os.getenv("IMAGE_PROVIDER", "auto").strip().lower()

    if override == "openai":
        return _make_openai()

    if override == "gemini":
        return _make_gemini()

    # Auto routing
    if spec is not None and _is_medical_or_photorealistic(spec):
        try:
            return _make_openai()
        except ImageProviderNotConfigured:
            pass  # fall through to gemini if openai key missing

    # Default: Gemini image generation (educational illustration style)
    try:
        return _make_gemini()
    except ImageProviderNotConfigured:
        pass

    # Final fallback: try openai anyway
    return _make_openai()


def get_image_provider() -> ImageProvider:
    """Return the configured image provider without spec context.

    Use select_image_provider(spec) when you have a spec — it routes smarter.
    """
    return select_image_provider(spec=None)


# ── Provider constructors ───────────────────────────────────────────────────

def _make_openai() -> OpenAIImageProvider:
    api_key = os.getenv("OPENAI_API_KEY") or os.getenv("LLM_API_KEY", "")
    model = _image_model_for_provider("openai", "gpt-image-1")
    if not api_key:
        raise ImageProviderNotConfigured(
            "Missing OPENAI_API_KEY for OpenAI image generation. "
            "Set OPENAI_API_KEY in .env.local or set IMAGE_PROVIDER=gemini."
        )
    return OpenAIImageProvider(api_key=api_key, model=model)


def _make_gemini() -> GeminiImageProvider:
    api_key = (
        os.getenv("GEMINI_API_KEY")
        or os.getenv("GOOGLE_API_KEY")
        or os.getenv("GOOGLE_GEMINI_API_KEY")
        or ""
    )
    model = _image_model_for_provider("gemini", "gemini-3.1-flash-image-preview")
    if not api_key:
        raise ImageProviderNotConfigured(
            "Missing GEMINI_API_KEY (or GOOGLE_API_KEY) for Gemini image generation. "
            "Add GEMINI_API_KEY=<your-key> to .env.local, or set IMAGE_PROVIDER=openai."
        )
    return GeminiImageProvider(api_key=api_key, model=model)


def _image_model_for_provider(provider: str, default: str) -> str:
    specific = os.getenv(f"IMAGE_MODEL_{provider.upper()}", "").strip()
    if specific:
        return specific

    generic = os.getenv("IMAGE_MODEL", "").strip()
    if not generic:
        return default

    if provider == "openai" and _looks_like_google_image_model(generic):
        return default
    if provider == "gemini" and _looks_like_openai_image_model(generic):
        return default

    return generic


def _looks_like_google_image_model(model: str) -> bool:
    return model.lower().startswith(("gemini-", "imagen-"))


def _looks_like_openai_image_model(model: str) -> bool:
    return model.lower().startswith(("gpt-image", "dall-e"))


def _is_medical_or_photorealistic(spec: object) -> bool:
    """Detect specs that need photorealistic rendering → route to OpenAI."""
    try:
        subject = (getattr(spec, "subject", "") or "").lower()
        palette = (getattr(spec, "visual_style", None) and
                   getattr(spec.visual_style, "color_palette", "")) or ""  # type: ignore[union-attr]
        palette = palette.lower()
        ai = (getattr(spec, "additional_instructions", "") or "").lower()

        if any(s in subject for s in _MEDICAL_SUBJECTS):
            return True
        if any(p in palette for p in _MEDICAL_PALETTES):
            return True
        if "medical" in ai or "anatomical" in ai or "photorealistic" in ai:
            return True
    except Exception:
        pass
    return False
