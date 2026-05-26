"""Pie / Doughnut chart renderer.

render_path = chart_path | infographic_type = pie_chart
Uses the same data-resolution logic as bar_chart.py.
Renders a doughnut chart (more modern than plain pie) via Chart.js CDN.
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

_MAX_SLICES: dict[str, int] = {"low": 4, "medium": 6, "high": 10}
_MAX_FACTS: dict[str, int] = {"low": 3, "medium": 5, "high": 999}

_CHARTJS_CDN = "https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"


def _e(text: str) -> str:
    return html.escape(str(text))


def _parse_nodes_for_values(nodes: list[str]) -> dict[str, float]:
    result: dict[str, float] = {}
    for node in nodes:
        m = re.match(r"^(.+?)[\s:—\-]+(\d+(?:\.\d+)?)\s*%?\s*$", node.strip())
        if m:
            result[m.group(1).strip()] = float(m.group(2))
    return result


def _resolve_data(spec: InfographicSpec, limit: int) -> tuple[list[str], list[float]]:
    if spec.content_scaffold.chart_data:
        items = list(spec.content_scaffold.chart_data.items())[:limit]
        return [i[0] for i in items], [i[1] for i in items]
    parsed = _parse_nodes_for_values(spec.content_scaffold.key_nodes)
    if parsed:
        items = list(parsed.items())[:limit]
        return [i[0] for i in items], [i[1] for i in items]
    nodes = spec.content_scaffold.key_nodes[:limit] or [spec.topic.title()]
    values = [(i + 1) * 15 for i in range(len(nodes))]
    return nodes, values


# Rich multi-colour sequences for pie slices
_SLICE_PALETTES = {
    "classroom_bright": ["#4A90E2", "#50C878", "#F5A623", "#E74C3C", "#9B59B6", "#1ABC9C"],
    "science_green":    ["#27AE60", "#2ECC71", "#E67E22", "#2980B9", "#8E44AD", "#F39C12"],
    "history_amber":    ["#C0832A", "#C0392B", "#8E44AD", "#2980B9", "#16A085", "#D35400"],
    "maths_blue":       ["#2980B9", "#8E44AD", "#16A085", "#E67E22", "#C0392B", "#27AE60"],
    "geography_earth":  ["#1A7A6E", "#2E86AB", "#C4622D", "#8E44AD", "#F39C12", "#27AE60"],
}
_FALLBACK_SLICES = _SLICE_PALETTES["classroom_bright"]


def _slice_colors(palette_name: str, n: int) -> list[str]:
    base = _SLICE_PALETTES.get(palette_name, _FALLBACK_SLICES)
    return [base[i % len(base)] for i in range(n)]


class PieChartRenderer(BaseRenderer):
    """Doughnut chart powered by Chart.js, embedded as self-contained HTML."""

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
        limit = _MAX_SLICES.get(spec.visual_style.density, 6)
        labels, values = _resolve_data(spec, limit)
        facts = spec.content_scaffold.key_facts[: _MAX_FACTS.get(spec.visual_style.density, 999)]
        colors = _slice_colors(spec.visual_style.color_palette, len(labels))

        js_labels = json.dumps(labels)
        js_values = json.dumps(values)
        js_colors = json.dumps(colors)
        js_hover = json.dumps([f"{c}DD" for c in colors])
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
    <section class="chart-section" aria-label="Pie chart">
      <div class="chart-layout">
        <div class="chart-box">
          <canvas id="{chart_id}" role="img" aria-label="{_e(spec.title)} pie chart"></canvas>
        </div>
        <div class="legend" id="legend-{chart_id}" aria-label="Chart legend"></div>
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
      const labels  = {js_labels};
      const values  = {js_values};
      const colors  = {js_colors};
      const hovers  = {js_hover};
      const total   = values.reduce((a, b) => a + b, 0);

      // Build custom HTML legend
      const legendEl = document.getElementById('legend-{chart_id}');
      labels.forEach(function(label, i) {{
        const pct = total > 0 ? ((values[i] / total) * 100).toFixed(1) : '—';
        const item = document.createElement('div');
        item.className = 'legend-item';
        const dot = document.createElement('span');
        dot.className = 'legend-dot';
        dot.style.background = colors[i];
        const labelEl = document.createElement('span');
        labelEl.className = 'legend-label';
        labelEl.textContent = label;
        const pctEl = document.createElement('span');
        pctEl.className = 'legend-pct';
        pctEl.textContent = pct + '%';
        item.appendChild(dot);
        item.appendChild(labelEl);
        item.appendChild(pctEl);
        legendEl.appendChild(item);
      }});

      const ctx = document.getElementById('{chart_id}');
      new Chart(ctx, {{
        type: 'doughnut',
        data: {{
          labels: labels,
          datasets: [{{
            data: values,
            backgroundColor: colors,
            hoverBackgroundColor: hovers,
            borderWidth: 3,
            borderColor: 'var(--bg)',
            hoverOffset: 10,
          }}]
        }},
        options: {{
          responsive: true,
          maintainAspectRatio: true,
          cutout: '62%',
          animation: {{ duration: 900, easing: 'easeOutQuart' }},
          plugins: {{
            legend: {{ display: false }},
            tooltip: {{
              callbacks: {{
                label: function(ctx) {{
                  const pct = total > 0 ? ((ctx.parsed / total) * 100).toFixed(1) : 0;
                  return ' ' + ctx.label + ': ' + pct + '%';
                }}
              }},
              backgroundColor: '{p["title"]}',
              titleColor: '#fff',
              bodyColor: '#fff',
              cornerRadius: 8,
              padding: 10,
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

    /* Chart layout: canvas left, legend right */
    .chart-layout {{
      display: flex; align-items: center; gap: 32px;
      background: #fff; border: 2px solid var(--node-border);
      border-radius: 20px; padding: 28px 24px;
      box-shadow: 0 4px 20px rgba(0,0,0,0.07);
    }}
    .chart-box {{ flex: 0 0 auto; width: 240px; height: 240px; }}
    .legend {{ flex: 1; display: flex; flex-direction: column; gap: 12px; }}
    .legend-item {{ display: flex; align-items: center; gap: 10px; }}
    .legend-dot {{ width: 14px; height: 14px; border-radius: 50%; flex-shrink: 0; }}
    .legend-label {{ flex: 1; font-size: 14px; font-weight: 600; color: var(--title); line-height: 1.3; }}
    .legend-pct {{ font-size: 14px; font-weight: 700; color: var(--primary); white-space: nowrap; }}

    /* Key facts */
    .facts {{ margin-top: 32px; }}
    .facts-title {{
      font-size: 11px; font-weight: 700; letter-spacing: 1.6px;
      text-transform: uppercase; color: var(--title); opacity: .5; margin-bottom: 14px;
    }}
    .facts-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 12px; }}
    .fact-card {{ background: var(--fact-bg); border: 1.5px solid var(--fact-border); border-radius: 12px; padding: 12px 16px; }}
    .fact-card p {{ font-size: 13px; font-weight: 500; color: var(--title); line-height: 1.45; }}
    .footer {{ margin-top: 52px; text-align: center; font-size: 11px; color: var(--text); opacity: .3; display: flex; justify-content: center; gap: 8px; }}

    @media (max-width: 520px) {{
      .chart-layout {{ flex-direction: column; }}
      .chart-box {{ width: 100%; max-width: 280px; height: 280px; }}
    }}
"""
