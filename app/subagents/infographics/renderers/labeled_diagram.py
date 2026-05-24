"""Labeled Diagram renderer.

render_path = image_gen | infographic_type = labeled_diagram

Pipeline:
  1. Build a DALL-E prompt from the spec
  2. Call the image generation API → base64 PNG
  3. Embed image as data-URI in self-contained HTML
  4. Overlay HTML label pills positioned radially around the image
  5. Section markers added to each label for PATCH endpoint

The image has NO text baked in — labels stay as editable HTML overlays.

Fallback: if image generation fails or is not configured,
renders a placeholder frame with the labels still positioned correctly.
"""

from __future__ import annotations

import html
import math

from app.core.logger import log
from app.models.infographic import InfographicSpec
from app.services.image.factory import select_image_provider
from app.services.image.provider import ImageProviderError, ImageProviderNotConfigured
from app.subagents.infographics.renderers.base import (
    OUTPUT_DIR,
    BaseRenderer,
    ensure_output_dir,
    resolve_palette,
)
from app.subagents.infographics.renderers.image_prompt import build_image_prompt

_MAX_LABELS: dict[str, int] = {"low": 4, "medium": 6, "high": 10}
# gpt-image-1 landscape size
_IMG_SIZE = "1536x1024"

# Canvas size in the HTML (CSS pixels)
_CANVAS_W, _CANVAS_H = 700, 467  # maintains 3:2 aspect ratio


def _e(text: str) -> str:
    return html.escape(str(text))


def _label_positions(n: int) -> list[tuple[float, float]]:
    """Return (left%, top%) positions for n labels arranged around the image border.

    Labels are placed in a ring around the image perimeter so they
    never overlap the centre of the diagram.
    """
    positions: list[tuple[float, float]] = []
    for i in range(n):
        # Start from top-right, go clockwise, avoid corners
        angle = math.radians(-60 + (300 * i / max(n - 1, 1)))
        # Map to a border ring: x in [5, 95], y in [5, 90]
        raw_x = 50 + 48 * math.cos(angle)
        raw_y = 50 + 42 * math.sin(angle)
        # Clamp to keep labels inside the container
        x = max(4.0, min(88.0, raw_x))
        y = max(3.0, min(85.0, raw_y))
        positions.append((round(x, 1), round(y, 1)))
    return positions


class LabeledDiagramRenderer(BaseRenderer):
    """AI-generated illustration + HTML label overlay as self-contained HTML."""

    def render(self, spec: InfographicSpec, job_id: str) -> str:
        ensure_output_dir()
        out_path = OUTPUT_DIR / f"{job_id}.html"
        out_path.write_text(self._build_html(spec, job_id), encoding="utf-8")
        return str(out_path.resolve())

    def _build_html(self, spec: InfographicSpec, job_id: str) -> str:
        p = resolve_palette(
            spec.visual_style.color_palette,
            subject_family=spec.subject_family,
            infographic_type=spec.infographic_type,
            seed=0,
        )
        labels = self._labels(spec)

        # ── Generate image (or fall back to placeholder) ────────────────────
        img_b64: str | None = None
        img_error: str | None = None
        try:
            provider = select_image_provider(spec)
            prompt = build_image_prompt(spec)
            img_b64 = provider.generate_image_b64(prompt=prompt, size=_IMG_SIZE)
            log.info("[labeled_diagram] Image generated for job=%s  labels=%d", job_id, len(labels))
        except (ImageProviderNotConfigured, ImageProviderError) as exc:
            img_error = str(exc)
            log.warning("[labeled_diagram] Image gen failed (%s) — using placeholder.", exc)

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{_e(spec.title)}</title>
  <style>{self._css(p)}</style>
</head>
<body>
  <div class="wrap">
    {self._header(spec)}
    <section class="diagram-section" aria-label="Labeled diagram">
      <div class="diagram-frame" style="width:{_CANVAS_W}px;height:{_CANVAS_H}px;">
        {self._image_el(img_b64, img_error, spec)}
        {self._label_overlay(labels)}
      </div>
      {f'<p class="img-warn">⚠ Image generation unavailable: {_e(img_error)}</p>' if img_error else ""}
    </section>
    <footer class="footer">
      <span>CosmicQ Artifact Engine</span>
      <span aria-hidden="true">·</span>
      <span>Job {_e(job_id)}</span>
    </footer>
  </div>
</body>
</html>"""

    def _image_el(self, b64: str | None, error: str | None, spec: InfographicSpec) -> str:
        if b64:
            return (
                f'<img class="diagram-img" '
                f'src="data:image/png;base64,{b64}" '
                f'alt="{_e(spec.title)} diagram" />'
            )
        # Placeholder when image gen is not available
        return (
            f'<div class="diagram-placeholder">'
            f'<span class="placeholder-icon">🖼</span>'
            f'<p>{_e(spec.title)}</p>'
            f'</div>'
        )

    def _label_overlay(self, labels: list[str]) -> str:
        """Render each label as an absolutely positioned pill with a connector dot."""
        if not labels:
            return ""
        positions = _label_positions(len(labels))
        parts: list[str] = []
        for i, (label, (left, top)) in enumerate(zip(labels, positions)):
            sid = f"label-{i + 1}"
            parts.append(
                f'<!-- §{sid}§ -->'
                f'<div class="label-pill" data-section-id="{sid}" data-editable="true" '
                f'style="left:{left}%;top:{top}%;">'
                f'<span class="label-dot"></span>'
                f'<p>{_e(label)}</p>'
                f'</div>'
                f'<!-- §/{sid}§ -->'
            )
        return "\n".join(parts)

    def _header(self, spec: InfographicSpec) -> str:
        parts = [s for s in [spec.class_level, spec.subject, spec.chapter] if s]
        sub = f'<p class="subtitle">{_e(" · ".join(parts))}</p>' if parts else ""
        badge = spec.infographic_type.replace("_", " ").title()
        return f"""<header class="header">
      <span class="type-badge">{_e(badge)}</span>
      <h1>{_e(spec.title)}</h1>
      {sub}
    </header>"""

    def _labels(self, spec: InfographicSpec) -> list[str]:
        limit = _MAX_LABELS.get(spec.visual_style.density, 6)
        return spec.content_scaffold.key_nodes[:limit]

    def _css(self, p: dict[str, str]) -> str:
        return f"""
    :root {{
      --primary:      {p['primary']};
      --node-bg:      {p['node_bg']};
      --node-border:  {p['node_border']};
      --bg:           {p['bg']};
      --title:        {p['title']};
      --text:         {p['text']};
      --fact-bg:      {p['fact_bg']};
      --fact-border:  {p['fact_border']};
      --badge-shadow: {p['badge_shadow']};
    }}
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
      background: var(--bg); color: var(--text);
      min-height: 100vh; padding: 40px 20px 60px; line-height: 1.5;
    }}
    .wrap {{ max-width: 760px; margin: 0 auto; }}

    /* Header */
    .header {{ text-align: center; margin-bottom: 36px; }}
    .type-badge {{
      display: inline-block; background: var(--primary); color: #fff;
      font-size: 12px; font-weight: 700; letter-spacing: 1.5px;
      text-transform: uppercase; padding: 5px 14px; border-radius: 100px; margin-bottom: 14px;
    }}
    .header h1 {{
      font-size: clamp(22px, 5vw, 34px); font-weight: 800;
      color: var(--title); line-height: 1.2; margin-bottom: 8px;
    }}
    .subtitle {{ font-size: 13px; color: var(--text); opacity: 0.6; font-weight: 500; }}

    /* Diagram frame */
    .diagram-section {{ display: flex; flex-direction: column; align-items: center; }}
    .diagram-frame {{
      position: relative; border-radius: 20px; overflow: visible;
      box-shadow: 0 8px 32px rgba(0,0,0,0.14);
      max-width: 100%;
    }}
    .diagram-img {{
      width: 100%; height: 100%; object-fit: cover;
      border-radius: 20px; display: block;
    }}
    .diagram-placeholder {{
      width: 100%; height: 100%;
      background: var(--node-bg); border: 2px dashed var(--node-border);
      border-radius: 20px;
      display: flex; flex-direction: column;
      align-items: center; justify-content: center; gap: 12px;
    }}
    .placeholder-icon {{ font-size: 52px; opacity: .3; }}
    .diagram-placeholder p {{
      font-size: 16px; font-weight: 600; color: var(--title); opacity: .4;
    }}

    /* Label pills */
    .label-pill {{
      position: absolute;
      background: var(--primary);
      color: #fff;
      padding: 5px 12px 5px 24px;
      border-radius: 100px;
      font-size: 12px; font-weight: 700;
      white-space: nowrap;
      transform: translate(-50%, -50%);
      box-shadow: 0 4px 14px rgba(0,0,0,0.22);
      cursor: default;
      transition: transform .15s ease, box-shadow .15s ease;
      max-width: 160px; white-space: normal; text-align: left;
      z-index: 10;
    }}
    .label-pill:hover {{
      transform: translate(-50%, -50%) scale(1.06);
      box-shadow: 0 6px 20px rgba(0,0,0,0.3);
    }}
    .label-dot {{
      position: absolute; left: 8px; top: 50%;
      transform: translateY(-50%);
      width: 10px; height: 10px;
      background: rgba(255,255,255,0.8); border-radius: 50%;
    }}
    .label-pill p {{
      font-size: 12px; font-weight: 700; color: #fff; line-height: 1.3;
    }}

    /* Image warning */
    .img-warn {{
      margin-top: 10px; font-size: 12px; color: #e67e22;
      text-align: center; max-width: 600px;
    }}

    .footer {{ margin-top: 52px; text-align: center; font-size: 11px; color: var(--text); opacity: .3; display: flex; justify-content: center; gap: 8px; }}

    @media (max-width: 740px) {{
      .diagram-frame {{ width: 100% !important; height: auto !important; aspect-ratio: 16/9; }}
      .label-pill {{ font-size: 11px; padding: 4px 10px 4px 20px; }}
    }}
"""
