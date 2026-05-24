"""Artifact agent routing layer.

For now this service only supports infographic artifacts. This small boundary
keeps core orchestration from calling infographic internals directly.
"""

from app.models.infographic import InfographicSpec
from app.subagents.infographics.planner import create_infographic_spec


def create_artifact_spec(*, artifact_type: str, prompt: str) -> InfographicSpec:
    # Later this can route presentation/worksheet/poster requests too.
    if artifact_type != "infographic":
        raise ValueError(f"Unsupported artifact_type: {artifact_type}")

    return create_infographic_spec(prompt)
