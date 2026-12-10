"""Middleware to resolve and persist the active UI/course language."""

from core.i18n import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES


class LanguageMiddleware:
    """Attach `request.lang` from session or authenticated user profile."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        lang = request.session.get('lang')
        if lang not in SUPPORTED_LANGUAGES:
            user = getattr(request, 'user', None)
            if user is not None and user.is_authenticated:
                user_lang = getattr(user, 'preferred_language', None)
                lang = user_lang if user_lang in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE
                request.session['lang'] = lang
            else:
                lang = DEFAULT_LANGUAGE
        request.lang = lang
        return self.get_response(request)
