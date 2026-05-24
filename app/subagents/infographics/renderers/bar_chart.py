"""Bar Chart renderer.

render_path = chart_path | infographic_type = bar_chart
Chart.js CDN is permitted for chart_path renderers (per architecture rules).
Injects labels + values into a Chart.js bar chart configuration.

Data resolution order:
  1. spec.content_scaffold.chart_data  → structured dict {label: value}
  2. Parse key_nodes for "Label: 42" or "Label (42%)" format
  3. Fallback → uniform placeholder values (10, 20, 30…)
"""

from __future__ import annotations

import html
import json
import re

from app.models.infographic import InfographicSpec
from app.subagents.infographics.renderers.base import (
    OUTPUT_DIR,
    BaseRenderer,
    ensure_output_dir,
    resolve_palette,
)

_MAX_BARS: dict[str, int] = {"low": 4, "medium": 7, "high": 12}
_MAX_FACTS: dict[str, int] = {"low": 3, "medium": 5, "high": 999}

# Chart.js CDN — only chart_path renderers may use external CDN.
_CHARTJS_CDN = "https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"


def _e(text: str) -> str:
    return html.escape(str(text))


def _parse_nodes_for_values(nodes: list[str]) -> dict[str, float]:
    """Try to extract numeric values from node strings like 'Oxygen: 21' or 'Nitrogen (78%)'."""
    result: dict[str, float] = {}
    for node in nodes:
        # Try "Label: 42.5" or "Label — 42.5"
        m = re.match(r"^(.+?)[\s:—\-]+(\d+(?:\.\d+)?)\s*%?\s*$", node.strip())
        if m:
            label = m.group(1).strip()
            value = float(m.group(2))
            result[label] = value
    return result


def _resolve_data(spec: InfographicSpec, limit: int) -> tuple[list[str], list[float]]:
    """Return (labels, values) — always has at least one data point."""
    # Priority 1: structured chart_data
    if spec.content_scaffold.chart_data:
        items = list(spec.content_scaffold.chart_data.items())[:limit]
        return [i[0] for i in items], [i[1] for i in items]

    # Priority 2: parse key_nodes
    parsed = _parse_nodes_for_values(spec.content_scaffold.key_nodes)
    if parsed:
        items = list(parsed.items())[:limit]
        return [i[0] for i in items], [i[1] for i in items]

    # Priority 3: use key_nodes as labels with placeholder values
    nodes = spec.content_scaffold.key_nodes[:limit] or [spec.topic.title()]
    values = [(i + 1) * 10 for i in range(len(nodes))]
    return nodes, values


# Colour sequences for bar segments, cycling through palette tokens.
_BAR_ALPHA = "CC"  # 80% opacity hex


def _bar_colors(p: dict[str, str], n: int) -> list[str]:
    """Return n hex colours derived from the palette, cycling if needed."""
    base = [
        p["primary"],
        p.get("secondary", p["primary"]),
        p["accent"],
        p["node_border"],
    ]
    return [f"{base[i % len(base)]}{_BAR_ALPHA}" for i in range(n)]


class BarChartRenderer(BaseRenderer):
    """Vertical bar chart powered by Chart.js, embedded as self-contained HTML."""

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
        limit = _MAX_BARS.get(spec.visual_style.density, 7)
        labels, values = _resolve_data(spec, limit)
        facts = spec.content_scaffold.key_facts[: _MAX_FACTS.get(spec.visual_style.density, 999)]
        colors = _bar_colors(p, len(labels))

        # Serialise to JSON for safe JS injection
        js_labels = json.dumps(labels)
        js_values = json.dumps(values)
        js_colors = json.dumps(colors)
        chart_id = f"chart_{job_id.replace('-', '_')}"

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{_e(spec.title)}</title>
  <script src="{_CHARTJS_CDN}"></script>
  <style>{self._css(p)}</style>
</head>
<body>
  <div class="wrap">
    {self._header(spec)}
    <section class="chart-section" aria-label="Bar chart">
      <div class="chart-box">
        <canvas id="{chart_id}" role="img" aria-label="{_e(spec.title)} bar chart"></canvas>
      </div>
    </section>
    {self._facts_section(facts) if facts else ""}
    <footer class="footer">
      <span>CosmicQ Artifact Engine</span>
      <span aria-hidden="true">·</span>
      <span>Job {_e(job_id)}</span>
    </footer>
  </div>
  <script>
    (function() {{
      const ctx = document.getElementById('{chart_id}');
      new Chart(ctx, {{
        type: 'bar',
        data: {{
          labels: {js_labels},
          datasets: [{{
            label: '{_e(spec.title)}',
            data: {js_values},
            backgroundColor: {js_colors},
            borderColor: {js_colors},
            borderWidth: 0,
            borderRadius: 10,
            borderSkipped: false,
          }}]
        }},
        options: {{
          responsive: true,
          maintainAspectRatio: true,
          animation: {{ duration: 800, easing: 'easeOutQuart' }},
          plugins: {{
            legend: {{ display: false }},
            tooltip: {{
              backgroundColor: '{p["title"]}',
              titleColor: '#fff',
              bodyColor: '#fff',
              cornerRadius: 8,
              padding: 10,
            }}
          }},
          scales: {{
            x: {{
              grid: {{ display: false }},
              ticks: {{
                color: '{p["text"]}',
                font: {{ size: 13, weight: '600' }},
                maxRotation: 30,
              }},
              border: {{ display: false }}
            }},
            y: {{
              beginAtZero: true,
              grid: {{ color: '{p["node_border"]}33', lineWidth: 1 }},
              ticks: {{
                color: '{p["text"]}',
                font: {{ size: 12 }},
                padding: 8,
              }},
              border: {{ display: false }}
            }}
          }}
        }}
      }});
    }})();
  </script>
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

    def _facts_section(self, facts: list[str]) -> str:
        cards = "".join(f'<div class="fact-card"><p>{_e(f)}</p></div>' for f in facts)
        return (
            '<section class="facts" aria-label="Key facts">'
            '<p class="facts-title">Key Facts</p>'
            f'<div class="facts-grid">{cards}</div>'
            "</section>"
        )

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
    .wrap {{ max-width: 720px; margin: 0 auto; }}
    .header {{ text-align: center; margin-bottom: 40px; }}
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
    .chart-section {{ margin-bottom: 44px; }}
    .chart-box {{
      background: #fff; border: 2px solid var(--node-border);
      border-radius: 20px; padding: 28px 24px;
      box-shadow: 0 4px 20px rgba(0,0,0,0.07);
    }}
    .facts {{ margin-top: 20px; }}
    .facts-title {{
      font-size: 11px; font-weight: 700; letter-spacing: 1.6px;
      text-transform: uppercase; color: var(--title); opacity: .5; margin-bottom: 14px;
    }}
    .facts-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 12px; }}
    .fact-card {{ background: var(--fact-bg); border: 1.5px solid var(--fact-border); border-radius: 12px; padding: 12px 16px; }}
    .fact-card p {{ font-size: 13px; font-weight: 500; color: var(--title); line-height: 1.45; }}
    .footer {{ margin-top: 52px; text-align: center; font-size: 11px; color: var(--text); opacity: .3; display: flex; justify-content: center; gap: 8px; }}
"""
