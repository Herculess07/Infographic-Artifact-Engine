from fastapi import FastAPI

from app.api.infographics import router as infographic_router

# main.py only creates the FastAPI app and connects API routers.
app = FastAPI(
    title="CosmicQ Artifact Engine",
    version="0.1.0",
)

# This makes routes from app/api/infographics.py available in the app.
app.include_router(infographic_router)
