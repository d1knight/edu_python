"""Forms for registration, phone-based login, and profile management."""

from __future__ import annotations

from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import UserCreationForm

from accounts.models import User, is_valid_phone, normalize_phone
from core.i18n import DEFAULT_LANGUAGE, LANGUAGE_CHOICES, get_translations


class RegisterForm(UserCreationForm):
    """Student registration form using phone number as unique login."""

    phone = forms.CharField(max_length=20)
    first_name = forms.CharField(max_length=100)
    last_name = forms.CharField(max_length=100)
    avatar = forms.ImageField(required=False)

    class Meta:
        model = User
        fields = ('phone', 'first_name', 'last_name', 'avatar', 'password1', 'password2')

    def __init__(self, *args, lang: str = DEFAULT_LANGUAGE, **kwargs):
        self.lang = lang
        self.t = get_translations(lang)
        super().__init__(*args, **kwargs)
        self.fields['phone'].label = self.t['phone_label']
        self.fields['phone'].widget.attrs.update({
            'placeholder': self.t['phone_placeholder'],
            'autocomplete': 'tel',
        })
        self.fields['first_name'].label = self.t['first_name_label']
        self.fields['last_name'].label = self.t['last_name_label']
        self.fields['avatar'].label = self.t['avatar_label']
        self.fields['password1'].label = self.t['password_label']
        self.fields['password2'].label = self.t['password_confirm_label']
        for name, field in self.fields.items():
            css = 'form-input' if name != 'avatar' else 'form-file-input'
            field.widget.attrs.setdefault('class', css)

    def clean_phone(self) -> str:
        raw = self.cleaned_data.get('phone', '')
        normalized = normalize_phone(raw)
        if not is_valid_phone(normalized):
            raise forms.ValidationError(self.t['phone_invalid_error'])
        if User.objects.filter(phone=normalized).exists():
            raise forms.ValidationError(self.t['phone_exists_error'])
        return normalized

    def save(self, commit: bool = True) -> User:
        user = super().save(commit=False)
        user.phone = self.cleaned_data['phone']
        user.first_name = self.cleaned_data['first_name'].strip()
        user.last_name = self.cleaned_data['last_name'].strip()
        user.preferred_language = self.lang
        user.has_full_access = False
        user.access_from_topic = None
        user.access_to_topic = None
        if commit:
            user.save()
        return user


class LoginForm(forms.Form):
    """Phone + password login form."""

    phone = forms.CharField(max_length=20)
    password = forms.CharField(widget=forms.PasswordInput)

    def __init__(self, request=None, *args, lang: str = DEFAULT_LANGUAGE, **kwargs):
        self.request = request
        self.lang = lang
        self.t = get_translations(lang)
        self.user_cache = None
        super().__init__(*args, **kwargs)
        self.fields['phone'].label = self.t['phone_label']
        self.fields['phone'].widget.attrs.update({
            'class': 'form-input',
            'placeholder': self.t['phone_placeholder'],
            'autocomplete': 'tel',
        })
        self.fields['password'].label = self.t['password_label']
        self.fields['password'].widget.attrs.update({
            'class': 'form-input',
            'autocomplete': 'current-password',
        })

    def clean(self):
        cleaned_data = super().clean()
        raw_phone = cleaned_data.get('phone', '')
        password = cleaned_data.get('password', '')
        normalized = normalize_phone(raw_phone)
        if not normalized or not password:
            return cleaned_data

        self.user_cache = authenticate(self.request, username=normalized, password=password)
        if self.user_cache is None:
            raise forms.ValidationError(self.t['invalid_credentials'])
        if not self.user_cache.is_active:
            raise forms.ValidationError(self.t['invalid_credentials'])
        return cleaned_data

    def get_user(self) -> User | None:
        return self.user_cache


class ProfileForm(forms.ModelForm):
    """Student profile editing form."""

    preferred_language = forms.ChoiceField(choices=LANGUAGE_CHOICES)

    class Meta:
        model = User
        fields = ('first_name', 'last_name', 'avatar', 'preferred_language')

    def __init__(self, *args, lang: str = DEFAULT_LANGUAGE, **kwargs):
        self.t = get_translations(lang)
        super().__init__(*args, **kwargs)
        self.fields['first_name'].label = self.t['first_name_label']
        self.fields['last_name'].label = self.t['last_name_label']
        self.fields['avatar'].label = self.t['avatar_label']
        self.fields['preferred_language'].label = self.t['language_label']
        for name, field in self.fields.items():
            css = 'form-input' if name != 'avatar' else 'form-file-input'
            field.widget.attrs.setdefault('class', css)
