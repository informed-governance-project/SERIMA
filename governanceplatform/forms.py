import logging
import secrets
import string

from captcha.fields import CaptchaField
from django import forms
from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordResetForm, UserChangeForm
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.template import loader
from django.utils import translation
from django.utils.translation import get_language_info, ngettext
from django.utils.translation import gettext_lazy as _
from parler.forms import TranslatableModelForm
from unfold.widgets import UnfoldAdminPasswordWidget

from .connectors.registry import connector_type_choices
from .email import Base64EmailMultiAlternatives
from .globals import API_ELIGIBLE_ROLES, FUNCTIONALITY_ELIGIBLE_ROLES
from .helpers import render_to_text_multi_languages, strip_control_characters
from .models import APIModuleAccess, Observer, ObserverConnector

User = get_user_model()
logger = logging.getLogger("django.contrib.auth")


class CustomUserChangeForm(UserChangeForm):
    password = None

    first_name = forms.CharField(
        label=_("First name"),
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "given-name"}),
    )
    last_name = forms.CharField(
        label=_("Last name"),
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "family-name"}),
    )
    phone_number = forms.CharField(
        label=_("Phone number"),
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "tel"}),
    )
    # Disabled, so Django ignores any posted value and keeps the stored one.
    email = forms.CharField(
        label=_("Email address"),
        disabled=True,
        required=True,
        widget=forms.EmailInput(),
        help_text=_(
            "Your email address is also your login. To change it, contact your administrator: "
            "you will then receive a link at the new address to set a new password and set up 2FA again."
        ),
    )

    role = forms.CharField(
        label=_("Role"),
        disabled=True,
        required=False,
        widget=forms.TextInput(attrs={"readonly": "readonly"}),
    )

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "phone_number", "role")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        group_names = [group.name for group in self.instance.groups.all()]

        if not group_names:
            del self.fields["role"]
        else:
            role = ", ".join(group_names)
            self.fields["role"].initial = role

    def clean(self):
        cleaned_data = super().clean()

        # Validate groups
        self.validate_groups(cleaned_data)

        return cleaned_data

    def validate_groups(self, cleaned_data):
        actual_group_names = {group.name for group in self.instance.groups.all()}
        form_group_names = set(cleaned_data.get("role", "").split(", "))
        if form_group_names != actual_group_names:
            raise forms.ValidationError("Groups cannot be modified.")


class SelectCompany(forms.Form):
    select_company = forms.ModelChoiceField(queryset=None, required=True, label="Company")

    def __init__(self, *args, **kwargs):
        companies = kwargs.pop("companies")
        super().__init__(*args, **kwargs)

        self.fields["select_company"].queryset = companies.order_by("name")


class CustomPasswordResetForm(PasswordResetForm):
    captcha = CaptchaField()
    email = forms.EmailField(
        label=_("Email"),
        max_length=254,
        required=True,
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )

    honeypot_name = ""

    def __init__(self, *args, **kwargs):
        self.request = kwargs.pop("request", None)
        require_captcha = kwargs.pop("require_captcha", True)
        # A reset an administrator starts goes to a user whose language is unknown: its subject is in the
        # platform's language and its body in every language, rather than in the administrator's.
        self.subject_language: str | None = kwargs.pop("subject_language", None)
        self.body_in_all_languages: bool = kwargs.pop("body_in_all_languages", False)
        super().__init__(*args, **kwargs)

        # The captcha proves a human triggered the request. When the reset email
        # is dispatched internally (e.g. right after registration) that has
        # already been verified, so skip it — the captcha is single-use and
        # cannot be re-validated here anyway.
        if not require_captcha:
            del self.fields["captcha"]

        if self.request:
            # get the name of the field
            name = self.request.session.get("honeypot_field_name")

            # if there is no name create a new one
            if not name:
                name = f"field_{secrets.token_hex(4)}"
                self.request.session["honeypot_field_name"] = name

            self.honeypot_name = name

            self.fields[name] = forms.CharField(
                required=False,
                widget=forms.TextInput(),
            )

    def clean(self):
        cleaned_data = super().clean()

        value = cleaned_data.get(self.honeypot_name)

        if value:
            raise forms.ValidationError("Invalid submission.")

        return cleaned_data

    def send_mail(
        self,
        subject_template_name,
        email_template_name,
        context,
        from_email,
        to_email,
        html_email_template_name=None,
    ):
        """
        Send a django.core.mail.EmailMultiAlternatives to `to_email`.
        """
        if self.subject_language:
            with translation.override(self.subject_language):
                subject = loader.render_to_string(subject_template_name, context)
        else:
            subject = loader.render_to_string(subject_template_name, context)
        # Email subject *must not* contain newlines
        subject = "".join(subject.splitlines())
        if self.body_in_all_languages:
            body = render_to_text_multi_languages(email_template_name, context)
        else:
            body = loader.render_to_string(email_template_name, context)

        email_message = Base64EmailMultiAlternatives(subject, body, from_email, [to_email])
        if html_email_template_name is not None:
            html_email = loader.render_to_string(html_email_template_name, context)
            email_message.attach_alternative(html_email, "text/html")

        try:
            email_message.send()
        except Exception:
            logger.exception("Failed to send password reset email to %s", context["user"].pk)


class RegistrationForm(forms.ModelForm):
    captcha = CaptchaField()
    accept_terms = forms.BooleanField(
        label=_("I acknowledge and agree to the"),
        error_messages={"required": _("Accepting the Terms of Use is required for registration.")},
    )
    email = forms.CharField(widget=forms.TextInput(attrs={"autocomplete": "email"}))
    first_name = forms.CharField(widget=forms.TextInput(attrs={"autocomplete": "given-name", "title": _("First name")}))
    last_name = forms.CharField(widget=forms.TextInput(attrs={"autocomplete": "family-name", "title": _("Last name")}))
    field_order = (
        "email",
        "last_name",
        "first_name",
        "accept_terms",
        "captcha",
    )
    honeypot_name = ""

    def __init__(self, *args, **kwargs):
        self.request = kwargs.pop("request", None)
        super().__init__(*args, **kwargs)

        if self.request:
            # get the name of the field
            name = self.request.session.get("honeypot_field_name")

            # if there is no name create a new one
            if not name:
                name = f"field_{secrets.token_hex(4)}"
                self.request.session["honeypot_field_name"] = name

            self.honeypot_name = name

            self.fields[name] = forms.CharField(
                required=False,
                widget=forms.TextInput(),
            )

    @staticmethod
    def generate_temporary_password(length=24):
        chars = string.ascii_letters + string.digits + "!@#$%^&*()-_=+"
        return "".join(secrets.choice(chars) for _ in range(length))

    def save(self, commit=True):
        user = super().save(commit=False)
        temp_password = self.generate_temporary_password()
        user.set_password(temp_password)
        user.email_verified = False
        if commit:
            user.save()
        return user

    def clean(self):
        cleaned_data = super().clean()

        value = cleaned_data.get(self.honeypot_name)

        if value:
            raise forms.ValidationError("Invalid submission.")

        return cleaned_data

    def clean_email(self):
        email = self.cleaned_data.get("email").lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError(_("There is an issue, please verify your e-mail"))
        return email

    class Meta:
        model = User
        fields = (
            "email",
            "last_name",
            "first_name",
            "accept_terms",
        )


class CustomTranslatableAdminForm(TranslatableModelForm):
    FALLBACK_LANGUAGE = settings.PARLER_DEFAULT_LANGUAGE_CODE

    def clean(self):
        cleaned_data = super().clean()
        if self.instance.pk and self.FALLBACK_LANGUAGE not in self.data:
            if not self.instance.has_translation(self.FALLBACK_LANGUAGE):
                self.add_default_translation_error()
        elif self.FALLBACK_LANGUAGE not in self.data:
            self.add_default_translation_error()

        self.check_translation_duplication_entry()

        return cleaned_data

    def add_default_translation_error(self):
        language_info = get_language_info(self.FALLBACK_LANGUAGE)
        fallback_language_name = language_info["name_translated"]
        error_message = _("Default language translation (%(fallback_language_name)s) is missing. Please add it before saving.")
        self.add_error(
            None,
            ValidationError(error_message, params={"fallback_language_name": fallback_language_name}),
        )

    def check_translation_duplication_entry(self):
        forms_to_check = ["QuestionCategoryForm"]
        if self.__class__.__name__ not in forms_to_check:
            return

        model = self._meta.model._parler_meta.root_model
        current_language = self.instance.get_current_language()
        duplicate_translations = model.objects.filter(**self.cleaned_data, language_code=current_language)

        if duplicate_translations.exists():
            error_message = _("This %(model)s already exists.") % {"model": self.instance._meta.verbose_name.lower()}
            self.add_error(
                None,
                ValidationError(error_message),
            )


class RegulatorUserCompanyForm(forms.ModelForm):
    """The operator form of a regulator user, whose sectors field lists only their own sectors (#944)."""

    own_sector_ids: list[int] = []

    def clean_sectors(self):
        selected = self.cleaned_data["sectors"]
        if self.instance.pk is None:
            if not selected:
                raise ValidationError(_("Select at least one of your sectors: otherwise you will not see this operator after saving."))
            return selected
        # Kept in the value saved rather than added back afterwards: removing a sector from an
        # operator deletes its reporting data for that sector (reporting/signals.py).
        return selected | self.instance.sectors.exclude(id__in=self.own_sector_ids)


class UserAdminForm(forms.ModelForm):
    def clean_email(self):
        # User.save() lowercases the email, so the unique check has to see the lowercased value or a
        # case variant of an existing address passes the form and fails on the database constraint.
        return self.cleaned_data["email"].lower()


class TermsAcceptanceForm(forms.Form):
    accept = forms.BooleanField(label=_("I acknowledge and agree to the"))


class ContactForm(forms.Form):
    firstname = forms.CharField(max_length=150, required=True)
    lastname = forms.CharField(max_length=150, required=True)
    phone = forms.CharField(max_length=30, required=False)
    email = forms.EmailField(max_length=254, required=True, disabled=True)
    message = forms.CharField(widget=forms.Textarea, required=True)
    terms_accepted = forms.BooleanField(
        label=_("I agree that my personal data may be used for communication purposes."),
        required=True,
        error_messages={"required": "You must accept the use of your personal data."},
    )

    def __init__(self, *args, **kwargs):
        user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)
        if user:
            self.fields["firstname"].initial = user.first_name
            self.fields["lastname"].initial = user.last_name
            self.fields["email"].initial = user.email
            self.fields["email"].disabled = True
            self.fields["phone"].initial = user.phone_number


class ObserverAdminForm(CustomTranslatableAdminForm):
    allowed_connector_types = forms.MultipleChoiceField(
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label=_("Available connectors"),
        help_text=_("Connector types this observer is allowed to use."),
    )

    class Meta:
        model = Observer
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["allowed_connector_types"].choices = connector_type_choices()


class ObserverConnectorAdminForm(forms.ModelForm):
    class Meta:
        model = ObserverConnector
        fields = ["observer", "connector_type", "name", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        instance = self.instance if self.instance and self.instance.pk else None
        if not instance:
            return

        for field_name in self.fields:
            if field_name.startswith("config__"):
                config_key = field_name.removeprefix("config__")
                self.initial[field_name] = instance.config.get(config_key, self.fields[field_name].initial)

        if "secret" in self.fields and instance.secret:
            # render_value shows the masked placeholder below, which save() recognises.
            self.fields["secret"].widget = UnfoldAdminPasswordWidget(render_value=True)
            self.fields["secret"].help_text = _(
                "A secret is already set. To remove it, clear the field and save. To update it, enter a new one."
            )
            self.initial["secret"] = "*" * len(instance.secret)

    def clean(self):
        cleaned_data = super().clean()
        if self.instance and self.instance.pk:
            self.instance.config = {
                name.removeprefix("config__"): value for name, value in cleaned_data.items() if name.startswith("config__")
            }
        return cleaned_data

    def save(self, commit=True):
        obj = super().save(commit=False)
        if "secret" in self.fields:
            val = self.cleaned_data.get("secret")
            if val:
                if set(val) != {"*"}:
                    obj.secret = val  # use the encrypting setter
            else:
                obj.secret = None
        if commit:
            obj.save()
        return obj


class FunctionalityAdminForm(CustomTranslatableAdminForm):
    confirm_deactivation = forms.BooleanField(
        label=_("Switch off despite ongoing incidents"),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Users with view-only permission get a form whose fields are all read-only, so roles is absent.
        if "roles" not in self.fields:
            return
        # On the add form the type is not chosen yet, so offer every role eligible for some functionality.
        eligible_roles = FUNCTIONALITY_ELIGIBLE_ROLES.get(self.instance.type) or {
            role for roles in FUNCTIONALITY_ELIGIBLE_ROLES.values() for role in roles
        }
        self.fields["roles"].queryset = Group.objects.filter(name__in=eligible_roles).order_by("name")

    def clean(self):
        cleaned_data = super().clean()
        eligible_roles = FUNCTIONALITY_ELIGIBLE_ROLES.get(cleaned_data.get("type"), [])
        not_eligible = [role.name for role in cleaned_data.get("roles", []) if role.name not in eligible_roles]
        if not_eligible:
            self.add_error(
                "roles",
                ValidationError(
                    _("These roles cannot access this functionality: %(roles)s"),
                    params={"roles": ", ".join(not_eligible)},
                ),
            )
        self.check_incidents_deactivation(cleaned_data)
        return cleaned_data

    def check_incidents_deactivation(self, cleaned_data):
        switched_off = self.instance.pk and self.instance.is_active and cleaned_data.get("is_active") is False
        if self.instance.type != "incidents" or not switched_off or cleaned_data.get("confirm_deactivation"):
            return
        ongoing = apps.get_model("incidents", "Incident").objects.filter(incident_status="GOING").count()
        if ongoing:
            self.add_error(
                "is_active",
                ValidationError(
                    ngettext(
                        "%(count)d incident is ongoing. Its deadlines and e-mails keep running while operators can no "
                        "longer act on it. Tick the confirmation to switch incident notification off anyway.",
                        "%(count)d incidents are ongoing. Their deadlines and e-mails keep running while operators can no "
                        "longer act on them. Tick the confirmation to switch incident notification off anyway.",
                        ongoing,
                    ),
                    params={"count": ongoing},
                ),
            )


class APIModuleAccessAdminForm(forms.ModelForm):
    class Meta:
        model = APIModuleAccess
        fields = ("roles",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Users with view-only permission get a form whose fields are all read-only, so roles is absent.
        if "roles" not in self.fields:
            return
        # Each row's module is fixed by the migration, so only its eligible roles are offered; any other is an invalid choice.
        self.fields["roles"].queryset = Group.objects.filter(name__in=API_ELIGIBLE_ROLES[self.instance.module]).order_by("name")


class FreeTextField(forms.CharField):
    """A CharField that drops the invisible control characters pasted along with text from Word or PDFs."""

    def to_python(self, value):
        if isinstance(value, str):
            value = strip_control_characters(value)
        return super().to_python(value)
