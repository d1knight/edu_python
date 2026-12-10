"""Context processors injecting translations and global course progress."""

from core.i18n import DEFAULT_LANGUAGE, LANGUAGE_OPTIONS, get_translations


def i18n_context(request):
    """Provide `lang`, `t`, `language_options`, and `global_course_progress`."""
    lang = getattr(request, 'lang', DEFAULT_LANGUAGE)
    context = {
        'lang': lang,
        't': get_translations(lang),
        'language_options': LANGUAGE_OPTIONS,
        'global_course_progress': None,
    }
    user = getattr(request, 'user', None)
    if user is not None and user.is_authenticated:
        from courses.services import get_course_progress

        context['global_course_progress'] = get_course_progress(user)
    return context
