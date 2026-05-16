# Copilot Instructions — CosmicQ Artifact Engine

You are assisting with an independent Python FastAPI project called CosmicQ Artifact Engine.

## Goal

Build a standalone artifact generation service that will later integrate with the main CosmicQ project.

The first supported artifact type is infographics.

## Current Priority

Build step by step.

Current priority:

1. FastAPI project foundation
2. `/health` endpoint
3. artifact job models
4. infographic spec model
5. job store
6. planner
7. renderer
8. critic
9. status/events

Do not skip ahead.

## Architecture Rule

This project must remain independent.

Do not import or depend on the old CosmicQ Python backend.

Do not add:

- MasterAgent
- ClassifierAgent
- ReAct loop
- ToolBridge
- Go proxy
- old chat stream
- old session store

Those are only historical context.

## Style Rules

- Use Python 3.12+.
- Use FastAPI.
- Use Pydantic models.
- Use type hints everywhere.
- Keep files small.
- Keep functions focused.
- Prefer explicit models over loose dicts.
- Add simple tests when useful.
- Explain how to run and test each change.

## API Design

Use stable API boundaries because CosmicQ will call this service later.

Expected future endpoints:

```txt
GET  /health
POST /v1/infographics
GET  /v1/jobs/{job_id}
GET  /v1/jobs/{job_id}/events
POST /v1/jobs/{job_id}/regenerate