"""Pydantic contracts for infographic API input, output, and specs."""

from enum import StrEnum

from pydantic import BaseModel, Field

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


class InfographicSpec(BaseModel):
    # Central plan: planner creates this, renderer will consume it later.
    title: str
    topic: str
    class_level: str | None = None
    subject: str | None = None
    chapter: str | None = None
    infographic_type: InfographicType
    type_category: TypeCategory = TypeCategory.CONCEPTUAL
    render_path: RenderPath
    visual_style: VisualStyle = Field(default_factory=VisualStyle)
    content_scaffold: ContentScaffold = Field(default_factory=ContentScaffold)
    prompt_template_id: str | None = None
    additional_instructions: str | None = None


class CreateInfographicRequest(BaseModel):
    # What client sends to create an infographic.
    prompt: str


class CreateInfographicResponse(BaseModel):
    # What backend returns after creating the infographic job/spec.
    job_id: str
    status: JobStatus
    artifact_type: str
    spec: InfographicSpec
