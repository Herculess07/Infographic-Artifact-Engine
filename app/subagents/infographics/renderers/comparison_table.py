"""Comparison Table renderer.

render_path = code_path | infographic_type = comparison_table
Renders a structured comparison grid.

Spec field usage:
  content_scaffold.sections   → column headers (the entities being compared)
  content_scaffold.key_nodes  → row labels (the attributes / features)
  content_scaffold.key_facts  → detailed comparison points shown below the table
  visual_style.color_palette  → CSS variables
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

_MAX_ROWS: dict[str, int] = {"low": 4, "medium": 7, "high": 999}
_MAX_FACTS: dict[str, int] = {"low": 3, "medium": 5, "high": 999}

# Fallback column names when spec.sections is empty.
_DEFAULT_COLUMNS = ["Option A", "Option B"]


def _e(text: str) -> str:
    return html.escape(str(text))


class ComparisonTableRenderer(BaseRenderer):
    """Side-by-side comparison table rendered as self-contained HTML/CSS."""

    def render(self, spec: InfographicSpec, job_id: str) -> str:
        ensure_output_dir()
        out_path = OUTPUT_DIR / f"{job_id}.html"
        out_path.write_text(self._build_html(spec, job_id), encoding="utf-8")
        return str(out_path.resolve())

    # ------------------------------------------------------------------ #
    # HTML assembly                                                        #
    # ------------------------------------------------------------------ #

    def _build_html(self, spec: InfographicSpec, job_id: str) -> str:
        p = resolve_palette(
            spec.visual_style.color_palette,
            subject_family=spec.subject_family,
            infographic_type=spec.infographic_type,
            seed=0,
        )
        columns = self._columns(spec)
        rows = self._rows(spec)
        facts = self._facts(spec)
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{_e(spec.title)}</title>
  <style>{self._css(p, len(columns))}</style>
</head>
<body>
  <div class="wrap">
    {self._header(spec)}
    <section class="table-section" aria-label="Comparison table">
      {self._table(columns, rows)}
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

    def _table(self, columns: list[str], rows: list[str]) -> str:
        # Header row
        col_headers = "".join(
            f'<th class="col-header col-{i}">{_e(col)}</th>'
            for i, col in enumerate(columns)
        )
        thead = (
            f"<thead><tr>"
            f'<th class="feature-header">Feature</th>'
            f"{col_headers}"
            f"</tr></thead>"
        )

        # Body rows — each key_node is a feature row; cells get a neutral marker
        body_rows: list[str] = []
        for i, row in enumerate(rows):
            sid = f"row-{i + 1}"
            cells = "".join(
                f'<td class="cell col-{j}"><span class="cell-marker">—</span></td>'
                for j in range(len(columns))
            )
            row_class = "row-alt" if i % 2 == 1 else ""
            body_rows.append(
                f'<!-- \u00a7{sid}\u00a7 -->'
                f'<tr class="{row_class}" data-section-id="{sid}" data-editable="true">'
                f'<td class="feature-cell"><p>{_e(row)}</p></td>'
                f"{cells}"
                f'</tr>'
                f'<!-- \u00a7/{sid}\u00a7 -->'
            )
        tbody = f"<tbody>{''.join(body_rows)}</tbody>"

        return f'<div class="table-wrap"><table class="comp-table">{thead}{tbody}</table></div>'

    def _facts_section(self, facts: list[str]) -> str:
        cards = "".join(
            f'<div class="fact-card"><p>{_e(f)}</p></div>' for f in facts
        )
        return (
            '<section class="facts" aria-label="Key differences">'
            '<p class="facts-title">Key Differences</p>'
            f'<div class="facts-grid">{cards}</div>'
            "</section>"
        )

    # ------------------------------------------------------------------ #
    # Content helpers                                                      #
    # ------------------------------------------------------------------ #

    def _columns(self, spec: InfographicSpec) -> list[str]:
        cols = spec.content_scaffold.sections
        return cols if cols else _DEFAULT_COLUMNS

    def _rows(self, spec: InfographicSpec) -> list[str]:
        limit = _MAX_ROWS.get(spec.visual_style.density, 999)
        raw = spec.content_scaffold.key_nodes or [spec.topic.title()]
        return raw[:limit]

    def _facts(self, spec: InfographicSpec) -> list[str]:
        limit = _MAX_FACTS.get(spec.visual_style.density, 999)
        return spec.content_scaffold.key_facts[:limit]

    # ------------------------------------------------------------------ #
    # CSS                                                                  #
    # ------------------------------------------------------------------ #

    def _css(self, p: dict[str, str], col_count: int) -> str:
        # Extra column colours cycle through a short palette offset from primary.
        col_accent = p.get("secondary", p["primary"])
        return f"""
    :root {{
      --primary:      {p['primary']};
      --secondary:    {col_accent};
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
      background: var(--bg); color: var(--text);
      min-height: 100vh; padding: 40px 20px 60px; line-height: 1.5;
    }}
    .wrap {{ max-width: 760px; margin: 0 auto; }}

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

    /* Table wrapper */
    .table-wrap {{ overflow-x: auto; border-radius: 16px; box-shadow: 0 4px 20px rgba(0,0,0,0.08); }}
    .comp-table {{ width: 100%; border-collapse: collapse; background: #fff; border-radius: 16px; overflow: hidden; }}

    /* Header row */
    .comp-table thead tr {{ background: var(--primary); }}
    .comp-table thead th {{
      padding: 16px 20px; text-align: left;
      font-size: 13px; font-weight: 700; color: #fff; letter-spacing: .5px;
    }}
    .comp-table thead .feature-header {{ background: rgba(0,0,0,.12); }}
    .comp-table thead .col-0 {{ background: var(--primary); }}
    .comp-table thead .col-1 {{ background: var(--secondary); }}

    /* Body rows */
    .comp-table tbody tr {{ border-bottom: 1px solid var(--node-border); opacity: 1; }}
    .comp-table tbody tr:last-child {{ border-bottom: none; }}
    .comp-table tbody .row-alt {{ background: var(--node-bg); }}
    .feature-cell {{
      padding: 14px 20px; font-size: 14px; font-weight: 600;
      color: var(--title); max-width: 220px;
    }}
    .cell {{ padding: 14px 20px; text-align: center; }}
    .cell-marker {{ font-size: 18px; color: var(--node-border); opacity: .5; }}

    /* Key differences */
    .facts {{ margin-top: 40px; }}
    .facts-title {{
      font-size: 11px; font-weight: 700; letter-spacing: 1.6px;
      text-transform: uppercase; color: var(--title); opacity: .5; margin-bottom: 14px;
    }}
    .facts-grid {{
      display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 12px;
    }}
    .fact-card {{
      background: var(--fact-bg); border: 1.5px solid var(--fact-border);
      border-radius: 12px; padding: 12px 16px;
    }}
    .fact-card p {{ font-size: 13px; font-weight: 500; color: var(--title); line-height: 1.45; }}

    /* Footer */
    .footer {{
      margin-top: 52px; text-align: center; font-size: 11px;
      color: var(--text); opacity: .3;
      display: flex; justify-content: center; gap: 8px;
    }}
    @media (max-width: 520px) {{
      .feature-cell, .cell {{ padding: 10px 12px; font-size: 13px; }}
      .facts-grid {{ grid-template-columns: 1fr; }}
    }}
"""
