"""Authentication and student profile views."""

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from accounts.forms import LoginForm, ProfileForm, RegisterForm
from core.i18n import DEFAULT_LANGUAGE, get_translations


@require_http_methods(['GET', 'POST'])
def register_view(request):
    """Register a new student account (starts with zero topic access)."""
    if request.user.is_authenticated:
        return redirect('courses:dashboard')
    lang = getattr(request, 'lang', DEFAULT_LANGUAGE)
    form = RegisterForm(request.POST or None, request.FILES or None, lang=lang)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        login(request, user)
        request.session['lang'] = user.preferred_language
        return redirect('courses:dashboard')
    return render(request, 'accounts/register.html', {'form': form})


@require_http_methods(['GET', 'POST'])
def login_view(request):
    """Log in using normalized phone number and password."""
    if request.user.is_authenticated:
        return redirect('courses:dashboard')
    lang = getattr(request, 'lang', DEFAULT_LANGUAGE)
    form = LoginForm(request, request.POST or None, lang=lang)
    if request.method == 'POST' and form.is_valid():
        user = form.get_user()
        login(request, user)
        request.session['lang'] = user.preferred_language
        next_url = request.GET.get('next') or 'courses:dashboard'
        return redirect(next_url)
    return render(request, 'accounts/login.html', {'form': form})


@require_http_methods(['POST', 'GET'])
def logout_view(request):
    """Log out the current user."""
    logout(request)
    return redirect('accounts:login')


@login_required
@require_http_methods(['GET', 'POST'])
def profile_view(request):
    """View and update profile info, avatar, and preferred language."""
    lang = getattr(request, 'lang', DEFAULT_LANGUAGE)
    t = get_translations(lang)
    form = ProfileForm(request.POST or None, request.FILES or None, instance=request.user, lang=lang)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        request.session['lang'] = user.preferred_language
        messages.success(request, get_translations(user.preferred_language)['profile_saved_msg'])
        return redirect('accounts:profile')
    return render(
        request,
        'accounts/profile.html',
        {
            'form': form,
            'access_summary': request.user.get_access_summary(lang),
        },
    )
