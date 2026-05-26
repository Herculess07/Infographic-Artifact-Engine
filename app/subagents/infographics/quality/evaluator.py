"""Quality evaluator for generated infographic HTML.

Checks the HTML output against the InfographicSpec without calling any LLM.
Uses only Python stdlib — no external dependencies.

Scoring weights (simplified from ROADMAP Section 11):
    0.40 × content_score   — key_nodes present in output
    0.30 × density_score   — word count in expected range
    0.20 × validity_score  — HTML structure (title tag, img alt)
    0.10 × font_score      — minimum font-size ≥ 12 px

Pass threshold: composite score ≥ 0.75
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

from app.models.infographic import InfographicSpec, QualityResult
from app.subagents.infographics.html_safety import HTMLSafetyError, validate_generated_html

# ──────────────────────────────────────────────────────────────────────────────
# Constants
# ──────────────────────────────────────────────────────────────────────────────

PASS_THRESHOLD = 0.75

# Expected word-count ranges by density setting.
_DENSITY_RANGES: dict[str, tuple[int, int]] = {
    "low":    (20,  300),
    "medium": (50,  600),
    "high":   (100, 1000),
}

_WEIGHTS = {
    "content":  0.40,
    "density":  0.30,
    "validity": 0.20,
    "font":     0.10,
}


# ──────────────────────────────────────────────────────────────────────────────
# HTML text extractor (stdlib only)
# ──────────────────────────────────────────────────────────────────────────────

class _TextExtractor(HTMLParser):
    """Strips all HTML tags and returns visible text only."""

    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []
        self._skip: bool = False

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in ("script", "style"):
            self._skip = True

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self._skip = False

    def handle_data(self, data: str) -> None:
        if not self._skip:
            stripped = data.strip()
            if stripped:
                self._parts.append(stripped)

    def get_text(self) -> str:
        return " ".join(self._parts)


def _extract_text(html_content: str) -> str:
    parser = _TextExtractor()
    parser.feed(html_content)
    return parser.get_text()


def _word_count(html_content: str) -> int:
    return len(_extract_text(html_content).split())


# ──────────────────────────────────────────────────────────────────────────────
# Individual dimension checks
# ──────────────────────────────────────────────────────────────────────────────

def _check_content(spec: InfographicSpec, html_lower: str) -> tuple[float, list[str]]:
    """Fraction of spec.key_nodes whose text appears in the HTML."""
    nodes = spec.content_scaffold.key_nodes
    if not nodes:
        return 1.0, []

    missing = [n for n in nodes if n.lower() not in html_lower]
    found = len(nodes) - len(missing)
    score = found / len(nodes)
    issues = [f"Missing node in output: '{n}'" for n in missing]
    return score, issues


def _check_density(spec: InfographicSpec, html_content: str) -> tuple[float, list[str]]:
    """Word count within the expected range for spec.visual_style.density."""
    lo, hi = _DENSITY_RANGES.get(spec.visual_style.density, (50, 600))
    count = _word_count(html_content)
    issues: list[str] = []

    if count < lo:
        score = max(0.0, count / lo)
        issues.append(f"Too sparse: {count} words (expected ≥ {lo} for density={spec.visual_style.density})")
    elif count > hi:
        score = max(0.5, 1.0 - (count - hi) / hi * 0.3)
        issues.append(f"Too dense: {count} words (expected ≤ {hi} for density={spec.visual_style.density})")
    else:
        score = 1.0

    return score, issues


def _check_validity(
    spec: InfographicSpec,
    html_content: str,
) -> tuple[float, list[str]]:
    """Basic HTML and safety checks: <title>, img alt, unsafe active content."""
    issues: list[str] = []
    score = 1.0

    try:
        validate_generated_html(
            html_content,
            allow_chart_scripts=spec.render_path == "chart_path",
        )
    except HTMLSafetyError as exc:
        issues.append(f"Unsafe HTML: {exc}")
        score -= 0.5

    if "<title>" not in html_content.lower():
        issues.append("Missing <title> tag")
        score -= 0.25

    img_tags = re.findall(r"<img[^>]*>", html_content, re.IGNORECASE)
    bad_imgs = [t for t in img_tags if "alt=" not in t.lower()]
    if bad_imgs:
        penalty = min(0.25, 0.08 * len(bad_imgs))
        issues.append(f"{len(bad_imgs)} <img> tag(s) missing alt attribute")
        score -= penalty

    return max(0.0, score), issues


def _check_font_size(html_content: str) -> tuple[float, list[str]]:
    """Ensure no font-size below 11 px appears in inline styles or <style> blocks.

    11 px is the floor: acceptable for secondary labels and footers.
    Body/content text (step cards, fact cards) should be 13–15 px by convention.
    """
    sizes = re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", html_content, re.IGNORECASE)
    if not sizes:
        return 1.0, []

    min_size = min(float(s) for s in sizes)
    if min_size < 11:
        return 0.5, [f"Font size {min_size}px is below the 11px minimum"]
    return 1.0, []


# ──────────────────────────────────────────────────────────────────────────────
# Public entry point
# ──────────────────────────────────────────────────────────────────────────────

def evaluate(spec: InfographicSpec, html_content: str) -> QualityResult:
    """Run all quality checks and return a composite QualityResult.

    Args:
        spec:         The planner-produced spec (used for expected content).
        html_content: The raw HTML string produced by the renderer.

    Returns:
        QualityResult with per-dimension scores, composite score, and issues list.
    """
    html_lower = html_content.lower()

    content_score,  content_issues  = _check_content(spec, html_lower)
    density_score,  density_issues  = _check_density(spec, html_content)
    validity_score, validity_issues = _check_validity(spec, html_content)
    font_score,     font_issues     = _check_font_size(html_content)

    composite = (
        _WEIGHTS["content"]  * content_score
        + _WEIGHTS["density"]  * density_score
        + _WEIGHTS["validity"] * validity_score
        + _WEIGHTS["font"]     * font_score
    )
    composite = round(min(1.0, max(0.0, composite)), 4)

    all_issues = content_issues + density_issues + validity_issues + font_issues

    return QualityResult(
        score=composite,
        passed=composite >= PASS_THRESHOLD,
        content_score=round(content_score, 4),
        density_score=round(density_score, 4),
        validity_score=round(validity_score, 4),
        font_score=round(font_score, 4),
        issues=all_issues,
    )
