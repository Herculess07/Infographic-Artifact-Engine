"""Quality-driven spec revision for render retries."""

from __future__ import annotations

from app.models.infographic import InfographicSpec, QualityResult, VisualStyle


def revise_spec_from_quality(
    spec: InfographicSpec,
    quality: QualityResult,
) -> InfographicSpec:
    """Return a revised spec that responds to quality issues before retrying."""
    density = _revised_density(spec.visual_style.density, quality.issues)
    visual_style = spec.visual_style
    if density != spec.visual_style.density:
        visual_style = spec.visual_style.model_copy(update={"density": density})

    retry_instructions = _build_retry_instructions(quality)
    additional_instructions = _merge_instructions(
        spec.additional_instructions,
        retry_instructions,
    )

    return spec.model_copy(
        update={
            "visual_style": visual_style,
            "additional_instructions": additional_instructions,
            "prompt_template_id": "quality_retry_v1",
        },
    )


def _revised_density(current: str, issues: list[str]) -> str:
    lower = " ".join(issues).lower()
    if "too dense" in lower:
        return "low" if current == "medium" else "medium"
    if "too sparse" in lower:
        return "high" if current == "medium" else "medium"
    return current


def _build_retry_instructions(quality: QualityResult) -> str:
    issues = "; ".join(quality.issues) if quality.issues else "Quality score was below threshold."
    return (
        "QUALITY RETRY: The previous render failed quality checks. "
        f"Fix these issues: {issues}. "
        "Preserve every key node exactly, keep classroom vocabulary clear, "
        "include valid HTML structure, image alt text when images exist, and font sizes >= 11px."
    )


def _merge_instructions(existing: str | None, retry: str) -> str:
    if not existing:
        return retry
    if retry in existing:
        return existing
    return f"{existing}\n\n{retry}"
