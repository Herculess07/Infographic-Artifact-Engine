"""API endpoints for infographic creation requests."""

from fastapi import APIRouter

from app.core.infographic_pipeline import create_infographic
from app.models.infographic import CreateInfographicRequest, CreateInfographicResponse

# Router groups all infographic API endpoints under /v1.
router = APIRouter(prefix="/v1", tags=["infographics"])
    
@router.post("/infographics", response_model=CreateInfographicResponse)
def create_infographic_endpoint(
    request: CreateInfographicRequest,
) -> CreateInfographicResponse:
    # API layer only receives HTTP data and delegates business logic to core.
    return create_infographic(request)