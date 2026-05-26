"""Type-specific prompt templates for the LLM HTML renderer.

The LLM renderer sends these prompts to the LLM and asks it to produce
full self-contained HTML. Static Python renderers are the fallback.
"""

from __future__ import annotations

import json

from app.models.infographic import InfographicSpec
from app.subagents.infographics.renderers.base import resolve_palette

# ── System prompt (sent once per call) ─────────────────────────────────────

RENDERER_SYSTEM_PROMPT = """
You are an expert educational infographic engineer for Indian K-12 classrooms.

Your job: turn a structured InfographicSpec into a single self-contained HTML file.

HARD RULES — violating any of these fails the quality check:
1. Return raw HTML ONLY. No markdown fences. No explanation text before or after.
2. Self-contained: all CSS in <style> in <head>. No external fonts. Chart.js CDN
   only allowed for bar_chart and pie_chart types.
3. Every key_node from the spec MUST appear verbatim in the output.
4. Wrap every editable content block in section comment markers:
     <!-- §SECTION_ID§ -->
     <div class="..." data-section-id="SECTION_ID" data-editable="true">
       <p>content</p>
     </div>
     <!-- §/SECTION_ID§ -->
   ID naming: step-1/step-2/... for flow types, node-1/node-2/... for radial
   types, row-1/row-2/... for table rows, label-1/label-2/... for diagram labels.
5. Use the CSS variables from the palette — never hardcode hex colors.
6. Font: system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif.
7. Min body font-size: 14px. Include responsive rules for 375px width.
8. Include a <footer> with "CosmicQ Artifact Engine · Job {job_id}".
9. Keep HTML under 200 lines — be concise, no verbose comments inside HTML.
10. Security: no iframes, forms, object/embed tags, inline event handlers,
    javascript: URLs, meta refresh, external URLs, or scripts except the
    Chart.js CDN + one chart initialization script for bar_chart/pie_chart.
""".strip()


# ── Per-type layout instructions ────────────────────────────────────────────

_TYPE_LAYOUT: dict[str, str] = {
    "flowchart": (
        "Vertical flowchart: each key_node is a numbered step-card. "
        "Boxes stacked top-to-bottom, connected by arrow dividers between them. "
        "Section IDs: step-1, step-2, ... "
        "Key facts in a grid of small cards below the flow."
    ),
    "timeline": (
        "Vertical timeline: left column has numbered dots connected by a vertical line, "
        "right column has milestone cards. Each key_node = one milestone. "
        "Section IDs: step-1, step-2, ... "
        "Key facts as small cards below."
    ),
    "comparison_table": (
        "HTML comparison table. sections = column headers. key_nodes = feature rows. "
        "Each data cell shows an em-dash placeholder. Table scrolls horizontally on mobile. "
        "Section IDs: row-1, row-2, ... "
        "Key differences as fact cards below."
    ),
    "cycle_diagram": (
        "SVG cycle diagram (viewBox='0 0 500 500'). Place key_nodes on a circle "
        "using trigonometry. Curved arrows node→node+1, last→first. "
        "Each node is a foreignObject div (120×120). "
        "Section IDs: node-1, node-2, ... "
        "Key facts as cards below the SVG."
    ),
    "concept_map": (
        "SVG concept map (viewBox='0 0 600 400'). Central topic node at (300,200). "
        "key_nodes as child nodes on an ellipse (r_x=210, r_y=140) around center. "
        "Straight lines from center to each child. "
        "Section IDs: node-1, node-2, ... "
        "Key facts as cards below the SVG."
    ),
    "bar_chart": (
        "Chart.js bar chart. CDN: https://cdn.jsdelivr.net/npm/chart.js . "
        "Use chart_data dict (label→value). If chart_data empty, use key_nodes as labels "
        "with values 1,2,3... "
        "Wrap canvas in a styled card. Key facts as bullet list below."
        "No section markers needed on chart canvas."
    ),
    "pie_chart": (
        "Chart.js doughnut chart. CDN: https://cdn.jsdelivr.net/npm/chart.js . "
        "Use chart_data dict. If empty, derive from key_nodes with equal values. "
        "Show legend. Key facts below."
        "No section markers needed on chart canvas."
    ),
    "labeled_diagram": (
        "Labeled diagram with a placeholder image frame (div with dashed border). "
        "key_nodes as positioned label pills around the frame using position:absolute. "
        "Section IDs: label-1, label-2, ... "
        "Key facts as small cards below."
    ),
}


def get_type_layout(infographic_type: str) -> str:
    return _TYPE_LAYOUT.get(
        infographic_type,
        "Create a clean, well-structured educational infographic for the content.",
    )


# ── Prompt builder ──────────────────────────────────────────────────────────

def build_render_prompt(spec: InfographicSpec, job_id: str) -> str:
    """Assemble the full user prompt from InfographicSpec."""
    p = resolve_palette(
        spec.visual_style.color_palette,
        subject_family=spec.subject_family,
        infographic_type=spec.infographic_type,
        seed=0,
    )

    css_vars = "\n".join(
        f"  --{k.replace('_', '-')}: {v};" for k, v in p.items()
    )

    ctx = " · ".join(s for s in [spec.class_level, spec.subject, spec.chapter] if s)

    density_note = {
        "low":    "Large fonts (16px+), max 5 nodes, lots of whitespace.",
        "medium": "Standard fonts (14-15px), up to 7 nodes.",
        "high":   "Compact (12-14px), up to 9+ nodes.",
    }.get(spec.visual_style.density, "Standard layout.")

    nodes_str = json.dumps(spec.content_scaffold.key_nodes, ensure_ascii=False)
    facts_str = json.dumps(spec.content_scaffold.key_facts, ensure_ascii=False)

    extras = ""
    if spec.content_scaffold.sections:
        extras += f"\nsections (column headers): {json.dumps(spec.content_scaffold.sections)}"
    if spec.content_scaffold.chart_data:
        extras += f"\nchart_data: {json.dumps(spec.content_scaffold.chart_data)}"
    if spec.additional_instructions:
        extras += f"\nadditional_instructions: {spec.additional_instructions}"

    return f"""Build this infographic as a complete self-contained HTML file.

SPEC:
  title: {spec.title}
  topic: {spec.topic}
  context: {ctx or 'General'}
  type: {spec.infographic_type}
  job_id: {job_id}
  density: {spec.visual_style.density} — {density_note}

CONTENT (use exactly — do not invent or drop any):
  key_nodes: {nodes_str}
  key_facts: {facts_str}{extras}

CSS PALETTE — define these in :root {{
{css_vars}
}}

LAYOUT INSTRUCTIONS FOR {spec.infographic_type.upper()}:
{get_type_layout(spec.infographic_type)}

Return raw HTML only. All key_nodes must appear. Use §section-id§ markers.
"""
