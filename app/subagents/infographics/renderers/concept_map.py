"""Concept Map renderer.

render_path = code_path | infographic_type = concept_map
Renders a hierarchical/radial tree using SVG. 
Central topic in the middle, key nodes branching out.
Self-contained HTML/SVG, no LLM calls.
"""

from __future__ import annotations

import html
import math

from app.models.infographic import InfographicSpec
from app.subagents.infographics.renderers.base import (
    OUTPUT_DIR,
    BaseRenderer,
    ensure_output_dir,
    resolve_palette,
)

_MAX_NODES: dict[str, int] = {"low": 4, "medium": 6, "high": 10}
_MAX_FACTS: dict[str, int] = {"low": 3, "medium": 5, "high": 999}


def _e(text: str) -> str:
    return html.escape(str(text))


class ConceptMapRenderer(BaseRenderer):
    """Radial concept map (central node + surrounding children) rendered via SVG."""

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
        nodes = self._nodes(spec)
        facts = self._facts(spec)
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
    <section class="map-container" aria-label="Concept Map">
      {self._svg_map(spec, nodes)}
    </section>
    {self._facts_section(facts) if facts else ""}
    <footer class="footer">
      <span>CosmicQ Artifact Engine</span>
      <span aria-hidden="true">·</span>
      <span>Job {_e(job_id)}</span>
    </footer>
  </div>
</body>
</html>"""

    def _header(self, spec: InfographicSpec) -> str:
        parts = [s for s in [spec.class_level, spec.subject, spec.chapter] if s]
        sub = f'<p class="subtitle">{_e(" · ".join(parts))}</p>' if parts else ""
        badge = spec.infographic_type.replace("_", " ").title()
        return f"""<header class="header">
      <span class="type-badge">{_e(badge)}</span>
      <h1>{_e(spec.title)}</h1>
      {sub}
    </header>"""

    def _svg_map(self, spec: InfographicSpec, children: list[str]) -> str:
        """Draws the central topic, calculates radial positions for children, draws edges."""
        if not children:
            return ""

        # 600x400 canvas, center at 300, 200
        cx, cy = 300.0, 200.0
        
        # Determine radius based on number of children to avoid crowding
        num_children = len(children)
        r_x = 220.0  # Horizontal radius
        r_y = 140.0  # Vertical radius
        
        child_centers: list[tuple[float, float]] = []
        
        # Start distributing from top (-90 degrees) or spread evenly
        for i in range(num_children):
            # If 4 nodes or less, space them out more uniformly around the ellipse
            angle_rad = math.radians(-90 + (360 * i / num_children))
            x = cx + r_x * math.cos(angle_rad)
            y = cy + r_y * math.sin(angle_rad)
            child_centers.append((x, y))

        elements: list[str] = []

        # 1) Draw edges (straight lines) from center to children
        for i, (x, y) in enumerate(child_centers):
            # Shorten lines slightly so they don't clip through node backgrounds
            elements.append(
                f'<line x1="{cx}" y1="{cy}" x2="{x}" y2="{y}" '
                f'stroke="var(--node-border)" stroke-width="2" opacity="0.4" />'
            )

        # 2) Draw central node via foreignObject
        center_text = spec.topic.title()
        c_width, c_height = 140, 60
        elements.append(
            f'<foreignObject x="{cx - c_width/2}" y="{cy - c_height/2}" width="{c_width}" height="{c_height}">'
            f'<div xmlns="http://www.w3.org/1999/xhtml" class="map-node center-node">'
            f'<p>{_e(center_text)}</p>'
            f'</div>'
            f'</foreignObject>'
        )

        # 3) Draw child nodes via foreignObject
        for i, (x, y) in enumerate(child_centers):
            sid = f"node-{i + 1}"
            c_width, c_height = 110, 50
            elements.append(
                f'<!-- \u00a7{sid}\u00a7 -->'
                f'<foreignObject x="{x - c_width/2}" y="{y - c_height/2}" width="{c_width}" height="{c_height}" data-section-id="{sid}" data-editable="true">'
                f'<div xmlns="http://www.w3.org/1999/xhtml" class="map-node child-node">'
                f'<p>{_e(children[i])}</p>'
                f'</div>'
                f'</foreignObject>'
                f'<!-- \u00a7/{sid}\u00a7 -->'
            )

        inner_svg = "\n".join(elements)

        return f"""
        <svg viewBox="0 0 600 400" width="100%" height="100%" style="max-width: 600px; margin: 0 auto; display: block; overflow: visible;">
            {inner_svg}
        </svg>
        """

    def _facts_section(self, facts: list[str]) -> str:
        cards = "".join(f'<div class="fact-card"><p>{_e(f)}</p></div>' for f in facts)
        return (
            '<section class="facts" aria-label="Key facts">'
            '<p class="facts-title">Key Facts</p>'
            f'<div class="facts-grid">{cards}</div>'
            "</section>"
        )

    def _nodes(self, spec: InfographicSpec) -> list[str]:
        limit = _MAX_NODES.get(spec.visual_style.density, 6)
        raw = spec.content_scaffold.key_nodes or [spec.topic.title()]
        return raw[:limit]

    def _facts(self, spec: InfographicSpec) -> list[str]:
        limit = _MAX_FACTS.get(spec.visual_style.density, 999)
        return spec.content_scaffold.key_facts[:limit]

    def _css(self, p: dict[str, str]) -> str:
        # Use secondary color for central node
        accent = p.get('secondary', p['primary'])
        
        return f"""
    :root {{
      --primary:      {p['primary']};
      --secondary:    {accent};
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
    .wrap {{ max-width: 660px; margin: 0 auto; }}

    /* Header */
    .header {{ text-align: center; margin-bottom: 24px; }}
    .type-badge {{
      display: inline-block; background: var(--primary); color: #fff;
      font-size: 12px; font-weight: 700; letter-spacing: 1.5px;
      text-transform: uppercase; padding: 5px 14px; border-radius: 100px;
      margin-bottom: 14px;
    }}
    .header h1 {{
      font-size: clamp(22px, 5vw, 34px); font-weight: 800;
      color: var(--title); line-height: 1.2; margin-bottom: 8px;
    }}
    .subtitle {{ font-size: 13px; color: var(--text); opacity: 0.6; font-weight: 500; }}

    /* Concept Map Nodes via ForeignObject */
    .map-container {{ margin-top: 20px; }}
    .map-node {{
      width: 100%; height: 100%;
      display: flex; align-items: center; justify-content: center;
      padding: 6px 12px; text-align: center;
      border-radius: 8px;
      box-shadow: 0 4px 12px rgba(0,0,0,0.06);
    }}
    .center-node {{
      background: var(--primary);
      border: 2px solid var(--secondary);
      color: #fff;
    }}
    .center-node p {{ font-size: 15px; font-weight: 700; color: #fff; line-height: 1.2; }}
    
    .child-node {{
      background: var(--node-bg);
      border: 2px solid var(--node-border);
    }}
    .child-node p {{
      font-size: 13px; font-weight: 600; color: var(--title);
      line-height: 1.25;
      display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden;
    }}

    /* Key facts */
    .facts {{ margin-top: 48px; }}
    .facts-title {{
      font-size: 11px; font-weight: 700; letter-spacing: 1.6px;
      text-transform: uppercase; color: var(--title); opacity: .5; margin-bottom: 14px;
    }}
    .facts-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 12px; }}
    .fact-card {{ background: var(--fact-bg); border: 1.5px solid var(--fact-border); border-radius: 12px; padding: 12px 16px; }}
    .fact-card p {{ font-size: 13px; font-weight: 500; color: var(--title); line-height: 1.45; }}
    
    /* Footer */
    .footer {{ margin-top: 52px; text-align: center; font-size: 11px; color: var(--text); opacity: .3; }}
"""
