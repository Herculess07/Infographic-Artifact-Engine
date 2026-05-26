"""Pydantic contracts for infographic API input, output, and specs."""

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.artifact import JobStage, JobStatus


class RenderPath(StrEnum):
    # Tells the pipeline which renderer should create the final output.
    IMAGE_GEN = "image_gen"
    CODE_PATH = "code_path"
    CHART_PATH = "chart_path"


class PipelineMode(StrEnum):
    # Controls whether the teacher sees review/selection steps.
    FAST = "fast"
    FULL = "full"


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


class TeacherPayload(BaseModel):
    # Structured handoff from Master Agent. Local UI can simulate it for now.
    topic: str
    class_level: str | None = None
    bloom_level: str | None = None
    teaching_goal: str | None = None
    curriculum_board: str | None = None
    subject: str | None = None
    chapter: str | None = None
    language: str = "English"
    pipeline_mode: PipelineMode = PipelineMode.FAST
    source_prompt: str | None = None

    @field_validator("topic")
    @classmethod
    def _clean_topic(cls, v: str) -> str:
        topic = v.strip()
        if not topic:
            raise ValueError("topic is required")
        return topic


class VisualStyle(BaseModel):
    # Visual instructions stay structured so renderers do not guess from raw prompt.
    age_group: str | None = None
    color_palette: str = "classroom_bright"
    density: str = "medium"
    layout: str = "auto"
    label_style: str = "clear_short_labels"


class SectionNode(BaseModel):
    # Independent teaching unit that can later be reviewed, rendered, or regenerated.
    section_id: str
    title: str
    teaching_purpose: str | None = None
    key_content: list[str] = Field(default_factory=list)
    visual_hint: str | None = None
    difficulty_level: str | None = None
    html_output: str | None = None
    quality_score: float | None = None
    version: int = 1
    approved: bool = False

    @field_validator("key_content", mode="before")
    @classmethod
    def _coerce_key_content(cls, v: object) -> list:
        """Accept None from LLM responses and coerce to empty list."""
        return v if isinstance(v, list) else []


class ContentPlan(BaseModel):
    # Draft teaching plan created before the locked InfographicSpec.
    topic: str
    class_level: str | None = None
    bloom_level: str | None = None
    teaching_goal: str | None = None
    sections: list[SectionNode] = Field(default_factory=list)
    approved: bool = False

    @field_validator("sections", mode="before")
    @classmethod
    def _coerce_sections(cls, v: object) -> list:
        """Accept None from LLM responses and coerce to empty list."""
        return v if isinstance(v, list) else []


class ContentPlanSectionAction(StrEnum):
    # Teacher review actions available before rendering.
    APPROVE = "approve"
    SIMPLIFY = "simplify"
    EXPAND = "expand"
    REMOVE = "remove"
    REGENERATE = "regenerate"
    UPDATE = "update"


class ContentPlanSectionReviewRequest(BaseModel):
    """Body for PATCH /v1/infographics/{job_id}/content-plan/sections/{section_id}."""

    action: ContentPlanSectionAction
    title: str | None = None
    teaching_purpose: str | None = None
    key_content: list[str] | None = None
    visual_hint: str | None = None
    difficulty_level: str | None = None

    @field_validator("title", "teaching_purpose", "visual_hint", "difficulty_level")
    @classmethod
    def _clean_optional_text(cls, v: str | None) -> str | None:
        if v is None:
            return None
        text = v.strip()
        return text or None

    @field_validator("key_content", mode="before")
    @classmethod
    def _clean_optional_key_content(cls, v: object) -> list[str] | None:
        if v is None:
            return None
        if not isinstance(v, list):
            return []
        return [str(item).strip() for item in v if str(item).strip()]


class VisualFormatOption(BaseModel):
    # One teacher-facing option card combining type, category, style, and reason.
    option_id: str
    title: str
    infographic_type: InfographicType
    type_category: TypeCategory
    render_path: RenderPath
    visual_style: VisualStyle = Field(default_factory=VisualStyle)
    reason: str
    preview_hint: str | None = None
    recommended: bool = False


class VisualFormatSelection(BaseModel):
    # Holds the small set of choices and the eventual selected option.
    options: list[VisualFormatOption] = Field(default_factory=list)
    selected_option_id: str | None = None
    auto_selected: bool = False

    @field_validator("options", mode="before")
    @classmethod
    def _coerce_options(cls, v: object) -> list:
        """Accept None from LLM responses and coerce to empty list."""
        return v if isinstance(v, list) else []


class VisualFormatSelectionRequest(BaseModel):
    """Body for POST /v1/infographics/{job_id}/visual-formats/select."""

    selected_option_id: str | None = None

    @field_validator("selected_option_id")
    @classmethod
    def _clean_selected_option_id(cls, v: str | None) -> str | None:
        if v is None:
            return None
        option_id = v.strip()
        return option_id or None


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
    content_plan: ContentPlan | None = None
    visual_format: VisualFormatOption | None = None
    visual_format_selection: VisualFormatSelection | None = None
    prompt_template_id: str | None = None
    additional_instructions: str | None = None


class CreateInfographicRequest(BaseModel):
    # What client sends to create an infographic.
    prompt: str | None = None
    # Future structured handoff. The pipeline normalizes prompt-only requests to this.
    teacher_payload: TeacherPayload | None = None

    @field_validator("prompt")
    @classmethod
    def _clean_prompt(cls, v: str | None) -> str | None:
        if v is None:
            return None
        prompt = v.strip()
        return prompt or None

    @model_validator(mode="after")
    def _require_prompt_or_payload(self) -> "CreateInfographicRequest":
        if self.prompt is None and self.teacher_payload is None:
            raise ValueError("Either prompt or teacher_payload is required")
        return self

    def to_teacher_payload(self) -> TeacherPayload:
        """Return one structured payload regardless of request shape."""
        if self.teacher_payload is not None:
            if self.teacher_payload.source_prompt or self.prompt is None:
                return self.teacher_payload
            return self.teacher_payload.model_copy(
                update={"source_prompt": self.prompt},
            )

        # Raw prompt mode is the current public API. Treat it as a local
        # Master Agent simulation until the real structured handoff exists.
        return TeacherPayload(
            topic=self.prompt or "",
            pipeline_mode=PipelineMode.FAST,
            source_prompt=self.prompt,
        )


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
    teacher_payload: TeacherPayload | None = None
    content_plan: ContentPlan | None = None
    spec: InfographicSpec | None = None
    # Absolute path to the generated HTML file. None when rendering was skipped or failed.
    output_path: str | None = None
    # Quality evaluation result. None when no HTML was generated.
    quality: QualityResult | None = None
    # True when artifact is delivered despite a below-threshold quality score.
    quality_flag: bool = False


class ContentPlanReviewResponse(BaseModel):
    """Response shape for teacher-facing content plan review actions."""

    job_id: str
    status: JobStatus
    content_plan: ContentPlan


class VisualFormatReviewResponse(BaseModel):
    """Response shape for teacher-facing visual format selection."""

    job_id: str
    status: JobStatus
    content_plan: ContentPlan
    spec: InfographicSpec
    visual_format_selection: VisualFormatSelection


class SectionVersion(BaseModel):
    """One saved version of a rendered section edit/regeneration."""

    version_id: str
    section_id: str
    text: str
    source: str
    instruction: str | None = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class SectionVersionHistory(BaseModel):
    """Version list for one section."""

    section_id: str
    versions: list[SectionVersion] = Field(default_factory=list)
    active_version_id: str | None = None


class SectionRegenerateRequest(BaseModel):
    """Body for POST /v1/infographics/{job_id}/sections/{section_id}/regenerate."""

    instruction: str | None = None

    @field_validator("instruction")
    @classmethod
    def _clean_instruction(cls, v: str | None) -> str | None:
        if v is None:
            return None
        instruction = v.strip()
        return instruction or None


class SectionRegenerateResponse(BaseModel):
    """Response after regenerating and patching one rendered section."""

    job_id: str
    section_id: str
    output_path: str
    regenerated_text: str
    version: SectionVersion
    history: SectionVersionHistory
    available_sections: list[str] = Field(default_factory=list)


class FeedbackEvent(BaseModel):
    """Small analytics event for product learning and pipeline debugging."""

    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class JobProgressResponse(BaseModel):
    """UI-facing job progress snapshot."""

    job_id: str
    status: JobStatus
    current_stage: JobStage
    stage_message: str
    progress: int
    output_path: str | None = None
    quality_flag: bool = False
    feedback_events: list[FeedbackEvent] = Field(default_factory=list)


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
