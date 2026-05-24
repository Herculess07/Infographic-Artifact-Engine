"""Builds image generation prompts from an InfographicSpec.

The labeled diagram renderer needs a clean, educational illustration prompt
that tells DALL-E exactly what to draw — without text overlaid by the AI
(we overlay labels ourselves in HTML).
"""

from __future__ import annotations

from app.models.infographic import InfographicSpec


# Style directive appended to every prompt to get clean, label-free illustrations
_STYLE_SUFFIX = (
    "Flat vector illustration style. Clean white background. "
    "No text, labels, annotations, callouts, speech bubbles, captions, signs, "
    "letters, words, or typography in the image. "
    "Educational diagram quality. High detail, vibrant colours."
)


def build_image_prompt(spec: InfographicSpec) -> str:
    """Return a DALL-E prompt for the labeled diagram illustration.

    Strategy:
      - Start with the topic + subject context
      - Add key_nodes as visual elements to include
      - Add style directive to ensure no AI-generated labels
    """
    # Context line
    ctx_parts = [spec.topic]
    if spec.subject:
        ctx_parts.append(f"({spec.subject})")
    if spec.class_level:
        ctx_parts.append(f"for {spec.class_level} students")
    context = " ".join(ctx_parts)

    # Visual elements line — ask DALL-E to include each node region
    nodes = spec.content_scaffold.key_nodes[:8]  # cap at 8 to stay within prompt length
    if nodes:
        elements_line = "The illustration should clearly show: " + ", ".join(nodes) + "."
    else:
        elements_line = ""

    # Additional instructions from the planner
    extra = spec.additional_instructions or ""

    parts = [
        f"Educational labeled diagram of {context}.",
        elements_line,
        extra,
        _STYLE_SUFFIX,
    ]

    return " ".join(p for p in parts if p).strip()
