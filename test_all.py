import webbrowser
from uuid import uuid4
from app.models.infographic import (
    InfographicSpec,
    InfographicType,
    ContentScaffold,
    VisualStyle,
    RenderPath,
)
from app.subagents.infographics.renderers.router import render_infographic

def make_mock(
    type_enum: InfographicType,
    title: str,
    nodes: list[str],
    facts: list[str],
    palette: str = "science_green",
    sections: list[str] | None = None,
    render_path: RenderPath = RenderPath.CODE_PATH,
    chart_data: dict[str, float] | None = None,
):
    return InfographicSpec(
        topic="Demo",
        intent="explain",
        infographic_type=type_enum,
        render_path=render_path,
        title=title,
        class_level="Class 10",
        subject="Science",
        chapter="Demo Chapter",
        visual_style=VisualStyle(color_palette=palette, density="medium"),
        content_scaffold=ContentScaffold(
            key_nodes=nodes, key_facts=facts, sections=sections or [], chart_data=chart_data or {}
        ),
    )

specs = [
    make_mock(
        InfographicType.CYCLE_DIAGRAM,
        "The Water Cycle",
        ["Evaporation from oceans", "Condensation into clouds", "Precipitation (Rain/Snow)", "Collection in rivers"],
        ["Water covers 71% of Earth.", "The cycle is driven by the Sun."],
        palette="science_green",
    ),
    make_mock(
        InfographicType.CONCEPT_MAP,
        "Fundamental Forces",
        ["Gravity", "Electromagnetism", "Strong Nuclear", "Weak Nuclear"],
        ["Gravity is the weakest force.", "Strong nuclear holds atoms together."],
        palette="maths_blue",
    ),
    make_mock(
        InfographicType.COMPARISON_TABLE,
        "Plant vs Animal Cells",
        ["Has Cell Wall", "Has Chloroplasts", "Fixed Shape", "Large Vacuole"],
        ["Plant cells are rigid.", "Animal cells are flexible."],
        palette="science_green",
        sections=["Plant Cell", "Animal Cell"],
    ),
    make_mock(
        InfographicType.FLOWCHART,
        "Digestion Process",
        ["Mouth chews food", "Stomach acids break it down", "Small intestine absorbs nutrients", "Large intestine absorbs water"],
        ["Digestion takes 24-72 hours."],
        palette="history_amber",
    ),
    make_mock(
        InfographicType.TIMELINE,
        "History of Computing",
        ["1936: Turing Machine", "1945: ENIAC Built", "1971: First Microprocessor", "1989: World Wide Web"],
        ["Moore's Law drove rapid miniaturization."],
        palette="classroom_bright",
    ),
    # New: Labeled diagram (uses image generation path)
    make_mock(
        InfographicType.LABELED_DIAGRAM,
        "Parts of a Flower",
        ["Petal", "Stamen", "Pistil", "Sepal", "Receptacle"],
        ["Flowers are reproductive structures of angiosperms."],
        palette="science_green",
        render_path=RenderPath.IMAGE_GEN,
    ),
    # New: Bar chart (provide numeric chart_data)
    make_mock(
        InfographicType.BAR_CHART,
        "Classroom Subject Scores",
        ["Math", "Science", "History", "Art"],
        ["Shows relative class averages."],
        palette="maths_blue",
        render_path=RenderPath.CHART_PATH,
        chart_data={"Math": 82.0, "Science": 76.5, "History": 69.0, "Art": 88.0},
    ),
    # New: Pie chart (provide numeric chart_data)
    make_mock(
        InfographicType.PIE_CHART,
        "Planet Composition (by volume)",
        ["Oxygen", "Nitrogen", "Argon", "Other"],
        ["Rough atmospheric composition by percentage."],
        palette="science_green",
        render_path=RenderPath.CHART_PATH,
        chart_data={"Oxygen": 21.0, "Nitrogen": 78.0, "Argon": 1.0, "Other": 0.0},
    ),
]

for spec in specs:
    job_id = f"test_{spec.infographic_type.value}_{uuid4().hex[:4]}"
    path = render_infographic(spec, job_id)
    print(f"Rendered: {path}")
    try:
        webbrowser.open(f"file://{path}")
    except Exception:
        # Best-effort: continue if opening the browser fails in this environment.
        pass