"""LLM-based dynamic renderer — Layer 2 of the rendering pipeline.

Flow:
    InfographicSpec → build prompt → LLM → extract HTML → validate → write file

Raises LLMRendererError on any failure so router.py falls back to the
static Python renderer (Layer 4).
"""

from __future__ import annotations

import re

from app.core.logger import log
from app.models.infographic import InfographicSpec, RenderPath
from app.services.llm.factory import get_llm_provider
from app.services.llm.provider import LLMProviderError, LLMProviderNotConfigured
from app.subagents.infographics.html_safety import HTMLSafetyError, validate_generated_html
from app.subagents.infographics.renderers.base import OUTPUT_DIR, BaseRenderer, ensure_output_dir
from app.subagents.infographics.renderers.prompt_templates import (
    RENDERER_SYSTEM_PROMPT,
    build_render_prompt,
)

# If LLM drops more than this fraction of nodes, reject the output
_NODE_MISS_THRESHOLD = 0.5


class LLMRendererError(RuntimeError):
    """LLM rendering failed — router should fall back to static renderer."""


class LLMRenderer(BaseRenderer):
    """Generates infographic HTML dynamically via the configured LLM."""

    def render(self, spec: InfographicSpec, job_id: str) -> str:
        ensure_output_dir()

        log.info(
            "[llm_renderer] START job=%s  type=%s  nodes=%d",
            job_id, spec.infographic_type, len(spec.content_scaffold.key_nodes),
        )

        # 1. Build prompt
        user_prompt = build_render_prompt(spec, job_id)

        # 2. Call LLM
        try:
            provider = get_llm_provider()
            raw = provider.generate_text(
                system_prompt=RENDERER_SYSTEM_PROMPT,
                user_prompt=user_prompt,
            )
        except LLMProviderNotConfigured as exc:
            raise LLMRendererError(f"LLM not configured: {exc}") from exc
        except LLMProviderError as exc:
            raise LLMRendererError(f"LLM call failed: {exc}") from exc

        # 3. Extract HTML
        html = _extract_html(raw)
        if not html:
            raise LLMRendererError("LLM returned no recognisable HTML.")

        # 4. Safety gate before previewable HTML is written.
        try:
            html = validate_generated_html(
                html,
                allow_chart_scripts=spec.render_path == RenderPath.CHART_PATH,
            )
        except HTMLSafetyError as exc:
            raise LLMRendererError(f"LLM HTML failed safety checks: {exc}") from exc

        # 5. Validate node coverage
        nodes = spec.content_scaffold.key_nodes
        if nodes:
            missing = _missing_nodes(html, nodes)
            miss_frac = len(missing) / len(nodes)
            if miss_frac > _NODE_MISS_THRESHOLD:
                raise LLMRendererError(
                    f"LLM HTML missing {len(missing)}/{len(nodes)} nodes "
                    f"(>{_NODE_MISS_THRESHOLD:.0%}): {missing[:3]}"
                )
            if missing:
                log.warning(
                    "[llm_renderer] job=%s  missing %d/%d nodes: %s",
                    job_id, len(missing), len(nodes), missing[:3],
                )

        # 6. Write file
        out_path = OUTPUT_DIR / f"{job_id}.html"
        out_path.write_text(html, encoding="utf-8")
        log.info(
            "[llm_renderer] OK  job=%s  bytes=%d  path=%s",
            job_id, len(html), out_path,
        )
        return str(out_path.resolve())


# ── Helpers ────────────────────────────────────────────────────────────────

def _extract_html(raw: str) -> str:
    """Strip markdown fences and isolate the HTML document."""
    text = raw.strip()

    # Remove ```html ... ``` or ``` ... ``` fences
    fenced = re.search(r"```(?:html)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()

    # Find start of HTML document
    start = text.lower().find("<!doctype")
    if start == -1:
        start = text.lower().find("<html")
    if start != -1:
        text = text[start:]

    # Find end of HTML document
    end = text.lower().rfind("</html>")
    if end != -1:
        text = text[: end + len("</html>")]

    return text.strip()


def _missing_nodes(html: str, nodes: list[str]) -> list[str]:
    """Return nodes whose first 60 chars don't appear in the HTML."""
    lower = html.lower()
    return [n for n in nodes if n[:60].lower() not in lower]
