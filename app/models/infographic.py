"""Pydantic contracts for infographic API input, output, and specs."""

from enum import StrEnum

from pydantic import BaseModel, Field, field_validator

from app.models.artifact import JobStatus


class RenderPath(StrEnum):
    # Tells the pipeline which renderer should create the final output.
    IMAGE_GEN = "image_gen"
    CODE_PATH = "code_path"
    CHART_PATH = "chart_path"


class InfographicType(StrEnum):
    # Tells the renderer what visual structure the infographic should use.
    CYCLE_DIAGRAM = "cycle_diagram"
    CONCEPT_MAP = "concept_map"
    LABELED_DIAGRAM = "labeled_diagram"
    FLOWCHART = "flowchart"
    TIMELINE = "timeline"
    COMPARISON_TABLE = "comparison_table"
    BAR_CHART = "bar_chart"
    PIE_CHART = "pie_chart"


class TypeCategory(StrEnum):
    # High-level category helps future renderer routing.
    PROCESS_FLOW = "process_flow"
    STRUCTURAL = "structural"
    COMPARISON = "comparison"
    DATA_VIZ = "data_viz"
    CONCEPTUAL = "conceptual"


class VisualStyle(BaseModel):
    # Visual instructions stay structured so renderers do not guess from raw prompt.
    age_group: str | None = None
    color_palette: str = "classroom_bright"
    density: str = "medium"
    layout: str = "auto"
    label_style: str = "clear_short_labels"


class ContentScaffold(BaseModel):
    # Teaching content the renderer should include.
    key_nodes: list[str] = Field(default_factory=list)
    relationships: str | None = None
    key_facts: list[str] = Field(default_factory=list)
    sections: list[str] = Field(default_factory=list)
    # Numeric data for chart_path renderers. Maps label → value.
    # e.g. {"Oxygen": 21, "Nitrogen": 78, "Argon": 1}
    chart_data: dict[str, float] = Field(default_factory=dict)

    @field_validator("key_nodes", "key_facts", "sections", mode="before")
    @classmethod
    def _coerce_list(cls, v: object) -> list:
        """Accept None from LLM responses and coerce to empty list."""
        return v if isinstance(v, list) else []

    @field_validator("chart_data", mode="before")
    @classmethod
    def _coerce_dict(cls, v: object) -> dict:
        """Accept None from LLM responses and coerce to empty dict."""
        return v if isinstance(v, dict) else {}


class InfographicSpec(BaseModel):
    # Central plan: planner creates this, renderer will consume it later.
    title: str
    topic: str
    class_level: str | None = None
    subject: str | None = None
    chapter: str | None = None
    infographic_type: InfographicType
    subject_family: str | None = None
    type_category: TypeCategory = TypeCategory.CONCEPTUAL
    render_path: RenderPath
    visual_style: VisualStyle = Field(default_factory=VisualStyle)
    content_scaffold: ContentScaffold = Field(default_factory=ContentScaffold)
    prompt_template_id: str | None = None
    additional_instructions: str | None = None


class CreateInfographicRequest(BaseModel):
    # What client sends to create an infographic.
    prompt: str


class QualityResult(BaseModel):
    """Per-dimension quality scores from the evaluator."""
    score: float                              # composite 0.0–1.0
    passed: bool                              # score >= PASS_THRESHOLD (0.75)
    content_score: float                      # key_nodes found in HTML
    density_score: float                      # word count in expected range
    validity_score: float                     # HTML structure checks
    font_score: float                         # minimum font-size check
    issues: list[str] = Field(default_factory=list)  # human-readable failures


class CreateInfographicResponse(BaseModel):
    # What backend returns after creating the infographic job/spec.
    job_id: str
    status: JobStatus
    artifact_type: str
    spec: InfographicSpec
    # Absolute path to the generated HTML file. None when rendering was skipped or failed.
    output_path: str | None = None
    # Quality evaluation result. None when no HTML was generated.
    quality: QualityResult | None = None
    # True when artifact is delivered despite a below-threshold quality score.
    quality_flag: bool = False


class SectionPatchRequest(BaseModel):
    """Body for PATCH /v1/infographics/{job_id}/sections/{section_id}."""
    new_content: str = Field(..., description="Plain text to write into the section.")


class SectionPatchResponse(BaseModel):
    """What the PATCH endpoint returns after a successful patch."""
    job_id: str
    section_id: str
    updated: bool
    output_path: str
    # All section IDs still present in the document after patching.
    available_sections: list[str] = Field(default_factory=list)
