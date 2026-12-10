"""Views for language switching."""

from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme

from core.i18n import SUPPORTED_LANGUAGES


def set_language(request):
    """Switch active language (kaa / uz / ru) and persist in session and user profile."""
    lang = request.POST.get('lang') or request.GET.get('lang')
    if lang in SUPPORTED_LANGUAGES:
        request.session['lang'] = lang
        if request.user.is_authenticated and request.user.preferred_language != lang:
            request.user.preferred_language = lang
            request.user.save(update_fields=['preferred_language'])

    next_url = (
        request.POST.get('next')
        or request.GET.get('next')
        or request.META.get('HTTP_REFERER')
        or '/'
    )
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        next_url = '/'
    return redirect(next_url)
