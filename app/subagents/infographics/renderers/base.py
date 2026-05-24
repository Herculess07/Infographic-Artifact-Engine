"""Abstract base renderer and shared color palette utilities.

All renderers inherit from BaseRenderer.
Color palettes live here so every renderer resolves colors the same way.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from app.models.infographic import InfographicSpec
import colorsys

# ---------------------------------------------------------------------------
# Color palettes
# Each palette name maps to a dict of CSS-variable-ready color tokens.
# Renderers apply these as CSS custom properties — never raw hex in templates.
# ---------------------------------------------------------------------------


_FAMILY_HUES: dict[str, int] = {
    "life_sciences":     140,   # green
    "physical_sciences": 210,   # cool blue
    "humanities":         35,   # amber
    "language_arts":      25,   # warm orange-brown
    "formal_sciences":   220,   # indigo
    "earth_space":       165,   # teal
    "social_studies":     45,   # gold-amber
    "technology":        190,   # cyan
    "unknown":           200,   # neutral — safe fallback
}

_TYPE_MODIFIERS: dict[str, dict[str, int]] = {
    # hue_shift: rotates the base hue slightly
    # sat_boost: adds/removes saturation from primary colors
    # bg_lightness: how light the background is (higher = more white)

    "timeline":          {"hue_shift": +10, "sat_boost": +10, "bg_lightness": 98},
    "flowchart":         {"hue_shift":   0, "sat_boost":   0, "bg_lightness": 98},
    "concept_map":       {"hue_shift": -10, "sat_boost": -10, "bg_lightness": 99},
    "cycle_diagram":     {"hue_shift":  +5, "sat_boost": +15, "bg_lightness": 97},
    "comparison_table":  {"hue_shift":   0, "sat_boost": -20, "bg_lightness": 99},
    "bar_chart":         {"hue_shift":   0, "sat_boost": +10, "bg_lightness": 99},
    "pie_chart":         {"hue_shift":   0, "sat_boost": +10, "bg_lightness": 99},
    "labeled_diagram":   {"hue_shift":  +5, "sat_boost":   0, "bg_lightness": 98},
}

def generate_palette(
    subject_family: str | None,
    infographic_type: str | None,
    seed: int = 0,
) -> dict[str, str]:
    """
    Generate a full color palette from subject + type + seed.
    Returns same token dict shape as the static palettes.
    """

    # 1. Get base hue from subject
    family_key = (subject_family or "").lower().strip()
    base_hue = _FAMILY_HUES.get(family_key, _FAMILY_HUES["unknown"])

    # 2. Apply type modifier
    type_key = (infographic_type or "").lower().strip()
    mod = _TYPE_MODIFIERS.get(type_key, {"hue_shift": 0, "sat_boost": 0, "bg_lightness": 98})

    hue = (base_hue + mod["hue_shift"] + seed) % 360
    sat_boost = mod["sat_boost"]
    bg_l = mod["bg_lightness"]

    # 3. Build token set — hue is fixed, sat+lightness vary per token role
    def hsl(h: int, s: int, l: int) -> str:
        # Clamp saturation and lightness to valid range
        s = max(0, min(100, s))
        l = max(0, min(100, l))
        return f"hsl({h},{s}%,{l}%)"

    # Complementary hue = opposite side of color wheel (+150° is close enough)
    accent_hue = (hue + 150) % 360

    return {
        "primary":      hsl(hue, 60 + sat_boost, 38),
        "secondary":    hsl(hue, 50 + sat_boost, 50),
        "accent":       hsl(accent_hue, 65, 45),
        "node_bg":      hsl(hue, 35, 95),
        "node_border":  hsl(hue, 50 + sat_boost, 55),
        "bg":           hsl(hue, 20, bg_l),
        "title":        hsl(hue, 30, 15),
        "text":         hsl(hue, 15, 25),
        "fact_bg":      hsl(accent_hue, 40, 96),
        "fact_border":  hsl(accent_hue, 55, 60),
        "badge_shadow": f"hsla({hue},50%,45%,0.30)",
    }

def resolve_palette(
    name: str,
    subject_family: str | None = None,
    infographic_type: str | None = None,
    seed: int = 0,
) -> dict[str, str]:
    """
    If name maps to a known static palette → return that (backward compat).
    Otherwise → generate dynamically from subject + type.
    """
    key = name.lower().replace("-", "_").replace(" ", "_")
    canonical = _PALETTE_ALIASES.get(key, key)

    # Known static palette? Return it directly.
    if canonical in _PALETTES:
        return _PALETTES[canonical]

    # Unknown name (e.g. "biology_green", "auto", anything new)
    # → generate from subject + type
    return generate_palette(subject_family, infographic_type, seed)



_PALETTES: dict[str, dict[str, str]] = {
    "classroom_bright": {
        "primary":     "#4A90E2",
        "secondary":   "#50C878",
        "accent":      "#F5A623",
        "node_bg":     "#EBF4FF",
        "node_border": "#4A90E2",
        "bg":          "#F5F8FF",
        "title":       "#1A2A4A",
        "text":        "#2C3E50",
        "fact_bg":     "#FFFBEA",
        "fact_border": "#F5A623",
        "badge_shadow":"rgba(74,144,226,0.35)",
    },
    "science_green": {
        "primary":     "#27AE60",
        "secondary":   "#2ECC71",
        "accent":      "#E67E22",
        "node_bg":     "#E8F8F0",
        "node_border": "#27AE60",
        "bg":          "#F0FBF5",
        "title":       "#1A3D2B",
        "text":        "#1E4D35",
        "fact_bg":     "#FEF5E7",
        "fact_border": "#E67E22",
        "badge_shadow":"rgba(39,174,96,0.35)",
    },
    "history_amber": {
        "primary":     "#C0832A",
        "secondary":   "#C0392B",
        "accent":      "#8E44AD",
        "node_bg":     "#FDF0DC",
        "node_border": "#C0832A",
        "bg":          "#FDFAF5",
        "title":       "#3D2B0D",
        "text":        "#4A3520",
        "fact_bg":     "#F5EEF8",
        "fact_border": "#8E44AD",
        "badge_shadow":"rgba(192,131,42,0.35)",
    },
    "maths_blue": {
        "primary":     "#2980B9",
        "secondary":   "#8E44AD",
        "accent":      "#16A085",
        "node_bg":     "#EBF5FB",
        "node_border": "#2980B9",
        "bg":          "#F4F6F9",
        "title":       "#1A2B4A",
        "text":        "#2C3E50",
        "fact_bg":     "#E8F8F5",
        "fact_border": "#16A085",
        "badge_shadow":"rgba(41,128,185,0.35)",
    },
    "geography_earth": {
        "primary":     "#1A7A6E",
        "secondary":   "#2E86AB",
        "accent":      "#C4622D",
        "node_bg":     "#E6F4F1",
        "node_border": "#1A7A6E",
        "bg":          "#F2FAF9",
        "title":       "#0D3B36",
        "text":        "#1C4A44",
        "fact_bg":     "#FEF0E7",
        "fact_border": "#C4622D",
        "badge_shadow":"rgba(26,122,110,0.35)",
    },
}

_FALLBACK_PALETTE = _PALETTES["classroom_bright"]

# LLMs sometimes return shorthand names — map them to canonical keys.
_PALETTE_ALIASES: dict[str, str] = {
    "bright":     "classroom_bright",
    "classroom":  "classroom_bright",
    "green":      "science_green",
    "science":    "science_green",
    "amber":      "history_amber",
    "history":    "history_amber",
    "blue":       "maths_blue",
    "maths":      "maths_blue",
    "math":       "maths_blue",
    "earth":      "geography_earth",
    "geography":  "geography_earth",
}

# Output directory — all renderers write here.
OUTPUT_DIR = Path("output/infographics")


# def resolve_palette(name: str) -> dict[str, str]:
#     """Return the palette dict for *name*, falling back to classroom_bright.

#     Normalises LLM shorthand names (e.g. 'bright' → 'classroom_bright').
#     """
#     key = name.lower().replace("-", "_").replace(" ", "_")
#     canonical = _PALETTE_ALIASES.get(key, key)
#     return _PALETTES.get(canonical, _FALLBACK_PALETTE)


def ensure_output_dir() -> None:
    """Create output/infographics/ if it does not exist."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


class BaseRenderer(ABC):
    """Contract every infographic renderer must satisfy.

    Rules (from PROJECT_CONTEXT design rules):
    - Never call an LLM.  All content decisions live in the planner.
    - Read InfographicSpec; never mutate it.
    - Produce self-contained HTML (no external deps for code_path).
    - Never assign its own job_id — always receives it from the pipeline.
    """

    @abstractmethod
    def render(self, spec: InfographicSpec, job_id: str) -> str:
        """Generate the infographic and write it to output/infographics/.

        Args:
            spec:   The plan produced by the planner. Read-only.
            job_id: Pipeline-assigned ID; used to name the output file.

        Returns:
            Absolute path string of the saved HTML file.
        """
