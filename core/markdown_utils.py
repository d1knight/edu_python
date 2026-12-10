"""Safe Markdown rendering for stage theory with code copy controls."""

from __future__ import annotations

import html
import re

import markdown
from django.utils.safestring import mark_safe

_PRE_CODE_RE = re.compile(
    r'<pre><code(?: class="language-([a-zA-Z0-9_+-]+)")?>(.*?)</code></pre>',
    re.DOTALL,
)


def render_theory_markdown(text: str, copy_label: str = 'Copy') -> str:
    """Escape raw HTML, render Markdown, and wrap fenced code blocks with Copy UI."""
    if not text:
        return ''
    escaped = html.escape(text, quote=False)
    rendered = markdown.markdown(
        escaped,
        extensions=['fenced_code', 'tables', 'nl2br'],
    )

    def _replace_code_block(match: re.Match) -> str:
        language = match.group(1) or 'python'
        code_body = match.group(2)
        safe_copy = html.escape(copy_label)
        return (
            '<div class="code-block-wrapper">'
            '<div class="code-block-header">'
            f'<span class="code-lang-badge">{html.escape(language)}</span>'
            f'<button type="button" class="copy-code-btn" data-copy-code>{safe_copy}</button>'
            '</div>'
            f'<pre><code class="language-{html.escape(language)}">{code_body}</code></pre>'
            '</div>'
        )

    wrapped = _PRE_CODE_RE.sub(_replace_code_block, rendered)
    return mark_safe(wrapped)
