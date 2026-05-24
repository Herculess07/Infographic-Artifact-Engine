"""Cycle diagram renderer.

render_path = code_path | infographic_type = cycle_diagram
Renders a circular flow of steps using raw SVG math (trigonometry).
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

_MAX_NODES: dict[str, int] = {"low": 3, "medium": 5, "high": 8}
_MAX_FACTS: dict[str, int] = {"low": 3, "medium": 5, "high": 999}


def _e(text: str) -> str:
    return html.escape(str(text))


class CycleDiagramRenderer(BaseRenderer):
    """Circular flow diagram rendered as self-contained HTML/SVG."""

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
    <section class="cycle-container" aria-label="Cycle diagram">
      {self._svg_cycle(nodes)}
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

    def _svg_cycle(self, nodes: list[str]) -> str:
        """Calculates exact x,y coordinates for nodes on a circle and draws them with SVG."""
        num_nodes = len(nodes)
        if num_nodes == 0:
            return ""

        # Coordinate system: origin at top-left. Center is (250, 250) for a 500x500 viewport.
        cx, cy = 250.0, 250.0
        r = 150.0  # Radius of the circle on which nodes sit.

        # Calculate centers of all nodes. Start at top (-90 degrees), go clockwise.
        # SVG y-axis points down, so clockwise means angle increases.
        centers: list[tuple[float, float]] = []
        for i in range(num_nodes):
            angle_rad = math.radians(-90 + (360 * i / num_nodes))
            x = cx + r * math.cos(angle_rad)
            y = cy + r * math.sin(angle_rad)
            centers.append((x, y))

        elements: list[str] = []

        # 1) Draw curved arrows connecting node i to node i+1
        # To make arrows curve nicely outside the straight line, we use a quadratic bezier.
        # The control point is pushed outwards from the center.
        for i in range(num_nodes):
            p1 = centers[i]
            p2 = centers[(i + 1) % num_nodes]

            # Midpoint between nodes
            mid_x = (p1[0] + p2[0]) / 2
            mid_y = (p1[1] + p2[1]) / 2

            # Vector from center to midpoint
            vec_x = mid_x - cx
            vec_y = mid_y - cy

            # Normalize vector
            length = math.hypot(vec_x, vec_y)
            if length == 0:
                nx, ny = 0, 1
            else:
                nx, ny = vec_x / length, vec_y / length

            # Control point for bezier curve (pushed outwards)
            # Push further out if there are fewer nodes, so curves are rounder
            push = 40 if num_nodes <= 4 else 25
            cp_x = mid_x + nx * push
            cp_y = mid_y + ny * push

            # Instead of drawing line from exactly p1 to p2, we shorten it
            # so it doesn't overlap the circles.
            node_radius = 45 # roughly the visual radius of the HTML node
            
            # Distance from p1 to cp
            d1 = math.hypot(cp_x - p1[0], cp_y - p1[1])
            # Start slightly away from p1
            t_start = node_radius / d1 if d1 > node_radius else 0.2
            
            # Distance from cp to p2
            d2 = math.hypot(p2[0] - cp_x, p2[1] - cp_y)
            # End slightly away from p2, leaving room for arrow head
            t_end = 1.0 - ((node_radius + 10) / d2 if d2 > node_radius + 10 else 0.2)

            # Simple linear interpolation just for the gap (not true bezier length arc, but works visually)
            start_x = p1[0] + t_start * (cp_x - p1[0])
            start_y = p1[1] + t_start * (cp_y - p1[1])
            end_x = p2[0] - (1-t_end) * (p2[0] - cp_x)
            end_y = p2[1] - (1-t_end) * (p2[1] - cp_y)


            # Arrow definition and path
            elements.append(
                f'<path d="M {start_x},{start_y} Q {cp_x},{cp_y} {end_x},{end_y}" '
                f'fill="none" stroke="var(--node-border)" stroke-width="3" '
                f'marker-end="url(#arrow)" opacity="0.6" />'
            )

        # 2) Draw HTML nodes overlaid via foreignObject
        for i, (x, y) in enumerate(centers):
            sid = f"node-{i + 1}"
            node_text = nodes[i]
            width, height = 120, 120
            fx = x - width / 2
            fy = y - height / 2

            elements.append(
                f'<!-- \u00a7{sid}\u00a7 -->'
                f'<foreignObject x="{fx}" y="{fy}" width="{width}" height="{height}" data-section-id="{sid}" data-editable="true">'
                f'<div xmlns="http://www.w3.org/1999/xhtml" class="cycle-node">'
                f'<span class="node-num" aria-hidden="true">{i+1}</span>'
                f'<p>{_e(node_text)}</p>'
                f'</div>'
                f'</foreignObject>'
                f'<!-- \u00a7/{sid}\u00a7 -->'
            )

        inner_svg = "\n".join(elements)

        return f"""
        <svg viewBox="0 0 500 500" width="100%" height="100%" style="max-width: 500px; margin: 0 auto; display: block;">
            <defs>
                <marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                    <path d="M 0 0 L 10 5 L 0 10 z" fill="var(--node-border)" />
                </marker>
            </defs>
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
        limit = _MAX_NODES.get(spec.visual_style.density, 8)
        raw = spec.content_scaffold.key_nodes or [spec.topic.title()]
        return raw[:limit]

    def _facts(self, spec: InfographicSpec) -> list[str]:
        limit = _MAX_FACTS.get(spec.visual_style.density, 999)
        return spec.content_scaffold.key_facts[:limit]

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
    .wrap {{ max-width: 660px; margin: 0 auto; }}

    /* Header */
    .header {{ text-align: center; margin-bottom: 44px; }}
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

    /* Cycle Nodes via ForeignObject */
    .cycle-node {{
      width: 100%; height: 100%;
      background: var(--node-bg);
      border: 2px solid var(--node-border);
      border-radius: 50%;
      display: flex; flex-direction: column; align-items: center; justify-content: center;
      padding: 10px; text-align: center;
      box-shadow: 0 4px 12px rgba(0,0,0,0.06);
      position: relative;
    }}
    .node-num {{
      position: absolute; top: -8px; right: -8px;
      width: 26px; height: 26px; border-radius: 50%;
      background: var(--primary); color: #fff;
      font-size: 12px; font-weight: 700;
      display: flex; align-items: center; justify-content: center;
      box-shadow: 0 2px 6px var(--badge-shadow);
    }}
    .cycle-node p {{
      font-size: 13px; font-weight: 600; color: var(--title);
      line-height: 1.25;
      /* Truncate if too long to fit in circle */
      display: -webkit-box; -webkit-line-clamp: 4; -webkit-box-orient: vertical; overflow: hidden;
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
