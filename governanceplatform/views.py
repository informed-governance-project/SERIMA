import json
from collections import OrderedDict
from typing import TYPE_CHECKING

from celery.result import AsyncResult
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.contrib.auth.views import PasswordResetConfirmView, PasswordResetView
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.db.models.functions import Now
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_http_methods
from django_otp.decorators import otp_required

from selfregistration.access_control import is_sr_regulator, is_sr_reviewer
from selfregistration.views import company_confirmation

from .async_pdf import forget_pdf_task, get_pdf_task
from .context_processors import newcomer_modules, user_modules
from .decorators import check_user_is_correct
from .forms import (
    ContactForm,
    CustomPasswordResetForm,
    CustomUserChangeForm,
    RegistrationForm,
    SelectCompany,
    TermsAcceptanceForm,
)
from .globals import CLIENT_PREFERENCE_ASPECTS, LIST_PREFERENCE_PAGES, SIGNUP_ROLE
from .helpers import (
    celery_health_check,
    clean_client_preference,
    is_user_operator,
    is_user_regulator,
    render_error_messages,
    set_preference,
)
from .permissions import set_operator_admin_permissions, set_operator_user_permissions

if TYPE_CHECKING:
    from uuid import UUID


OPEN_MODULE_PARAMETER = "module"


def index(request):
    if not request.user.is_authenticated:
        return render(request, "home/index.html", {"modules": newcomer_modules(), "open_module_parameter": OPEN_MODULE_PARAMETER})
    return user_home(request)


@check_user_is_correct
def user_home(request):
    modules = user_modules(request)["user_modules"]
    confirmation = company_confirmation(request)
    requested = request.GET.get(OPEN_MODULE_PARAMETER)
    # Set by the logged-out homepage's card: checked here, so an account without that module lands home rather than on a 404.
    if requested in {module["type"] for module in modules}:
        return redirect(requested)
    # With a single module the choice page adds a click and nothing else, unless it must ask for the company first.
    if len(modules) == 1 and not confirmation.get("sr_confirm_open"):
        return redirect(modules[0]["type"])
    return render(request, "home/index.html", {"modules": modules, **confirmation})


@login_required
@check_user_is_correct
def logout_view(request):
    logout(request)
    return redirect("index")


@login_required
@check_user_is_correct
def edit_account(request):
    user = request.user
    if request.method == "POST":
        form = CustomUserChangeForm(request.POST, instance=user)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                _("The account has successfully been saved."),
            )
    else:
        form = CustomUserChangeForm(instance=user)
    return render(request, "account/edit.html", {"form": form})


def terms(request):
    return render(request, "home/terms.html")


def accessibility(request):
    return render(request, "home/accessibility.html")


def privacy(request):
    return render(request, "home/privacy_policy.html")


def cookies(request):
    context = {"cb_settings": settings.COOKIEBANNER}
    return render(request, "home/cookies_policy.html", context)


def sitemap(request):
    user = request.user
    available_modules = user_modules(request)["user_modules"]
    modules = OrderedDict(
        {
            _("Home"): [
                {"name": _("Terms of service"), "url": reverse("terms")},
                {"name": _("Cookies policy"), "url": reverse("cookies")},
                {"name": _("Accessibility statement"), "url": reverse("accessibility")},
            ],
            _("Account"): [
                {"name": _("Login"), "url": reverse("login")},
                {"name": _("Create account"), "url": reverse("registration")},
            ],
        }
    )

    if user.is_authenticated:
        modules[_("Home")].append({"name": _("Contact"), "url": reverse("contact")})
        if user.is_staff:
            modules[_("Home")].append({"name": _("Settings"), "url": reverse("admin:index")})

        modules[_("Account")] = [
            {"name": _("Account management"), "url": reverse("edit_account")},
            {"name": _("Account security"), "url": reverse("two_factor:profile")},
            {"name": _("Change password"), "url": reverse("password_change")},
            {"name": _("Log out"), "url": reverse("logout")},
        ]

        for a_module in available_modules:
            type_module = a_module["type"]
            if type_module == "incidents":
                incidents_pages = [
                    {"name": _("Overview"), "url": reverse("incidents")},
                    {"name": _("Report an incident"), "url": reverse("declaration")},
                ]
                if is_user_regulator(user):
                    incidents_pages.append(
                        {
                            "name": _("My reported incidents"),
                            "url": reverse("regulator_incidents"),
                        }
                    )
                modules[_("Incident notification")] = incidents_pages

            if type_module == "securityobjectives":
                securityobjectives_pages = [
                    {"name": _("Dashboard"), "url": reverse("securityobjectives")},
                ]

                modules[_("Security objectives")] = securityobjectives_pages

            if type_module == "reporting" and is_user_regulator(user):
                reporting_pages = [
                    {"name": _("Dashboard"), "url": reverse("reporting")},
                ]

                modules[_("Reporting")] = reporting_pages

            if type_module == "selfregistration":
                register_page = {"name": _("Register data"), "url": reverse("selfregistration_register_data")}
                if is_sr_reviewer(user):
                    modules[_("Self-registration")] = [
                        register_page,
                        {"name": _("Dashboard"), "url": reverse("selfregistration")},
                        {"name": _("Administration"), "url": reverse("admin:app_list", args=["selfregistration"])},
                    ]
                elif is_sr_regulator(user):
                    modules[_("Self-registration")] = [register_page]
                elif is_user_operator(user) or user.in_group("IncidentUser"):
                    modules[_("Self-registration")] = [{"name": _("Overview"), "url": reverse("selfregistration")}]

    context = {"modules": modules}
    return render(request, "home/sitemap.html", context)


def registration_view(request):
    context = {}
    user = request.user
    if user.is_authenticated:
        return redirect("index")
    if request.method == "POST":
        form = RegistrationForm(request.POST, request=request)
        if form.is_valid():
            user = form.save()
            user.accepted_terms = True
            user.accepted_terms_date = Now()
            user.save()
            new_group = Group.objects.get_or_create(name=SIGNUP_ROLE)[0]
            user.groups.add(new_group)

            # Send password reset email
            reset_form = CustomPasswordResetForm({"email": user.email}, require_captcha=False)
            if reset_form.is_valid():
                reset_form.save(
                    request=request,
                    use_https=request.is_secure(),
                    email_template_name="registration/password_reset_email.html",
                    subject_template_name="registration/password_reset_subject.txt",
                )

            messages.success(
                request,
                _(
                    "Account created. A password reset email has been sent. Please check your inbox to set your password.",
                ),
            )

            return redirect("login")
        context["form"] = form

    else:
        form = RegistrationForm(request=request)
        context = {
            "form": form,
            "honeypot_field_name": request.session.get("honeypot_field_name"),
        }
    return render(request, "registration/signup.html", context)


def select_company(request):
    if request.method == "POST":
        form = SelectCompany(
            request.POST,
            companies=request.user.companies.filter(companyuser__approved=True).distinct(),
        )

        if form.is_valid() and request.user.is_authenticated:
            user = request.user
            company_id = form.cleaned_data["select_company"].id
            user_company = user.companyuser_set.filter(company__id=company_id, approved=True)
            if not user_company.exists():
                messages.error(request, "The select company is not linked to the account.")
                return logout_view(request)

            request.session["company_in_use"] = company_id
            is_administrator = user_company.filter(is_company_administrator=True).exists()
            if is_administrator:
                set_operator_admin_permissions(user)
            else:
                set_operator_user_permissions(user)

            next_url = request.get_full_path()
            if not url_has_allowed_host_and_scheme(next_url, allowed_hosts=None):
                raise Http404()
            return redirect(next_url)

    else:
        form = SelectCompany(
            companies=request.user.companies.filter(companyuser__approved=True).distinct(),
        )

    return render(request, "registration/select_company.html", {"form": form})


@login_required
@check_user_is_correct
def accept_terms(request):
    if request.method == "POST":
        form = TermsAcceptanceForm(request.POST)
        if form.is_valid():
            request.user.accepted_terms = True
            request.user.accepted_terms_date = Now()
            request.user.save()
            return redirect("index")  # Redirect after accepting terms
    else:
        form = TermsAcceptanceForm()

    return render(request, "modals/accept_terms.html", {"form": form})


@login_required
def contact(request):
    user = request.user
    context = {}
    context["regulator"] = settings.REGULATOR_CONTACT
    if request.method == "POST":
        form = ContactForm(request.POST, user=user)

        if form.is_valid() and request.user.is_authenticated:
            # send email
            message = form.cleaned_data["message"]
            firstname = form.cleaned_data["firstname"]
            lastname = form.cleaned_data["lastname"]
            phone = form.cleaned_data["phone"]
            email = form.cleaned_data["email"]
            full_message = f"Nom : {firstname} {lastname}\nEmail : {email}\nTéléphone : {phone or 'Non renseigné'}\n\nMessage :\n{message}"
            requestor_email = form.cleaned_data["email"].strip()
            email = EmailMessage(
                subject=_("%(name)s Contact page") % {"name": settings.SITE_NAME},
                body=full_message,
                from_email=settings.EMAIL_CONTACT_FROM,
                to=[settings.EMAIL_FOR_CONTACT],
                reply_to=[requestor_email],
                headers={"Return-Path": settings.EMAIL_CONTACT_FROM},
            )
            email.send()

            messages.success(request, _("Your message has been sent."))
            return redirect("contact")
        captcha_errors = form.errors.get("captcha")
        if captcha_errors:
            messages.error(request, _("Invalid captcha"))
        context["form"] = form
    else:
        form = ContactForm(user=user)
        context["form"] = form

    return render(request, "home/contact.html", context)


def custom_404_view(request, exception):
    return render(request, "parts/404.html", status=404)


def custom_500_view(request):
    return render(request, "parts/500.html", status=500)


class CustomPasswordResetConfirmView(PasswordResetConfirmView):
    success_url = reverse_lazy("password_reset_complete")

    def form_valid(self, form):
        response = super().form_valid(form)
        user = self.user
        if user and not user.email_verified:
            user.email_verified = True
            user.save(update_fields=["email_verified"])

        return response


class CustomPasswordResetView(PasswordResetView):
    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["request"] = self.request

        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["honeypot_field_name"] = self.request.session.get("honeypot_field_name")

        return context


@login_required
@otp_required
@check_user_is_correct
@require_http_methods(["GET"])
def async_pdf_status(request, task_id: UUID, kind: str):
    """Mounted by each module under its own URLs, so the module's access rules still apply."""
    task_key = str(task_id)
    get_pdf_task(request, kind, task_key)

    result = AsyncResult(task_key)

    if result.successful():
        return JsonResponse({"status": "SUCCESS"})

    # A task whose worker or broker is gone stays PENDING forever, which would leave the
    # spinner running.
    if result.ready() or not celery_health_check(settings.INTERACTIVE_QUEUE):
        forget_pdf_task(request, task_key)
        messages.error(request, _("An error occurred while generating the report."))
        return JsonResponse({"status": "FAILURE", "messages": render_error_messages(request)})

    return JsonResponse({"status": "PENDING"})


@login_required
@otp_required
@check_user_is_correct
@require_http_methods(["POST"])
def save_list_preference(request, page: str, aspect: str):
    """Store a column choice or legend state sent by a list page's JavaScript."""
    if aspect not in CLIENT_PREFERENCE_ASPECTS or aspect not in LIST_PREFERENCE_PAGES.get(page, {}).get("aspects", ()):
        raise Http404()

    try:
        payload = json.loads(request.body)
        if not isinstance(payload, dict):
            raise ValidationError(_("Invalid request."))
        value = clean_client_preference(request.user, page, aspect, payload.get("value"))
    except ValueError, ValidationError:
        return JsonResponse({"error": _("Invalid preference.")}, status=400)

    set_preference(request.user, page, aspect, value)
    return JsonResponse({"value": value})
