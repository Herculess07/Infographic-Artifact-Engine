"""Core flow for creating an infographic artifact job."""

from uuid import uuid4

from app.models.artifact import JobStatus
from app.models.infographic import CreateInfographicRequest, CreateInfographicResponse
from app.subagents.infographics.planner import create_infographic_spec

def create_infographic(request: CreateInfographicRequest) -> CreateInfographicResponse:
    # Core coordinates the flow: request -> planner -> response.
    spec = create_infographic_spec(request.prompt)

    # For now this is a simple completed preview job. Later this will be stored.
    return CreateInfographicResponse(
        job_id=f"job_{uuid4().hex[:8]}",
        status=JobStatus.COMPLETED,
        artifact_type="infographic",
        spec=spec,
    )
