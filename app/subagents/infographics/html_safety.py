"""Safety checks for generated infographic HTML.

This is a defense-in-depth gate for model-generated HTML. It rejects dangerous
patterns before the preview endpoint serves the file.
"""

from __future__ import annotations

import re

CHARTJS_CDN = "https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"

PREVIEW_SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "sandbox allow-scripts; "
        "default-src 'none'; "
        "img-src 'self' data: blob:; "
        "style-src 'unsafe-inline'; "
        f"script-src 'unsafe-inline' {CHARTJS_CDN}; "
        "connect-src 'none'; "
        "font-src 'self' data:; "
        "object-src 'none'; "
        "base-uri 'none'; "
        "form-action 'none'; "
        "frame-ancestors 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
}

_BLOCKED_TAG_RE = re.compile(
    r"<\s*/?\s*(iframe|object|embed|base|form|input|button|textarea|select|link|frame|frameset)\b",
    re.IGNORECASE,
)
_EVENT_ATTR_RE = re.compile(r"\son[a-z0-9_-]+\s*=", re.IGNORECASE)
_BAD_SCHEME_RE = re.compile(r"\b(?:javascript|vbscript)\s*:", re.IGNORECASE)
_BAD_DATA_HTML_RE = re.compile(r"data\s*:\s*text/html", re.IGNORECASE)
_META_HTTP_EQUIV_RE = re.compile(r"<\s*meta\b[^>]*\bhttp-equiv\s*=", re.IGNORECASE)
_STYLE_DANGER_RE = re.compile(
    r"(@import|expression\s*\(|behavior\s*:|-moz-binding|url\s*\(\s*['\"]?\s*(?:javascript|data:text/html|http:))",
    re.IGNORECASE,
)
_SCRIPT_RE = re.compile(r"<script\b(?P<attrs>[^>]*)>(?P<body>.*?)</script\s*>", re.IGNORECASE | re.DOTALL)
_SRC_RE = re.compile(r"\bsrc\s*=\s*(?P<quote>['\"])(?P<quoted>.*?)(?P=quote)|\bsrc\s*=\s*(?P<bare>[^\s>]+)", re.IGNORECASE)
_FORBIDDEN_JS_RE = re.compile(
    r"\b(fetch|XMLHttpRequest|eval|import|navigator)\s*\(|"
    r"document\s*\.\s*cookie|"
    r"\b(localStorage|sessionStorage|location|parent|top)\b|"
    r"\binnerHTML\b",
    re.IGNORECASE,
)


class HTMLSafetyError(ValueError):
    """Raised when generated HTML contains unsafe constructs."""


def validate_generated_html(html: str, *, allow_chart_scripts: bool = False) -> str:
    """Validate generated HTML and return it unchanged if it is safe enough."""
    checks = [
        (_BLOCKED_TAG_RE, "Blocked active/form/embed tag"),
        (_EVENT_ATTR_RE, "Inline event handler attributes are not allowed"),
        (_BAD_SCHEME_RE, "javascript:/vbscript: URLs are not allowed"),
        (_BAD_DATA_HTML_RE, "data:text/html URLs are not allowed"),
        (_META_HTTP_EQUIV_RE, "meta http-equiv is not allowed"),
        (_STYLE_DANGER_RE, "Dangerous CSS pattern is not allowed"),
    ]
    for pattern, message in checks:
        if pattern.search(html):
            raise HTMLSafetyError(message)

    _validate_scripts(html, allow_chart_scripts=allow_chart_scripts)
    return html


def _validate_scripts(html: str, *, allow_chart_scripts: bool) -> None:
    for match in _SCRIPT_RE.finditer(html):
        attrs = match.group("attrs") or ""
        body = (match.group("body") or "").strip()
        src = _script_src(attrs)

        if not allow_chart_scripts:
            raise HTMLSafetyError("Scripts are only allowed for chart render paths")

        if src is not None:
            if src != CHARTJS_CDN:
                raise HTMLSafetyError(f"Script source is not allowed: {src}")
            if body:
                raise HTMLSafetyError("External script tags must not include inline body")
            continue

        if _FORBIDDEN_JS_RE.search(body):
            raise HTMLSafetyError("Inline chart script contains a blocked JavaScript pattern")
        if "new Chart" not in body and ".Chart" not in body:
            raise HTMLSafetyError("Inline scripts must only initialize Chart.js")


def _script_src(attrs: str) -> str | None:
    match = _SRC_RE.search(attrs)
    if match is None:
        return None
    return match.group("quoted") or match.group("bare")
