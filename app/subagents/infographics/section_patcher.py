"""Section patcher for infographic HTML.

Every renderer wraps each editable node in comment markers:
    <!-- §step-1§ -->
    <div ... data-section-id="step-1" data-editable="true">
        <p>Node text</p>
    </div>
    <!-- §/step-1§ -->

patch_section_text() finds a section by its ID and replaces the <p> content.
No HTML parser needed — we control the structure precisely.
"""

from __future__ import annotations

import html
import re


def patch_section_text(
    html_content: str,
    section_id: str,
    new_text: str,
) -> tuple[str, bool]:
    """Replace the <p> content of a named section.

    Args:
        html_content: The full HTML string of the infographic.
        section_id:   The section marker (e.g. "step-1", "row-3", "node-2").
        new_text:     Plain text to write into the section's <p> tag.

    Returns:
        (patched_html, was_found) — was_found is False if the section_id
        does not exist in the document.
    """
    safe_id = re.escape(section_id)

    # Find the block between the comment markers
    block_re = re.compile(
        rf"<!-- §{safe_id}§ -->(.*?)<!-- §/{safe_id}§ -->",
        re.DOTALL,
    )
    match = block_re.search(html_content)
    if not match:
        return html_content, False

    inner = match.group(1)

    # Replace the first <p>…</p> inside the block with the new text
    p_re = re.compile(r"(<p>)(.*?)(</p>)", re.DOTALL)
    escaped = html.escape(new_text)
    new_inner = p_re.sub(rf"\g<1>{escaped}\g<3>", inner, count=1)

    # Reconstruct the full section
    new_block = f"<!-- §{section_id}§ -->{new_inner}<!-- §/{section_id}§ -->"
    patched = html_content[: match.start()] + new_block + html_content[match.end() :]
    return patched, True


def list_section_ids(html_content: str) -> list[str]:
    """Return all section IDs present in an infographic HTML file."""
    return re.findall(r"<!-- §([\w-]+)§ -->", html_content)
