"""Template tags and filters for localized course rendering."""

import html
import json
import re

from django import template
from django.utils.safestring import mark_safe

from core.i18n import DEFAULT_LANGUAGE, get_translations
from core.markdown_utils import render_theory_markdown

register = template.Library()


@register.simple_tag
def loc(obj, field_prefix: str, lang: str = DEFAULT_LANGUAGE) -> str:
    """Return localized field value from a model implementing `get_localized`."""
    if obj is None:
        return ''
    return obj.get_localized(field_prefix, lang)


@register.simple_tag
def topic_display_title(topic, lang: str = DEFAULT_LANGUAGE) -> str:
    """Return 'Тема №N: Title' / 'N-mavzu: Title' / 'N-tema: Title'."""
    if topic is None:
        return ''
    return topic.get_display_title(lang)


@register.simple_tag
def topic_number_label(topic, lang: str = DEFAULT_LANGUAGE) -> str:
    """Return localized topic number badge (e.g., 'Тема №1')."""
    if topic is None:
        return ''
    return topic.get_number_label(lang)


@register.simple_tag
def stage_display_title(stage, lang: str = DEFAULT_LANGUAGE) -> str:
    """Return localized stage title with number."""
    if stage is None:
        return ''
    return stage.get_display_title(lang)


@register.simple_tag
def render_theory(text: str, lang: str = DEFAULT_LANGUAGE) -> str:
    """Render stage theory Markdown into safe HTML with code copy buttons."""
    t = get_translations(lang)
    return render_theory_markdown(text, copy_label=t['copy_code'])


@register.filter
def get_item(mapping, index):
    """Safely index a list or dict inside templates."""
    try:
        return mapping[index]
    except (KeyError, IndexError, TypeError):
        return ''


@register.filter
def to_json(value):
    """Serialize a Python dict/list safely for embedding inside <script type='application/json'>."""
    if value is None:
        return mark_safe('{}')
    raw = json.dumps(value, ensure_ascii=False).replace('</', '<\\/')
    return mark_safe(raw)


_INLINE_CODE_RE = re.compile(r'`([^`]+)`')


@register.filter
def format_inline_code(value):
    """Escape HTML, convert inline backticks `code` into <code> elements, and preserve newlines."""
    if not value:
        return ''
    escaped = html.escape(str(value))
    formatted = _INLINE_CODE_RE.sub(r'<code class="inline-code">\1</code>', escaped)
    formatted = formatted.replace('\r\n', '\n').replace('\n', '<br>')
    return mark_safe(formatted)
