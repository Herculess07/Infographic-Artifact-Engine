"""Flowchart renderer.

render_path = code_path | infographic_type = flowchart
Reads InfographicSpec → writes self-contained HTML to output/infographics/.
No LLM calls. No external dependencies.
"""

from __future__ import annotations

import html

from app.models.infographic import InfographicSpec
from app.subagents.infographics.renderers.base import (
    OUTPUT_DIR,
    BaseRenderer,
    ensure_output_dir,
    resolve_palette,
)

# Density cap: how many nodes / facts to show based on visual_style.density.
_MAX_NODES: dict[str, int] = {"low": 4, "medium": 6, "high": 999}
_MAX_FACTS: dict[str, int] = {"low": 3, "medium": 5, "high": 999}


def _e(text: str) -> str:
    """HTML-escape a value so it is safe to embed in HTML."""
    return html.escape(str(text))


class FlowchartRenderer(BaseRenderer):
    """Vertical step-by-step flowchart rendered as self-contained HTML/CSS."""

    # ------------------------------------------------------------------ #
    # Public interface (BaseRenderer contract)                            #
    # ------------------------------------------------------------------ #

    def render(self, spec: InfographicSpec, job_id: str) -> str:
        ensure_output_dir()
        html_content = self._build_html(spec, job_id)
        out_path = OUTPUT_DIR / f"{job_id}.html"
        out_path.write_text(html_content, encoding="utf-8")
        return str(out_path.resolve())

    # ------------------------------------------------------------------ #
    # HTML assembly                                                       #
    # ------------------------------------------------------------------ #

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
    <section class="flow" aria-label="Flowchart steps">
      {self._flow_nodes(nodes)}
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

    def _flow_nodes(self, nodes: list[str]) -> str:
        pieces: list[str] = []
        for i, node in enumerate(nodes):
            sid = f"step-{i + 1}"
            pieces.append(
                f'<!-- \u00a7{sid}\u00a7 -->'
                f'<div class="flow-node" data-section-id="{sid}" data-editable="true">'
                f'<div class="step-badge" aria-hidden="true">{i + 1}</div>'
                f'<div class="step-card"><p>{_e(node)}</p></div>'
                f'</div>'
                f'<!-- \u00a7/{sid}\u00a7 -->'
            )
            if i < len(nodes) - 1:
                pieces.append(
                    '<div class="flow-arrow" aria-hidden="true">'
                    '<div class="arrow-line"></div>'
                    '<div class="arrow-head"></div>'
                    "</div>"
                )
        return "\n      ".join(pieces)

    def _facts_section(self, facts: list[str]) -> str:
        cards = "".join(
            f'<div class="fact-card"><p>{_e(f)}</p></div>' for f in facts
        )
        return (
            '<section class="facts" aria-label="Key facts">'
            '<p class="facts-title">Key Facts</p>'
            f'<div class="facts-grid">{cards}</div>'
            "</section>"
        )

    # ------------------------------------------------------------------ #
    # Content helpers                                                     #
    # ------------------------------------------------------------------ #

    def _nodes(self, spec: InfographicSpec) -> list[str]:
        limit = _MAX_NODES.get(spec.visual_style.density, 999)
        raw = spec.content_scaffold.key_nodes or [spec.topic.title()]
        return raw[:limit]

    def _facts(self, spec: InfographicSpec) -> list[str]:
        limit = _MAX_FACTS.get(spec.visual_style.density, 999)
        return spec.content_scaffold.key_facts[:limit]

    # ------------------------------------------------------------------ #
    # CSS                                                                 #
    # ------------------------------------------------------------------ #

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
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto,
                   'Helvetica Neue', Arial, sans-serif;
      background: var(--bg);
      color: var(--text);
      min-height: 100vh;
      padding: 40px 20px 60px;
      line-height: 1.5;
    }}
    .wrap {{ max-width: 660px; margin: 0 auto; }}

    /* Header */
    .header {{ text-align: center; margin-bottom: 44px; }}
    .type-badge {{
      display: inline-block;
      background: var(--primary);
      color: #fff;
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 1.8px;
      text-transform: uppercase;
      padding: 5px 14px;
      border-radius: 100px;
      margin-bottom: 14px;
    }}
    .header h1 {{
      font-size: clamp(22px, 5vw, 34px);
      font-weight: 800;
      color: var(--title);
      line-height: 1.2;
      margin-bottom: 8px;
    }}
    .subtitle {{ font-size: 13px; color: var(--text); opacity: 0.6; font-weight: 500; }}

    /* Flowchart */
    .flow {{ display: flex; flex-direction: column; align-items: stretch; }}
    .flow-node {{ display: flex; align-items: center; gap: 16px; }}
    .step-badge {{
      flex-shrink: 0;
      width: 38px; height: 38px;
      border-radius: 50%;
      background: var(--primary);
      color: #fff;
      font-size: 15px; font-weight: 700;
      display: flex; align-items: center; justify-content: center;
      box-shadow: 0 4px 12px var(--badge-shadow);
    }}
    .step-card {{
      flex: 1;
      background: var(--node-bg);
      border: 2px solid var(--node-border);
      border-radius: 14px;
      padding: 14px 20px;
      box-shadow: 0 3px 12px rgba(0,0,0,0.06);
      transition: box-shadow .2s ease;
    }}
    .step-card:hover {{ box-shadow: 0 6px 20px rgba(0,0,0,0.11); }}
    .step-card p {{ font-size: 15px; font-weight: 600; color: var(--title); line-height: 1.4; }}

    /* Arrow connector */
    .flow-arrow {{
      display: flex; flex-direction: column; align-items: center;
      padding-left: 54px; /* visually centres under step-badge */
      margin: 6px 0;
    }}
    .arrow-line {{ width: 2px; height: 28px; background: var(--node-border); opacity: .4; }}
    .arrow-head {{
      width: 0; height: 0;
      border-left: 7px solid transparent;
      border-right: 7px solid transparent;
      border-top: 9px solid var(--node-border);
      opacity: .55;
    }}

    /* Key facts */
    .facts {{ margin-top: 48px; }}
    .facts-title {{
      font-size: 11px; font-weight: 700;
      letter-spacing: 1.6px; text-transform: uppercase;
      color: var(--title); opacity: .5; margin-bottom: 14px;
    }}
    .facts-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
      gap: 12px;
    }}
    .fact-card {{
      background: var(--fact-bg);
      border: 1.5px solid var(--fact-border);
      border-radius: 12px;
      padding: 12px 16px;
    }}
    .fact-card p {{ font-size: 13px; font-weight: 500; color: var(--title); line-height: 1.45; }}

    /* Footer */
    .footer {{
      margin-top: 52px; text-align: center;
      font-size: 11px; color: var(--text); opacity: .3;
      display: flex; justify-content: center; gap: 8px;
    }}

    @media (max-width: 480px) {{
      .step-card p {{ font-size: 14px; }}
      .facts-grid {{ grid-template-columns: 1fr; }}
    }}
"""
