# Infographic Artifact Engine

Standalone Python service for turning a teacher prompt into a generated infographic artifact.

## Full Pipeline

Simple flow:

1. Client sends a prompt to `POST /v1/infographics`.
2. FastAPI receives the request and calls the core pipeline.
3. The pipeline creates a `job_id`.
4. The artifact agent routes the request as an `infographic` artifact.
5. The planner converts the prompt into an `InfographicSpec`.
6. The renderer reads the spec and creates a local HTML infographic.
7. The quality evaluator checks the generated HTML.
8. The job is saved in local SQLite at `data/jobs.db`.
9. The API returns the job response with `spec`, `output_path`, and quality result.

Mental model:

```text
Prompt
  -> InfographicSpec
  -> Renderer
  -> HTML file
  -> Quality check
  -> Saved job
  -> API response
```

Generated HTML files are written to:

```text
output/infographics/
```

## Current Scope

- Accept an infographic prompt through the FastAPI API.
- Plan the content into an `InfographicSpec`.
- Render the infographic as a local HTML artifact.
- Store generated job metadata locally.
- Serve a generated infographic preview by `job_id`.

## Run Locally

### 1. Go To Project Folder

```bash
cd path/to/infographic-artifact-engine
```

### 2. Install Dependencies

```bash
uv sync
```

### 3. Add Environment Variables

Create `.env.local` in the project root.

For OpenAI:

```bash
LLM_PROVIDER=openai
OPENAI_API_KEY=your-openai-key
OPENAI_MODEL=gpt-4o-mini
OPENAI_BASE_URL=https://api.openai.com/v1
```

For Gemini:

```bash
LLM_PROVIDER=gemini
GEMINI_API_KEY=your-gemini-key
GEMINI_MODEL=gemini-3-flash
```

For Anthropic through the OpenAI-compatible client:

```bash
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=your-anthropic-key
ANTHROPIC_MODEL=claude-sonnet-4-6
ANTHROPIC_BASE_URL=https://api.anthropic.com/v1/
```

For labeled diagrams with image generation, also configure an image provider:

```bash
IMAGE_PROVIDER=gemini
IMAGE_MODEL_GEMINI=gemini-3.1-flash-image-preview
```

Basic local generation can still fall back without LLM keys for many static infographic types.

### 4. Start Backend

```bash
uv run uvicorn app.main:app --reload
```

Server runs at:

```text
http://127.0.0.1:8000
```

### 5. Check Health

```bash
curl http://127.0.0.1:8000/health
```

### 6. Generate An Infographic

```bash
curl -X POST http://127.0.0.1:8000/v1/infographics \
  -H "Content-Type: application/json" \
  -d '{"prompt":"Create a water cycle infographic for Class 7"}'
```

The response includes a `job_id` and `output_path`.

### 7. Preview The Infographic

Use the returned `job_id`:

```text
http://127.0.0.1:8000/v1/infographics/{job_id}/preview
```

Example:

```text
http://127.0.0.1:8000/v1/infographics/job_ab12cd34/preview
```

### 8. List Recent Jobs

```bash
curl http://127.0.0.1:8000/v1/jobs
```

### 9. Open API Docs

```text
http://127.0.0.1:8000/docs
```

### 10. Optional UI Studio

After the backend is running, open:

```text
ui-studio/index.html
```

### 11. Optional Static Renderer Smoke Test

```bash
uv run python test_all.py
```

This renders sample infographic HTML files into `output/infographics/` and may open browser tabs.
