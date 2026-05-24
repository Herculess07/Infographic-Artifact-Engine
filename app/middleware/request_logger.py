"""HTTP request/response logging middleware.

Logs every API call with:
  →  method + path + body (pretty-printed JSON)
  ←  status code + duration + trimmed response summary
"""

from __future__ import annotations

import json
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.logger import B, BL, CY, DIM, GR, MA, R, RE, WH, YE, div, indent, log, pjson

# Fields to omit from response body log (too large / not useful)
_RESPONSE_SKIP = {"spec"}


class RequestResponseLogger(BaseHTTPMiddleware):
    """Logs every inbound request and outbound response in a readable format."""

    async def dispatch(self, request: Request, call_next):  # noqa: ANN001
        # ── Read and buffer the request body ──────────────────────────────
        raw_body = await request.body()

        # ── Log request ───────────────────────────────────────────────────
        self._log_request(request, raw_body)

        # Re-inject the consumed body so FastAPI can still read it
        async def _receive():
            return {"type": "http.request", "body": raw_body, "more_body": False}

        request._receive = _receive  # type: ignore[attr-defined]

        # ── Call the actual route handler ─────────────────────────────────
        start = time.perf_counter()
        response = await call_next(request)
        elapsed = time.perf_counter() - start

        # ── Buffer response body so we can log it ─────────────────────────
        chunks: list[bytes] = []
        async for chunk in response.body_iterator:
            chunks.append(chunk)
        raw_response = b"".join(chunks)

        # ── Log response ──────────────────────────────────────────────────
        self._log_response(request, response, raw_response, elapsed)

        # Return a new Response with the same content
        return Response(
            content=raw_response,
            status_code=response.status_code,
            headers=dict(response.headers),
            media_type=response.media_type,
        )

    # ── Private helpers ────────────────────────────────────────────────────

    @staticmethod
    def _log_request(request: Request, body: bytes) -> None:
        method_col = MA if request.method == "POST" else CY
        log.info(
            "\n%s\n%s %s%s%s %s%s%s",
            div(f"{request.method} {request.url.path}", col=method_col),
            method_col, B, request.method, R,
            WH, request.url.path, R,
        )

        if body:
            try:
                parsed = json.loads(body)
                log.info("%s\n%s", f"{DIM}  Body:{R}", indent(pjson(parsed), 4))
            except json.JSONDecodeError:
                log.info("  Body: %s", body.decode(errors="replace")[:400])

    @staticmethod
    def _log_response(
        request: Request,
        response: Response,
        body: bytes,
        elapsed: float,
    ) -> None:
        code = response.status_code
        col = GR if code < 400 else (YE if code < 500 else RE)

        log.info(
            "%s %s%d%s  %s%.0fms%s",
            div(f"← {request.method} {request.url.path}", col=col),
            col + B, code, R,
            DIM, elapsed * 1000, R,
        )

        if body:
            try:
                parsed = json.loads(body)
                # Trim large fields before logging
                trimmed = {k: v for k, v in parsed.items() if k not in _RESPONSE_SKIP}
                log.info("%s\n%s", f"{DIM}  Response:{R}", indent(pjson(trimmed), 4))
            except json.JSONDecodeError:
                pass
