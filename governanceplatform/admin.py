from copy import deepcopy

from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.contrib.admin import SimpleListFilter
from django.contrib.admin.options import IS_POPUP_VAR
from django.contrib.admin.templatetags.admin_urls import add_preserved_filters
from django.contrib.auth.models import Group
from django.contrib.sites.models import Site
from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.db.models import Count, Exists, Max, Model, OuterRef, Q, Value
from django.db.models.fields import TextField
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.urls import path, reverse
from django.utils import translation
from django.utils.html import format_html
from django.utils.text import capfirst
from django.utils.translation import gettext_lazy as _
from django_otp import devices_for_user
from django_otp.decorators import otp_required
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice
from import_export_extensions.admin.model_admins.export_job_admin import ExportJobAdmin
from import_export_extensions.admin.model_admins.import_job_admin import ImportJobAdmin
from import_export_extensions.models import ExportJob, ImportJob
from parler.admin import TranslatableAdmin, TranslatableTabularInline
from unfold.admin import ModelAdmin, StackedInline, TabularInline
from unfold.sites import UnfoldAdminSite
from unfold.widgets import UnfoldAdminPasswordWidget, UnfoldBooleanSwitchWidget

from governanceplatform.settings import PARLER_DEFAULT_LANGUAGE_CODE

from .decorators import check_user_is_correct
from .email import send_html_email
from .forms import (
    APIModuleAccessAdminForm,
    CustomPasswordResetForm,
    CustomTranslatableAdminForm,
    FunctionalityAdminForm,
    ObserverAdminForm,
    ObserverConnectorAdminForm,
    RegistrationForm,
    RegulatorUserCompanyForm,
    UserAdminForm,
)
from .formset import CompanyUserInlineFormset
from .helpers import (
    deletable_operator_filter,
    delete_file_and_parents,
    generate_display_methods,
    get_active_company_from_session,
    is_observer_user,
    is_user_operator,
    is_user_regulator,
    mask_email,
    regulator_user_visible_users,
    render_to_string_multi_languages,
    set_creator,
    unused_account_filter,
    user_in_group,
)
from .mixins import ShowReminderForTranslationsMixin
from .models import (  # OperatorType,; Service,
    APIModuleAccess,
    ApplicationConfig,
    Company,
    CompanyUser,
    EntityCategory,
    Functionality,
    Observer,
    ObserverConnector,
    ObserverRegulation,
    ObserverUser,
    Regulation,
    Regulator,
    RegulatorUser,
    ScriptLogEntry,
    Sector,
    User,
)
from .permissions import set_platform_admin_permissions
from .settings import REGULATOR_CONTACT, SITE_NAME
from .signals import force_logout_user


# get the id of a group by name
def get_group_id(name=""):
    try:
        group_id = Group.objects.get(name=name).id
    except ObjectDoesNotExist:
        group_id = None

    return group_id


class CustomAdminSite(UnfoldAdminSite):
    site_header = SITE_NAME + " " + _("Settings")
    site_title = SITE_NAME

    def admin_view(self, view, cacheable=False):
        decorated_view = otp_required(view)
        decorated_view = check_user_is_correct(decorated_view)
        return super().admin_view(decorated_view, cacheable)

    def get_app_list(self, request, app_label=None):
        """
        Override this method to organize models under custom sections.
        """
        app_list = super().get_app_list(request, app_label)

        user = request.user
        has_permission = user.has_perm("governanceplatform.view_scriptlogentry")

        # change the place of scriptlogentry to have it under the administration
        for app in app_list:
            if app["app_label"] == "admin" and has_permission:
                app["models"].append(
                    {
                        "name": capfirst(ScriptLogEntry._meta.verbose_name_plural),  # Human-readable name
                        "object_name": ScriptLogEntry._meta.object_name,
                        "admin_url": "/admin/governanceplatform/scriptlogentry/",
                        "view_only": True,
                        "perms": {
                            "add": False,
                            "change": False,
                            "view": True,
                            "delete": False,
                        },
                    }
                )
            if app["app_label"] == "governanceplatform":
                app["models"] = [model for model in app["models"] if model["object_name"] != ScriptLogEntry._meta.object_name]
        return app_list


admin_site = CustomAdminSite()


@admin.register(ImportJob, site=admin_site)
class CustomImportJobAdmin(ModelAdmin, ImportJobAdmin):
    def import_job_progress_view(self, request, job_id, **kwargs):
        try:
            response = super().import_job_progress_view(request, job_id, **kwargs)
        except KeyError, TypeError:
            # Construct the answer with the correct value
            from import_export_extensions.models import ImportJob as ImportJobModel

            try:
                job = ImportJobModel.objects.get(id=job_id)
                response = JsonResponse({"status": job.import_status.title()})
            except ImportJobModel.DoesNotExist:
                response = JsonResponse({"status": "Unknown"})

        # no cache to be sure the progress bar is not blocking
        response["Cache-Control"] = "no-store, no-cache, must-revalidate"
        response["Pragma"] = "no-cache"
        return response


@admin.register(ExportJob, site=admin_site)
class CustomExportJobAdmin(ModelAdmin, ExportJobAdmin):
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "<int:job_id>/download-and-delete/",
                self.admin_site.admin_view(self.download_and_delete_view),
                name="exportjob_download_and_delete",
            ),
        ]
        return custom_urls + urls

    def download_and_delete_view(self, request, job_id):
        try:
            job = ExportJob.objects.get(pk=job_id)
        except ExportJob.DoesNotExist:
            raise Http404

        if not job.data_file:
            raise Http404

        filename = job.data_file.name.split("/")[-1]

        with job.data_file.open("rb") as f:
            content = f.read()

        delete_file_and_parents(job.data_file, f"export data_file (job {job.pk})")

        response = HttpResponse(
            content,
            content_type="application/octet-stream",
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response

    def export_job_progress_view(self, request, job_id, **kwargs):
        try:
            response = super().export_job_progress_view(request, job_id, **kwargs)
        except KeyError, TypeError:
            from import_export_extensions.models import ExportJob as ExportJobModel

            try:
                job = ExportJobModel.objects.get(id=job_id)
                response = JsonResponse({"status": job.export_status.title()})
            except ExportJobModel.DoesNotExist:
                response = JsonResponse({"status": "Unknown"})

        response["Cache-Control"] = "no-store, no-cache, must-revalidate"
        response["Pragma"] = "no-cache"
        return response


class CustomTranslatableAdmin(ShowReminderForTranslationsMixin, ModelAdmin, TranslatableAdmin):
    form = CustomTranslatableAdminForm

    translated_fields: list[str] = []

    def get_language_tabs(self, request, obj, available_languages, css_class=None):
        tabs = super().get_language_tabs(request, obj, available_languages, css_class=css_class)
        tabs.allow_deletion = False
        return tabs

    def get_search_results(self, request, queryset, search_term):
        queryset, use_distinct = super().get_search_results(request, queryset, search_term)
        lang = request.LANGUAGE_CODE
        queryset = queryset.active_translations(lang).distinct()
        return queryset.distinct(), use_distinct

    """
    Automaticaly annotate field in translated_fields
    Give sortable column via `_field`
    Manage fallback if translation is not here
    """

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        lang = getattr(request, "LANGUAGE_CODE", "en")
        default_lang = PARLER_DEFAULT_LANGUAGE_CODE

        annotations = {}

        for f in self.translated_fields:
            # Annotate value with the request lang and default one
            annotations[f"_{f}_lang"] = Max(f"translations__{f}", filter=Q(translations__language_code=lang))
            annotations[f"_{f}_default"] = Max(f"translations__{f}", filter=Q(translations__language_code=default_lang))

        qs = qs.annotate(**annotations)

        # Apply Coalesce for fallback (_field = _field_lang or _field_default or "")
        final_annotations = {}
        for f in self.translated_fields:
            final_annotations[f"_{f}"] = Coalesce(
                f"_{f}_lang",
                f"_{f}_default",
                Value(""),
                output_field=TextField(),
            )

        return qs.annotate(**final_annotations)


class CustomTranslatableTabularInline(TabularInline, TranslatableTabularInline):
    form = CustomTranslatableAdminForm


# Creation of a dummymodel to add the item in the django list
class SettingsDummy(Model):
    class Meta:
        managed = False
        verbose_name = _("Django Settings")
        verbose_name_plural = _("Django Settings")


@admin.register(SettingsDummy, site=admin_site)
class SettingsAdmin(ModelAdmin):
    change_list_template = "admin/settings_list.html"

    def changelist_view(self, request, extra_context=None):
        settings_dict = {
            key: getattr(settings, key) for key in dir(settings) if key.isupper() and key not in settings.ADMIN_UNVISIBLE_VARIABLES
        }

        extra_context = extra_context or {}
        extra_context["settings"] = settings_dict

        return super().changelist_view(request, extra_context=extra_context)

    def get_queryset(self, request):
        return SettingsDummy.objects.none()


@admin.register(Site, site=admin_site)
class SiteAdmin(ModelAdmin):
    pass


@admin.register(Sector, site=admin_site)
class SectorAdmin(CustomTranslatableAdmin):
    list_display = ["acronym", "name_display", "parent"]
    list_display_links = ["acronym", "name_display"]
    search_fields = ["translations__name", "acronym", "parent__translations__name"]
    fields = ("name", "parent", "acronym")
    ordering = ["id", "parent"]
    translated_fields = ["name"]

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "parent":
            # Regulator Admin
            current_id = None
            if request.resolver_match.kwargs.get("object_id"):
                current_id = request.resolver_match.kwargs["object_id"]
            kwargs["queryset"] = Sector.objects.filter(parent=None).exclude(pk=current_id)

        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        set_creator(request, obj, change)

        if obj.pk and obj.parent_id and obj.pk == obj.parent_id:
            messages.error(request, "A sector cannot have itself as a parent")
            return

        super().save_model(request, obj, form, change)


for name, method in generate_display_methods(["name"]).items():
    setattr(SectorAdmin, name, method)


@admin.register(EntityCategory, site=admin_site)
class EntityCategoryAdmin(CustomTranslatableAdmin):
    list_display = ["code", "label_display"]
    search_fields = ["translations__label", "code"]
    order_list = ["code"]
    fields = (
        "label",
        "code",
    )
    translated_fields = ["label"]


for name, method in generate_display_methods(["label"]).items():
    setattr(EntityCategoryAdmin, name, method)


class CompanyUserInline(TabularInline):
    model = CompanyUser
    verbose_name = _("Contact for company")
    verbose_name_plural = _("Contacts for company")
    extra = 0
    # Removing a row unlinks the account, it does not delete it: shown instead of Unfold's "Delete"
    # (theme: unfold/helpers/edit_inline/inline_delete*.html). The signals of the link say what follows.
    unlink_title = _("Remove this account from the operator")
    unlink_message = _(
        "This account will be removed from the operator when you save. It is not deleted; "
        "it is deactivated if it belongs to no other operator."
    )
    formset = CompanyUserInlineFormset  # define formset for the clean function

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        platformAdminGroupId = get_group_id("PlatformAdmin")
        observerAdminGroupId = get_group_id("ObserverAdmin")
        observerUserGroupId = get_group_id("ObserverUser")
        regulatorAdminGroupId = get_group_id("RegulatorAdmin")
        regulatorUserGroupId = get_group_id("RegulatorUser")
        if db_field.name == "user":
            user = request.user
            # Regulator User and admin
            if user_in_group(user, "RegulatorUser") or user_in_group(user, "RegulatorAdmin"):
                kwargs["queryset"] = (
                    User.objects.exclude(
                        groups__in=[
                            platformAdminGroupId,
                            observerAdminGroupId,
                            observerUserGroupId,
                            regulatorAdminGroupId,
                            regulatorUserGroupId,
                        ]
                    )
                    .filter(regulators=None, observers=None, is_active=True)
                    .order_by("email")
                )
                if user_in_group(user, "RegulatorUser"):
                    kwargs["queryset"] = kwargs["queryset"].filter(regulator_user_visible_users(user))

            if user_in_group(user, "OperatorAdmin"):
                company_in_use = get_active_company_from_session(request)
                kwargs["queryset"] = (
                    User.objects.exclude(
                        groups__in=[
                            platformAdminGroupId,
                            observerAdminGroupId,
                            observerUserGroupId,
                            regulatorAdminGroupId,
                            regulatorUserGroupId,
                        ]
                    )
                    .filter(companies__in=[company_in_use], is_active=True)
                    .exclude(id=user.id)
                    .distinct()
                    .order_by("email")
                )

        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = super().get_readonly_fields(request, obj)
        user = request.user
        has_admin = False
        if obj:
            has_admin = obj.companyuser_set.filter(is_company_administrator=True).exists()

        if not user_in_group(user, "OperatorAdmin") and has_admin:
            readonly_fields += ("approved",)

        return readonly_fields

    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)
        form = formset.form
        if "user" in form.base_fields and user_in_group(request.user, "OperatorAdmin"):
            widget = form.base_fields["user"].widget
            widget.can_add_related = False

        # inject user into formset
        class UserFormset(formset):
            def __init__(self, *args, **inner_kwargs):
                inner_kwargs["user"] = request.user
                super().__init__(*args, **inner_kwargs)

        return UserFormset

    # Revoke the permissions of the logged user
    def has_add_permission(self, request, obj=None):
        if obj == request.user:
            return False
        return super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        user = request.user

        if obj and user_in_group(user, "RegulatorAdmin") and is_user_operator(obj):
            return False

        if obj == user:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        user = request.user

        if obj and user_in_group(user, "RegulatorAdmin") and is_user_operator(obj):
            return False

        if obj == user:
            return False

        return super().has_delete_permission(request, obj)

    def get_queryset(self, request):
        # A deactivated account is gone from its company, as from its regulator or observer:
        # its row would hold a user the User drop-down no longer offers, which fails validation.
        queryset = super().get_queryset(request).filter(user__is_active=True)
        user = request.user
        # Operator Admin
        if user_in_group(user, "OperatorAdmin"):
            company_in_use = get_active_company_from_session(request)
            return (
                queryset.filter(
                    company=company_in_use,
                )
                .exclude(user=user)
                .distinct()
            )
        return queryset


class CompanyUserMultipleInline(CompanyUserInline):
    max_num = None


@admin.register(Company, site=admin_site)
class CompanyAdmin(ModelAdmin):
    list_display = [
        "identifier",
        "name",
        "address",
        "country",
        "email",
        "phone_number",
    ]
    list_display_links = ["identifier", "name"]
    filter_horizontal = ["entity_categories", "sectors"]
    search_fields = [
        "name",
        "address",
        "country",
        "email",
        "phone_number",
        "identifier",
    ]
    inlines = (CompanyUserMultipleInline,)
    change_form_template = "admin/custom_change_company_form.html"
    fieldsets = [
        (
            _("Contact information"),
            {
                "classes": ["extrapretty"],
                "fields": [
                    "name",
                    ("address", "country"),
                    ("email", "phone_number"),
                ],
            },
        ),
        (
            _("Configuration information"),
            {
                "classes": ["extrapretty"],
                "fields": [
                    "identifier",
                ],
            },
        ),
        (
            _("Entity categories"),
            {
                "classes": ["extrapretty"],
                "fields": [
                    "entity_categories",
                ],
            },
        ),
        (
            _("Sectors"),
            {
                "classes": ["extrapretty"],
                "fields": [
                    "sectors",
                ],
            },
        ),
    ]

    def get_inline_instances(self, request, obj=None):
        inline_instances = super().get_inline_instances(request, obj)
        user = request.user
        # Exclude CompanyUserMultipleInline for RegulatorAdmin
        # because if we go for user creation it asks company and that's not good
        if user_in_group(user, "RegulatorAdmin") or user_in_group(user, "OperatorAdmin"):
            inline_instances = []

        return inline_instances

    def get_readonly_fields(self, request, obj=None):
        # Platform Admin, Regulator Admin and Regulator User
        readonly_fields = super().get_readonly_fields(request, obj)
        user = request.user
        # Operator Admin
        if user_in_group(user, "OperatorAdmin"):
            readonly_fields += ("name", "address", "country", "identifier", "sectors")
        if not (user_in_group(user, "RegulatorUser") or user_in_group(user, "RegulatorAdmin")):
            readonly_fields += ("entity_categories",)

        return readonly_fields

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        user = request.user
        # Operator Admin
        if user_in_group(user, "OperatorAdmin"):
            company_in_use = get_active_company_from_session(request)
            is_company_administrator = company_in_use.companyuser_set.filter(user=user, is_company_administrator=True).exists()
            if is_company_administrator:
                queryset = queryset.filter(id=company_in_use.id)
            else:
                queryset = queryset.none()
        if user_in_group(user, "RegulatorUser"):
            queryset = queryset.filter(id__in=user.get_sector_companies().values("id"))

        return queryset

    def get_form(self, request, obj=None, change=False, **kwargs):
        user = request.user
        if not user_in_group(user, "RegulatorUser"):
            return super().get_form(request, obj, change, **kwargs)

        form = super().get_form(request, obj, change, form=RegulatorUserCompanyForm, **kwargs)
        if "sectors" in form.base_fields:
            # The admin builds a new form class on each call, so these stay with this request.
            form.own_sector_ids = list(user.get_sectors().all().values_list("id", flat=True))
            form.base_fields["sectors"].help_text = _(
                "Only your sectors are listed. The operator keeps its other sectors. "
                "If it has none of your sectors, you no longer see it after saving."
            )
        return form

    def render_change_form(self, request, context, add=False, change=False, form_url="", obj=None):
        if change and super().has_delete_permission(request, obj) and not self.is_deletable(obj):
            context["delete_unavailable_message"] = _(
                "This operator cannot be deleted: it still has accounts or data on the platform. "
                "Delete its unused accounts first; an operator with data is kept."
            )
        if change and user_in_group(request.user, "RegulatorUser") and "sectors" in context["adminform"].form.fields:
            context["sector_removal_message"] = _(
                "%(operator)s will no longer be in any of your sectors. Once saved, the operator and its users leave "
                "your lists, and only a regulator administrator can give it one of your sectors back."
            ) % {"operator": obj.name}
        return super().render_change_form(request, context, add=add, change=change, form_url=form_url, obj=obj)

    def response_change(self, request, obj):
        if user_in_group(request.user, "RegulatorUser") and not self.get_queryset(request).filter(pk=obj.pk).exists():
            messages.warning(
                request,
                _("%(operator)s is no longer in any of your sectors: it no longer appears in your lists.") % {"operator": obj.name},
            )
            # Its change page would now answer that it does not exist.
            return redirect(reverse("admin:governanceplatform_company_changelist"))
        return super().response_change(request, obj)

    def is_deletable(self, obj: Company) -> bool:
        return Company.objects.filter(pk=obj.pk).filter(deletable_operator_filter()).exists()

    # Deleting an operator orphans its incidents and declarations and deletes its reporting data:
    # only one with no account and no data, typically created by mistake (#954).
    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and (obj is None or self.is_deletable(obj))

    def save_formset(self, request, form, formset, change):
        def send_suggestion_email(context, email_list):
            html_message = render_to_string_multi_languages("emails/suggestion_link_user_account.html", context)
            with translation.override(settings.LANGUAGE_CODE):
                subject = _("Suggestion to Link a User Account with Your Company")

            send_html_email(subject, html_message, email_list)

        company = formset.instance
        admins_qs = company.companyuser_set.filter(is_company_administrator=True).select_related("user")

        # Collect email tasks to send after the atomic block
        pending_emails = []

        with transaction.atomic():
            instances = formset.save(commit=False)

            for instance in instances:
                if user_in_group(instance.user, "IncidentUser") and user_in_group(request.user, "RegulatorUser"):
                    instance.approved = False
                    user = instance.user
                    if user and company and not user.companyuser_set.exclude(pk=instance.pk).exists() and admins_qs:
                        base_context = {
                            "operator_admin_name": None,
                            "new_user_name": user.get_full_name(),
                            "new_user_email": user.email,
                            "regulator": request.user.regulators.first().full_name,
                        }

                        if company.email:
                            pending_emails.append(
                                (
                                    dict(base_context, operator_admin_name=None),
                                    [company.email],
                                )
                            )

                        for operator_admin in admins_qs:
                            admin_user = operator_admin.user
                            admin_email = admin_user.email
                            pending_emails.append(
                                (
                                    dict(
                                        base_context,
                                        operator_admin_name=admin_user.get_full_name(),
                                    ),
                                    [admin_email],
                                )
                            )

                    if not admins_qs:
                        instance.approved = True

                if not user_in_group(instance.user, "IncidentUser"):
                    instance.approved = True

                instance.save()

            for obj in formset.deleted_objects:
                obj.delete()

            formset.save_m2m()

        # Send emails outside the atomic block
        for context, email_list in pending_emails:
            send_suggestion_email(context, email_list)

    def has_export_permission(self, request):
        return self.has_view_permission(request)

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "sectors":
            # exclude parent with children from the list
            kwargs["queryset"] = Sector.objects.annotate(child_count=Count("children")).exclude(parent=None, child_count__gt=0)
            if user_in_group(request.user, "RegulatorUser"):
                kwargs["queryset"] = kwargs["queryset"].filter(id__in=request.user.get_sectors().all())

        return super().formfield_for_manytomany(db_field, request, **kwargs)


class userRegulatorInline(StackedInline):
    """The accounts of a regulator, in its form."""

    model = RegulatorUser
    extra = 0
    min_num = 1
    collapsible = True
    unlink_title = _("Remove this account from the regulator")
    unlink_message = _("This account will be removed from the regulator when you save. It is not deleted, but deactivated.")

    filter_horizontal = [
        "sectors",
    ]

    def get_queryset(self, request):
        qs = super().get_queryset(request).filter(user__is_active=True).select_related("user").prefetch_related("sectors")
        user = request.user
        # Platform Admin
        if user_in_group(user, "PlatformAdmin"):
            return qs.filter(is_regulator_administrator=True)
        return qs

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "sectors":
            # exclude parent with children from the list
            kwargs["queryset"] = Sector.objects.annotate(child_count=Count("children")).exclude(parent=None, child_count__gt=0)

        return super().formfield_for_manytomany(db_field, request, **kwargs)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "user":
            RegulatorAdminGroupId = get_group_id(name="RegulatorAdmin")
            RegulatorUserGroupId = get_group_id(name="RegulatorUser")
            user = request.user
            # Platform Admin
            current_id = None
            if request.resolver_match.kwargs.get("object_id"):
                current_id = request.resolver_match.kwargs["object_id"]
            # Active accounts only: saving a RegulatorUser reactivates its account (signals.py).
            if user_in_group(user, "PlatformAdmin"):
                kwargs["queryset"] = User.objects.filter(
                    Q(groups=None)
                    | Q(
                        groups__in=[RegulatorAdminGroupId],
                        regulators=None,
                    )
                    | Q(
                        groups__in=[RegulatorAdminGroupId],
                        regulators=current_id,
                    ),
                    is_active=True,
                )
            # Regulator Admin
            if user_in_group(user, "RegulatorAdmin"):
                kwargs["queryset"] = User.objects.filter(
                    Q(
                        groups__in=[RegulatorAdminGroupId, RegulatorUserGroupId],
                        regulators=None,
                    )
                    | Q(
                        groups__in=[RegulatorAdminGroupId, RegulatorUserGroupId],
                        regulators=user.regulators.first(),
                    ),
                    is_active=True,
                )

        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)
        if user_in_group(request.user, "PlatformAdmin"):
            if "is_regulator_administrator" in formset.form.base_fields:
                formset.form.base_fields["is_regulator_administrator"].widget = forms.HiddenInput()
                formset.form.base_fields["is_regulator_administrator"].initial = True
            if "sectors" in formset.form.base_fields:
                formset.form.base_fields.pop("sectors", None)

        if not user_in_group(request.user, "PlatformAdmin"):
            if "can_export_incidents" in formset.form.base_fields:
                formset.form.base_fields["can_export_incidents"].widget = forms.HiddenInput()

        formset.empty_permitted = False
        return formset

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = super().get_readonly_fields(request, obj)
        user = request.user
        # only the platform admin can change the can_export_incidents
        if not user_in_group(user, "PlatformAdmin"):
            readonly_fields += ("can_export_incidents",)

        return readonly_fields

    def get_fields(self, request, obj=None):
        # Django appends readonly fields after the editable ones, which splits the export flags apart.
        order = ["user", "regulator", "is_regulator_administrator", "can_export_incidents", "can_export_security_objectives", "sectors"]
        return sorted(super().get_fields(request, obj), key=order.index)


# reset the 2FA we delete the TOTP devices
@admin.action(description=_("Reset 2FA"))
def reset_2FA(modeladmin, request, queryset):
    for user in queryset.filter(can_reset_2FA=True):
        devices = devices_for_user(user)
        for device in devices:
            device.delete()
        modeladmin.log_change(request, user, "Reset the 2FA token.")


class UserRegulatorsListFilter(SimpleListFilter):
    title = _("Regulators")
    parameter_name = "regulators"

    def lookups(self, request, model_admin):
        regulators = Regulator.objects.none()
        user = request.user
        # Platform Admin
        if user_in_group(user, "PlatformAdmin"):
            regulators = Regulator.objects.all()
        return [(regulator.id, regulator) for regulator in regulators]

    def queryset(self, request, queryset):
        value = self.value()
        if value:
            return queryset.filter(regulators=value)
        return queryset


class ObserverUsersListFilter(SimpleListFilter):
    title = _("Observer")
    parameter_name = "observers"

    def lookups(self, request, model_admin):
        observers = Observer.objects.none()
        user = request.user
        # Platform Admin
        if user_in_group(user, "PlatformAdmin"):
            observers = Observer.objects.all()
        return [(observer.id, observer) for observer in observers]

    def queryset(self, request, queryset):
        value = self.value()
        if value:
            return queryset.filter(observers=value)
        return queryset


class UserCompaniesListFilter(SimpleListFilter):
    title = _("Operators")
    parameter_name = "companies"

    def lookups(self, request, model_admin):
        companies = Company.objects.all()
        user = request.user
        # Platform Admin
        if not is_user_regulator(user):
            companies = Company.objects.none()
        elif user_in_group(user, "RegulatorUser"):
            companies = user.get_sector_companies()

        return [(company.id, company.name) for company in companies]

    def queryset(self, request, queryset):
        value = self.value()
        if value:
            return queryset.filter(companies=value).distinct()
        return queryset


class UserPermissionsGroupListFilter(SimpleListFilter):
    title = _("Roles")
    parameter_name = "roles"

    def lookups(self, request, model_admin):
        groups = Group.objects.all()
        user = request.user

        if user_in_group(user, "RegulatorAdmin"):
            groups = groups.exclude(
                name__in=[
                    "PlatformAdmin",
                    "ObserverAdmin",
                    "ObserverUser",
                ]
            )

        if user_in_group(user, "PlatformAdmin"):
            groups = groups.exclude(
                name__in=[
                    "OperatorAdmin",
                    "OperatorUser",
                    "IncidentUser",
                    "ObserverUser",
                    "RegulatorUser",
                ]
            )

        if user_in_group(user, "ObserverAdmin"):
            groups = groups.exclude(
                name__in=[
                    "PlatformAdmin",
                    "RegulatorAdmin",
                    "RegulatorUser",
                    "OperatorAdmin",
                    "OperatorUser",
                    "IncidentUser",
                ]
            )

        if user_in_group(user, "RegulatorUser"):
            groups = groups.exclude(
                name__in=[
                    "PlatformAdmin",
                    "RegulatorAdmin",
                    "ObserverAdmin",
                    "ObserverUser",
                ]
            )

        if user_in_group(user, "OperatorAdmin"):
            groups = groups.filter(name__in=["OperatorAdmin", "OperatorUser"])
        return [(group.id, group.name) for group in groups]

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(groups=self.value())
        # little hack to have the default view when a regulator admin logged in req41
        if self.value() is None and not request.GET and user_in_group(request.user, "RegulatorAdmin"):
            return queryset.filter(Q(regulators=request.user.regulators.first()) | Q(groups__in=[get_group_id("RegulatorUser")])).distinct()
        return queryset


@admin.register(User, site=admin_site)
class UserAdmin(ModelAdmin):
    form = UserAdminForm
    list_display = [
        "is_active",
        "first_name",
        "last_name",
        "email",
        "phone_number",
        "get_regulators",
        "get_companies",
        "get_observers",
        "get_permissions_groups",
        "email_verified",
        "get_2FA_activation",
        "get_is_administrator",
        "get_is_approved",
        "date_joined",
    ]
    search_fields = [
        "first_name",
        "last_name",
        "email",
        "phone_number",
        "companies__name",
        "regulators__translations__name",
        "observers__translations__name",
        "groups__name",
    ]
    list_filter = [
        UserRegulatorsListFilter,
        ObserverUsersListFilter,
        UserCompaniesListFilter,
        UserPermissionsGroupListFilter,
    ]
    list_display_links = ("email", "first_name", "last_name")
    standard_fieldsets = [
        (
            _("Contact information"),
            {
                "classes": ["extrapretty"],
                "fields": [
                    ("first_name", "last_name"),
                    ("email", "phone_number"),
                ],
            },
        ),
    ]
    # add is_active for RegulatorAdmin
    admin_fieldsets = [
        (
            _("Contact information"),
            {
                "classes": ["extrapretty"],
                "fields": [
                    ("first_name", "last_name"),
                    ("email", "phone_number"),
                    ("is_active"),
                ],
            },
        ),
    ]
    actions = [reset_2FA]
    change_list_template = "admin/custom_change_user_list.html"
    change_form_template = "admin/custom_change_user_form.html"

    # manage the administrator field for operatorAdmin
    def get_form(self, request, obj=None, change=False, **kwargs):

        if not obj and user_in_group(request.user, "OperatorAdmin"):

            class DynamicForm(UserAdminForm):
                is_administrator = forms.BooleanField(
                    required=False, label=_("Create this user as an administrator"), widget=UnfoldBooleanSwitchWidget
                )

                class Meta:
                    model = self.model
                    fields = "__all__"

            kwargs["form"] = DynamicForm

        return super().get_form(request, obj, change, **kwargs)

    def get_actions(self, request):
        # Remove the bulk actions for OperatorAdmin users
        if user_in_group(request.user, "OperatorAdmin"):
            return {}

        actions = super().get_actions(request)
        if "delete_selected" in actions:
            del actions["delete_selected"]
        return actions

    def get_list_filter(self, request):
        if user_in_group(request.user, "OperatorAdmin"):
            return []
        return super().get_list_filter(request)

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "reset-accepted-terms/",
                self.admin_site.admin_view(self.reset_accepted_terms),
                name="reset_accepted_terms",
            ),
            path(
                "reset-cookie-acceptation/",
                self.admin_site.admin_view(self.reset_cookie_acceptation),
                name="reset_cookie_acceptation",
            ),
            path(
                "<int:user_id>/approve-company-link/",
                self.admin_site.admin_view(self.approve_company_link),
                name="approve_company_link",
            ),
            path(
                "<int:user_id>/reject-company-link/",
                self.admin_site.admin_view(self.reject_company_link),
                name="reject_company_link",
            ),
            path(
                "<int:user_id>/toggle-user-role/",
                self.admin_site.admin_view(self.toggle_user_role),
                name="toggle_user_role",
            ),
            path(
                "<int:user_id>/reset-2fa-token/",
                self.admin_site.admin_view(self.reset_2FA_token),
                name="reset_2FA_token",
            ),
        ]
        return custom_urls + urls

    def company_links(self, request, queryset, approved):
        """
        The links in `queryset` the caller is allowed to act on: in the `approved` state, belonging
        to the company the caller is currently acting for, and never their own. Resolving them here
        rather than trusting the posted ids keeps a crafted request out of another company, and
        keeps the row buttons and the batch actions on one rule.

        Excluding the caller is also what keeps an operator from losing its last administrator:
        the caller is one, and cannot demote itself.
        """
        company_in_use = get_active_company_from_session(request)
        if request.method != "POST" or not user_in_group(request.user, "OperatorAdmin") or company_in_use is None:
            return CompanyUser.objects.none()

        return (
            CompanyUser.objects.filter(user__in=queryset, company=company_in_use, approved=approved)
            .exclude(user=request.user)
            .select_related("user")
        )

    def get_company_link(self, request, user_id, approved):
        company_user = self.company_links(request, User.objects.filter(pk=user_id), approved=approved).first()
        if company_user is None:
            raise Http404()

        return company_user

    def redirect_to_changelist(self, request):
        changelist_url = reverse("admin:governanceplatform_user_changelist")
        # Rebuilt from reverse() so a posted value can only add query parameters to our own
        # changelist, never redirect elsewhere.
        filters = request.POST.get("changelist_filters")
        return redirect(f"{changelist_url}?{filters}" if filters else changelist_url)

    def approve_company_link(self, request, user_id):
        company_user = self.get_company_link(request, user_id, approved=False)
        company_user.approved = True
        # Saved through the model: the CompanyUser signals re-parent the incidents the account
        # already notified and swap its IncidentUser permissions.
        company_user.save()
        self.log_change(request, company_user.user, "Approved the link with the operator.")
        messages.success(
            request,
            _("%(user)s is now linked to your company.") % {"user": company_user.user.email},
        )
        return self.redirect_to_changelist(request)

    def reject_company_link(self, request, user_id):
        company_user = self.get_company_link(request, user_id, approved=False)
        user = company_user.user
        email = user.email
        company_user.delete()
        self.log_change(request, user, "Rejected the link with the operator.")
        messages.success(
            request,
            _("The suggestion to link %(user)s has been rejected.") % {"user": email},
        )
        return self.redirect_to_changelist(request)

    def toggle_user_role(self, request, user_id):
        company_user = self.get_company_link(request, user_id, approved=True)
        company_user.is_company_administrator = not company_user.is_company_administrator
        # Saved through the model: the CompanyUser signals move the account between the
        # OperatorAdmin and OperatorUser groups and force it to reconnect.
        company_user.save()

        if company_user.is_company_administrator:
            message = _("%(user)s is now an administrator of your company.")
            history_message = "Changed as administrator of the operator."
        else:
            message = _("%(user)s is no longer an administrator of your company.")
            history_message = "Removed as administrator of the operator."

        self.log_change(request, company_user.user, history_message)
        messages.success(request, message % {"user": company_user.user.email})
        return self.redirect_to_changelist(request)

    def reset_2FA_token(self, request, user_id):
        # Filtered rather than fetched with get(): the role querysets join groups and regulators,
        # so one account can come back on several rows.
        user = self.get_queryset(request).filter(pk=user_id, can_reset_2FA=True).first() if request.method == "POST" else None
        if user is None:
            raise Http404()

        for device in devices_for_user(user):
            device.delete()

        self.log_change(request, user, "Reset the 2FA token.")
        messages.success(
            request,
            _("The 2FA token of %(user)s has been reset.") % {"user": user.email},
        )
        return self.redirect_to_changelist(request)

    def reset_2FA_rule(self, request) -> Q:
        """
        The accounts the caller may reset the 2FA of, among those its role lists. The buttons, the
        endpoint and the bulk action all read it, so they cannot disagree. Checked in the order
        get_queryset checks the roles, so an account in several groups gets one consistent answer.
        """
        user = request.user
        regulator_account = Exists(
            User.groups.through.objects.filter(user=OuterRef("pk"), group__name__in=["RegulatorAdmin", "RegulatorUser"])
        )

        if user_in_group(user, "PlatformAdmin"):
            # PlatformAdmin can reset any account they can see.
            rule = Q()
        elif user_in_group(user, "RegulatorAdmin"):
            # RegulatorAdmin can reset same regulator accounts only (#550).
            rule = Q(regulator_account)
        elif user_in_group(user, "RegulatorUser"):
            # RegulatorUser can reset anything except regulator accounts (#577).
            rule = ~Q(regulator_account)
        elif user_in_group(user, "ObserverAdmin"):
            # ObserverAdmin can reset any account they can see.
            rule = Q()
        elif user_in_group(user, "OperatorAdmin"):
            # OperatorAdmin can reset accounts with an approved link to the active company.
            rule = Q(
                Exists(
                    CompanyUser.objects.filter(
                        user=OuterRef("pk"),
                        company=get_active_company_from_session(request),
                        approved=True,
                    )
                )
            )
        else:
            rule = Q(pk__in=[])

        # The caller resets their own token from their profile, not from here.
        return rule & ~Q(pk=user.pk)

    def render_change_form(self, request, context, add=False, change=False, form_url="", obj=None):
        is_operator_admin = user_in_group(request.user, "OperatorAdmin")

        if change and "email" in context["adminform"].form.fields:
            context["email_change_confirm"] = True

        if change and self.deletes_only_if_unused(request, obj) and super().has_delete_permission(request, obj) and not self.is_unused(obj):
            context["delete_unavailable_message"] = _(
                "This account cannot be deleted: it has been used or holds data on the platform. "
                "Turn off Active instead, which keeps its data."
            )

        if is_operator_admin and obj is not None:
            context["delete_confirm_message"] = _("Removing %(user)s will unlink the account from your company.") % {"user": obj.email}
            context["delete_button_label"] = _("Remove from operator")

            if self.is_awaiting_approval(request, obj):
                # Reused rather than restated, so the prompt cannot drift from the changelist buttons.
                context["pending_link_company"] = get_active_company_from_session(request)
                context["pending_link_actions"] = self.account_actions(obj)

        return super().render_change_form(request, context, add=add, change=change, form_url=form_url, obj=obj)

    def action_button(self, url_name, obj, label, message, css_class="admin-button admin-button--secondary"):
        """
        One account action button. It posts to its own endpoint rather than to the enclosing admin
        form, and carries the text the confirmation dialog shows before letting the post through.
        """
        return format_html(
            '<button type="submit" class="{css_class}" form="account-action-form"'
            ' formaction="{url}" data-confirm-message="{message}">{label}</button>',
            css_class=css_class,
            url=reverse(f"admin:{url_name}", args=[obj.pk]),
            message=message % {"user": obj.email},
            label=label,
        )

    def administrator_button(self, obj):
        """The administrator toggle, defined once for both the changelist and the detail view."""
        if obj.is_company_admin:
            label = _("Unset Administrator")
            message = _(
                "Removing %(user)s’s administrator privileges will restrict their account permissions to those of a standard user. "
                "The user will be logged out of the current session."
            )
        else:
            label = _("Set Administrator")
            message = _(
                "Adding %(user)s an Administrator will let the account manage your operator, its users and settings. "
                "The user will be logged out of the current session."
            )

        return self.action_button("toggle_user_role", obj, label, message)

    def reset_2FA_button(self, obj):
        """The 2FA reset, defined once for both the changelist and the detail view."""
        return self.action_button(
            "reset_2FA_token",
            obj,
            _("Reset 2FA token"),
            _("Resetting the 2FA token of %(user)s will require the account to setup a new authenticator at the next login."),
        )

    @admin.display(description=_("Account actions"))
    def account_actions(self, obj):
        # The caller acts on their own account from their own profile, and the endpoints refuse
        # their row, so offering buttons here would only ever dead-end.
        if obj.is_current_user:
            return ""

        if obj.has_pending_company_link:
            return format_html(
                '<span class="link-pending">{} {}</span>',
                self.action_button(
                    "approve_company_link",
                    obj,
                    _("Approve"),
                    _(
                        "Approving %(user)s will associate the account with your company. "
                        "Their notified incidents stay with them until they assign them."
                    ),
                    css_class="admin-button admin-button--status-ok",
                ),
                self.action_button(
                    "reject_company_link",
                    obj,
                    _("Reject"),
                    _("Rejecting %(user)s will remove the suggested link with your company."),
                    css_class="admin-button admin-button--status-ko",
                ),
            )

        return format_html(
            '<span class="account-actions">{} {}</span>',
            self.administrator_button(obj),
            self.reset_2FA_button(obj),
        )

    @admin.display(description="")
    def reset_2FA_action(self, obj):
        if not obj.can_reset_2FA:
            return ""

        return format_html('<span class="account-actions">{}</span>', self.reset_2FA_button(obj))

    @admin.display(description=_("Account actions"))
    def reset_2FA_column(self, obj):
        # The detail view shows the button beside the field it resets, which labels it; a changelist
        # column has no such neighbour and needs a header of its own.
        return self.reset_2FA_action(obj)

    @admin.display(description="")
    def administrator_action(self, obj):
        if obj.is_current_user or not obj.is_approved:
            return ""

        return format_html('<span class="account-actions">{}</span>', self.administrator_button(obj))

    def reset_cookie_acceptation(self, request):
        if request.method != "POST" or not user_in_group(request.user, "PlatformAdmin"):
            raise Http404()

        cfg = ApplicationConfig.objects.get(key="cookiebanner")
        if cfg:
            cfg.change_uuid_value()
        messages.success(request, _("Cookies acceptation has been reseted"))
        return redirect("..")

    def reset_accepted_terms(self, request):
        if request.method != "POST" or not user_in_group(request.user, "PlatformAdmin"):
            raise Http404()

        User.objects.update(accepted_terms=False)
        messages.success(request, _("Terms acceptation has been reset"))
        return redirect("..")

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        if user_in_group(request.user, "PlatformAdmin"):
            extra_context["reset_url"] = "reset-accepted-terms/"
            extra_context["reset_url_cookies"] = "reset-cookie-acceptation/"

        # Raised here rather than in get_queryset, which every view for this model calls: a request
        # that queues a message without rendering one leaves it for whatever page the operator
        # opens next, including the pages outside this admin.
        if user_in_group(request.user, "OperatorAdmin") and self.get_queryset(request).filter(has_pending_company_link=True).exists():
            messages.info(
                request,
                _("There is a suggestion to link a User Account to your company. Please Approve or Reject the suggestion."),
            )

        return super().changelist_view(request, extra_context=extra_context)

    @admin.display(description=_("2FA Activated"), boolean=True, ordering="has_2fa")
    def get_2FA_activation(self, obj):
        return obj.has_2fa

    @admin.display(description=_("Is Administrator"), boolean=True, ordering="is_company_admin")
    def get_is_administrator(self, obj):
        return obj.is_company_admin

    @admin.display(description=_("Approved"), boolean=True, ordering="is_approved")
    def get_is_approved(self, obj):
        return obj.is_approved

    def get_readonly_fields(self, request, obj=None):
        readonly_fields: tuple[str, ...] = (
            "get_permissions_groups",
            "date_joined",
            "email_verified",
            "get_2FA_activation",
        )

        if obj is None:
            return readonly_fields

        readonly_fields += ("reset_2FA_action",)

        # A changed address resets the account's password and 2FA (#888): changing one's own would
        # lock the caller out mid-session. Another administrator does it.
        if obj == request.user:
            readonly_fields += ("email",)

        if user_in_group(obj, "PlatformAdmin"):
            return readonly_fields
        if is_user_regulator(obj):
            return ("get_regulators",) + readonly_fields
        if is_observer_user(obj):
            return ("get_observers",) + readonly_fields
        if user_in_group(request.user, "OperatorAdmin"):
            return readonly_fields + ("email", "get_is_administrator", "get_is_approved", "administrator_action")

        return readonly_fields

    def get_fieldsets(self, request, obj=None):
        if not obj:
            fieldsets = deepcopy(self.standard_fieldsets)
            if user_in_group(request.user, "OperatorAdmin"):
                fields = list(fieldsets[0][1]["fields"])
                if "is_administrator" not in fields:
                    fields.append("is_administrator")
                fieldsets[0][1]["fields"] = fields
            return fieldsets

        user = request.user
        use_admin_fieldsets = False

        # RegulatorAdmin
        if is_user_regulator(user):
            if not user_in_group(obj, "PlatformAdmin") and obj.pk != user.pk:
                use_admin_fieldsets = True

        # PlatformAdmin
        if user_in_group(user, "PlatformAdmin"):
            if (user_in_group(obj, "RegulatorAdmin") or user_in_group(obj, "PlatformAdmin")) and obj.pk != user.pk:
                use_admin_fieldsets = True

        fieldsets = self.admin_fieldsets if use_admin_fieldsets else self.standard_fieldsets
        readonly_fields = self.get_readonly_fields(request, obj)

        # A tuple in "fields" is a row of several fields: look inside it, or a read-only field already in a
        # row, such as the email of one's own account, would be shown a second time below.
        existing_fields = {
            field for _, opts in fieldsets for row in opts.get("fields", []) for field in (row if isinstance(row, tuple) else (row,))
        }

        extra_fields = [f for f in readonly_fields if f not in existing_fields]

        if extra_fields:
            if is_user_operator(user) and "get_permissions_groups" in extra_fields:
                extra_fields.remove("get_permissions_groups")

            # A tuple inside "fields" is one row, which puts each action beside the field it changes.
            # An action with no button for this account (a link awaiting approval, your own account)
            # is left out.
            for field, action in (("get_2FA_activation", "reset_2FA_action"), ("get_is_administrator", "administrator_action")):
                if action in extra_fields:
                    extra_fields.remove(action)
                    if field in extra_fields and getattr(self, action)(obj):
                        extra_fields[extra_fields.index(field)] = (field, action)

            fieldsets = list(fieldsets) + [
                (
                    _("Additional information"),
                    {"fields": tuple(extra_fields)},
                )
            ]

        return fieldsets

    def get_list_display(self, request):
        list_display = super().get_list_display(request)

        if user_in_group(request.user, "PlatformAdmin"):
            fields_to_exclude = ["get_companies", "get_is_administrator", "get_is_approved"]
            list_display = [field for field in list_display if field not in fields_to_exclude]

        if user_in_group(request.user, "ObserverAdmin"):
            fields_to_exclude = ["get_companies", "get_regulators", "is_active", "get_is_administrator", "get_is_approved"]
            list_display = [field for field in list_display if field not in fields_to_exclude]

        if user_in_group(request.user, "RegulatorUser"):
            fields_to_exclude = ["get_regulators", "get_observers", "get_is_administrator", "get_is_approved"]
            list_display = [field for field in list_display if field not in fields_to_exclude]
        if user_in_group(request.user, "RegulatorAdmin"):
            fields_to_exclude = ["get_observers", "get_is_administrator", "get_is_approved"]
            list_display = [field for field in list_display if field not in fields_to_exclude]
        if user_in_group(request.user, "OperatorAdmin"):
            fields_to_exclude = [
                "get_companies",
                "get_regulators",
                "get_observers",
                "is_active",
                "get_permissions_groups",
            ]
            list_display = [field for field in list_display if field not in fields_to_exclude]
            list_display = [*list_display, "account_actions"]
        else:
            list_display = [*list_display, "reset_2FA_column"]

        return list_display

    def get_queryset(self, request):
        queryset = (
            super()
            .get_queryset(request)
            .annotate(
                # Both device types, so the column keeps matching what user_has_device() reported
                # and the has_2fa ordering agrees with the value shown.
                has_2fa=Exists(TOTPDevice.objects.filter(user=OuterRef("pk"), confirmed=True))
                | Exists(StaticDevice.objects.filter(user=OuterRef("pk"), confirmed=True)),
                is_current_user=Q(pk=request.user.pk),
                can_reset_2FA=self.reset_2FA_rule(request),
            )
        )
        user = request.user

        PlatformAdminGroupId = get_group_id(name="PlatformAdmin")
        RegulatorAdminGroupId = get_group_id(name="RegulatorAdmin")
        observerAdminGroupId = get_group_id(name="ObserverAdmin")
        observerUserGroupId = get_group_id(name="ObserverUser")

        # Platform Admin
        if user_in_group(user, "PlatformAdmin"):
            return queryset.filter(
                Q(groups=None)
                | Q(
                    groups__in=[
                        PlatformAdminGroupId,
                        RegulatorAdminGroupId,
                        observerAdminGroupId,
                    ]
                )
            )
        # Regulator Admin
        if user_in_group(user, "RegulatorAdmin"):
            return queryset.exclude(
                groups__in=[
                    PlatformAdminGroupId,
                    observerUserGroupId,
                    observerAdminGroupId,
                ]
            ).filter(Q(regulators=user.regulators.first()) | Q(regulators=None))
        # Regulator User
        if user_in_group(user, "RegulatorUser"):
            return queryset.exclude(
                Q(groups=None)
                | Q(
                    groups__in=[
                        PlatformAdminGroupId,
                        RegulatorAdminGroupId,
                        observerUserGroupId,
                        observerAdminGroupId,
                    ]
                ),
            ).filter(Q(regulators=user.regulators.first()) | (Q(regulators=None) & regulator_user_visible_users(user)))
        # Observer Admin
        if user_in_group(user, "ObserverAdmin"):
            return queryset.filter(Q(observers=user.observers.first()))
        # Operator Admin
        if user_in_group(user, "OperatorAdmin"):
            company_in_use = get_active_company_from_session(request)

            return (
                queryset.filter(
                    companies__in=[company_in_use],
                )
                .annotate(
                    is_company_admin=Exists(
                        CompanyUser.objects.filter(
                            user=OuterRef("pk"),
                            company=company_in_use,
                            is_company_administrator=True,
                        )
                    ),
                    is_approved=Exists(
                        CompanyUser.objects.filter(
                            user=OuterRef("pk"),
                            company=company_in_use,
                            approved=True,
                        )
                    ),
                    has_pending_company_link=Exists(
                        CompanyUser.objects.filter(
                            user=OuterRef("pk"),
                            company=company_in_use,
                            approved=False,
                        ).exclude(user=user)
                    ),
                )
                .distinct()
            )
        return queryset

    def is_awaiting_approval(self, request, obj):
        """
        An account whose link to the operator has not been approved yet. The only thing an operator
        admin may do with it is approve or reject that suggestion, so everything else is withheld
        until then.
        """
        if obj is None:
            return False

        # Django asks for change and delete permission many times while rendering one page, and the
        # answer costs queries, so it is kept on the instance it was asked about. Queried rather
        # than read off the has_pending_company_link annotation because the permission methods also
        # receive objects that never went through get_queryset, such as the one response_add hands
        # back straight from form.save().
        if not hasattr(obj, "_awaiting_approval"):
            obj._awaiting_approval = (
                user_in_group(request.user, "OperatorAdmin")
                and (company_in_use := get_active_company_from_session(request)) is not None
                and CompanyUser.objects.filter(user=obj, company=company_in_use, approved=False).exclude(user=request.user).exists()
            )

        return obj._awaiting_approval

    def has_change_permission(self, request, obj=None):
        user = request.user
        if self.is_awaiting_approval(request, obj):
            return False
        if obj and user_in_group(user, "RegulatorUser") and (obj == user or is_user_operator(obj) or user_in_group(obj, "IncidentUser")):
            return True
        return super().has_change_permission(request, obj)

    def deletes_only_if_unused(self, request, obj) -> bool:
        """
        A regulator deletes an operator or incident-user account for good, with whatever points to it lost
        or orphaned: only one never used, typically created by mistake (#954). Delete is not offered for the
        others: turning off Active keeps them with their data.
        """
        user = request.user
        return (
            obj is not None
            and (user_in_group(user, "RegulatorAdmin") or user_in_group(user, "RegulatorUser"))
            and not (is_user_regulator(obj) or user_in_group(obj, "PlatformAdmin"))
        )

    def is_unused(self, obj: User) -> bool:
        return User.objects.filter(pk=obj.pk).filter(unused_account_filter()).exists()

    def has_delete_permission(self, request, obj=None):
        if self.is_awaiting_approval(request, obj):
            return False
        if self.deletes_only_if_unused(request, obj):
            return self.is_unused(obj) and super().has_delete_permission(request, obj)
        # The accounts of a regulator are the regulator administrator's to deactivate.
        if obj is not None and user_in_group(request.user, "RegulatorUser"):
            return False
        if obj:
            if (
                user_in_group(obj, "RegulatorUser")
                or user_in_group(obj, "RegulatorAdmin")
                or user_in_group(obj, "PlatformAdmin")
                or user_in_group(obj, "OperatorAdmin")
            ) and obj.logentry_set.all().count() > 0:
                return False
        return super().has_delete_permission(request, obj)

    def save_model(self, request, obj, form, change):
        user = request.user
        super().save_model(request, obj, form, change)
        if change and "email" in form.cleaned_data:
            # Compared lowercased, as User.save() stores it: a change of case only is the same address.
            old_email = form.initial["email"].lower()
            if obj.email != old_email:
                self.reset_account_for_new_email(request, obj, old_email)
        if not change:
            # in ObserverAdmin we can only add user for our Observer entity and default is ObserverUser
            if user_in_group(user, "ObserverAdmin"):
                group, _ = Group.objects.get_or_create(name="ObserverUser")
                obj.observers.add(user.observers.first())
                obj.groups.add(group)

            # in RegulatorAdmin we can only add user for regulator and default is RegulatorUser
            if user_in_group(user, "RegulatorAdmin"):
                group, _ = Group.objects.get_or_create(name="RegulatorUser")
                obj.groups.add(group)

            # in RegulatorUser we can only add user for operators and default is OperatorUser
            # operators have to be created under companies
            if user_in_group(user, "RegulatorUser"):
                group, _ = Group.objects.get_or_create(name="OperatorUser")
                obj.groups.add(group)

            # OperatorAdmin user creation triggers post_save signal CompanyUser that assigns the operator group.
            if user_in_group(user, "OperatorAdmin"):
                is_admin = form.cleaned_data.get("is_administrator")
                company_in_use = get_active_company_from_session(request)
                if company_in_use:
                    CompanyUser.objects.create(
                        user=obj,
                        company=company_in_use,
                        approved=True,
                        is_company_administrator=is_admin,
                    )

            # in PlatformAdmin we add by default platformadmin
            # if we are not in a popup we create a platformAdmin
            if user_in_group(user, "PlatformAdmin") and "to_field=id&_popup" not in request.get_full_path():
                group, _ = Group.objects.get_or_create(name="PlatformAdmin")
                obj.groups.add(group)
                set_platform_admin_permissions(obj)

    def reset_account_for_new_email(self, request, user: User, old_email: str) -> None:
        """
        The new address is the account's login, but nobody has shown it belongs to the account's
        holder, and the password and 2FA are still those of whoever held it before (#888). Reset
        both, so that only the owner of the new mailbox can take the account back through the
        reset link, which verifies the address again.
        """
        # A random but usable password: PasswordResetForm skips accounts with an unusable one,
        # which would also block "Forgot password" with the new address.
        user.set_password(RegistrationForm.generate_temporary_password())
        user.email_verified = False
        user.save(update_fields=["password", "email_verified"])
        for device in devices_for_user(user, confirmed=None):
            device.delete()
        force_logout_user(user)

        self.log_change(request, user, f"Changed the email address from {old_email} to {user.email}; reset the password and the 2FA.")
        if user.is_active:
            message = _("A password reset link has been sent to %(user)s. The user has to set a new password and set up 2FA again.")
        else:
            # PasswordResetForm skips inactive accounts.
            message = _(
                "The account %(user)s is inactive, so no password reset link has been sent. "
                "Once it is reactivated, the user sets a new password with “Password forgotten?” on the login page."
            )
        messages.warning(request, message % {"user": user.email})

        def send_emails():
            reset_form = CustomPasswordResetForm(
                {"email": user.email},
                require_captcha=False,
                subject_language=settings.LANGUAGE_CODE,
                body_in_all_languages=True,
            )
            if reset_form.is_valid():
                # Not the usual reset email, which says the user asked for it: here an administrator did.
                reset_form.save(
                    request=request,
                    use_https=request.is_secure(),
                    email_template_name="registration/email_changed_reset_email.html",
                    subject_template_name="registration/email_changed_reset_subject.txt",
                    extra_email_context={
                        "contact_email": REGULATOR_CONTACT["contact_email"] or "",
                        "timeout_minutes": str(settings.PASSWORD_RESET_TIMEOUT // 60),
                    },
                )

            # No link in it: the previous address may no longer be the user's.
            html_message = render_to_string_multi_languages(
                "emails/email_address_changed.html",
                # Masked: the previous mailbox may have passed to someone else, who must not learn the new login.
                {"site_name": SITE_NAME, "regulator": REGULATOR_CONTACT, "new_email": mask_email(user.email)},
            )
            with translation.override(settings.LANGUAGE_CODE):
                subject = _("The email address of your %(site_name)s account has been changed") % {"site_name": SITE_NAME}
            send_html_email(subject, html_message, [old_email])

        transaction.on_commit(send_emails)

    # OperatorAdmin (remove the link with the company)
    def delete_model(self, request, obj):
        if user_in_group(request.user, "OperatorAdmin"):
            company_in_use = get_active_company_from_session(request)
            if company_in_use:
                obj.companies.remove(company_in_use)
                self.log_change(request, obj, "Removed from the operator.")
                return

        # A platform or regulator account that has been used keeps its history: it is deactivated. One never
        # used, typically created by mistake, has none to keep (#954).
        if (user_in_group(obj, "PlatformAdmin") or is_user_regulator(obj)) and not self.is_unused(obj):
            obj.is_active = False
            obj.save()
            self.log_change(request, obj, "Deactivated instead of deleted.")
        else:
            obj.delete()

    def response_delete(self, request, obj_display, obj_id):
        # delete_model keeps some accounts: Django's "deleted successfully" would then be false.
        if IS_POPUP_VAR in request.POST or not User.objects.filter(pk=obj_id).exists():
            return super().response_delete(request, obj_display, obj_id)

        if user_in_group(request.user, "OperatorAdmin"):
            message = _("%(user)s has been removed from your operator. The account itself is kept.")
        else:
            message = _("%(user)s has been deactivated, not deleted: an account that has been used is kept with its history.")
        self.message_user(request, message % {"user": obj_display}, messages.WARNING)
        changelist_url = reverse("admin:governanceplatform_user_changelist", current_app=self.admin_site.name)
        filters = {"preserved_filters": self.get_preserved_filters(request), "opts": self.opts}
        return redirect(add_preserved_filters(filters, changelist_url))

    def has_export_permission(self, request):
        return self.has_view_permission(request)


@admin.register(Functionality, site=admin_site)
class FunctionalityAdmin(CustomTranslatableAdmin):
    form = FunctionalityAdminForm
    list_display = ["type", "name_display", "is_active", "get_roles"]
    list_display_links = ["type", "name_display"]
    fields = (
        "type",
        "name",
        "description",
        "is_active",
        "roles",
    )
    filter_horizontal = ["roles"]
    search_fields = ["translations__name"]
    order_list = ["type"]
    translated_fields = ["name", "description"]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("roles")

    def get_fields(self, request, obj=None):
        fields = super().get_fields(request, obj)
        if obj is not None and obj.type == "incidents" and self.has_change_permission(request, obj):
            fields = (*fields, "confirm_deactivation")
        return fields

    # Deleting the row would switch incident notification off without the ongoing-incident check.
    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.type == "incidents":
            return False
        return super().has_delete_permission(request, obj)

    @admin.display(description=_("Roles"))
    def get_roles(self, obj):
        return ", ".join(role.name for role in obj.roles.all())


for name, method in generate_display_methods(["name"]).items():
    setattr(FunctionalityAdmin, name, method)


@admin.register(APIModuleAccess, site=admin_site)
class APIModuleAccessAdmin(ModelAdmin):
    form = APIModuleAccessAdminForm
    list_display = ["module", "get_roles"]
    fields = ("roles",)
    filter_horizontal = ["roles"]
    ordering = ["module"]

    # The migration creates one row per API module; admins only choose its roles.
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("roles")

    @admin.display(description=_("Roles"))
    def get_roles(self, obj):
        return ", ".join(role.name for role in obj.roles.all())


@admin.register(Regulator, site=admin_site)
class RegulatorAdmin(CustomTranslatableAdmin):
    list_display = ["name_display", "full_name_display", "description_display"]
    search_fields = [
        "translations__name",
        "translations__full_name",
        "translations__description",
    ]
    fields = (
        "name",
        "full_name",
        "description",
        "country",
        "address",
        "email_for_notification",
        "functionalities",
    )

    filter_horizontal = [
        "functionalities",
    ]
    translated_fields = ["name", "full_name", "description"]

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = super().get_readonly_fields(request, obj)
        user = request.user
        # only the platform admin can change the functionalities
        if not user_in_group(user, "PlatformAdmin"):
            readonly_fields += ("functionalities",)

        return readonly_fields

    inlines = (userRegulatorInline,)

    def has_change_permission(self, request, obj=None):
        user = request.user
        if user_in_group(user, "RegulatorAdmin") and obj != user.regulators.first():
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        user = request.user
        if user_in_group(user, "RegulatorAdmin") and obj != user.regulators.first():
            return False
        return super().has_delete_permission(request, obj)


for name, method in generate_display_methods(["name", "full_name", "description"]).items():
    setattr(RegulatorAdmin, name, method)


class ObserverRegulationInline(StackedInline):
    model = ObserverRegulation
    verbose_name = _("Observer regulation")
    filter_horizontal = ("sectors",)
    verbose_name_plural = _("Observer regulations")
    extra = 0
    min_num = 0
    collapsible = True

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("regulation").prefetch_related("regulation__translations", "sectors")

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "sectors":
            # exclude parent with children from the list
            kwargs["queryset"] = Sector.objects.annotate(child_count=Count("children")).exclude(parent=None, child_count__gt=0)

        return super().formfield_for_manytomany(db_field, request, **kwargs)


class ObserverUserInline(TabularInline):
    model = ObserverUser
    verbose_name = _("Observer user")
    verbose_name_plural = _("Observer users")
    extra = 0
    unlink_title = _("Remove this account from the observer")
    unlink_message = _("This account will be removed from the observer when you save. It is not deleted.")
    min_num = 0

    def get_queryset(self, request):
        qs = super().get_queryset(request).filter(user__is_active=True)
        user = request.user
        # Platform Admin
        if user_in_group(user, "PlatformAdmin"):
            return qs.filter(is_observer_administrator=True)
        return qs

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "user":
            ObserverAdminGroupID = get_group_id(name="ObserverAdmin")
            ObserverUserGroupID = get_group_id(name="ObserverUser")
            user = request.user
            current_id = None
            if "object_id" in request.resolver_match.kwargs:
                current_id = request.resolver_match.kwargs["object_id"]
            # Active accounts only: saving an ObserverUser reactivates its account (signals.py).
            if user_in_group(user, "PlatformAdmin"):
                kwargs["queryset"] = User.objects.filter(
                    Q(groups=None)
                    | Q(
                        groups__in=[ObserverAdminGroupID],
                        observers=None,
                    )
                    | Q(
                        groups__in=[ObserverAdminGroupID],
                        observers=current_id,
                    ),
                    is_active=True,
                )
            # Observer Admin
            if user_in_group(user, "ObserverAdmin"):
                kwargs["queryset"] = User.objects.filter(
                    Q(
                        groups__in=[ObserverAdminGroupID],
                        observers=None,
                    )
                    | Q(
                        groups__in=[ObserverAdminGroupID, ObserverUserGroupID],
                        observers=user.observers.first(),
                    ),
                    is_active=True,
                )

        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)
        if user_in_group(request.user, "PlatformAdmin") and "is_observer_administrator" in formset.form.base_fields:
            formset.form.base_fields["is_observer_administrator"].widget = forms.HiddenInput()
            formset.form.base_fields["is_observer_administrator"].initial = True

        if not user_in_group(request.user, "PlatformAdmin"):
            if "can_export_incidents" in formset.form.base_fields:
                formset.form.base_fields["can_export_incidents"].widget = forms.HiddenInput()

        formset.empty_permitted = False
        return formset

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = super().get_readonly_fields(request, obj)
        user = request.user
        # only the platform admin can change the can_export_incidents
        if not user_in_group(user, "PlatformAdmin"):
            readonly_fields += ("can_export_incidents",)

        return readonly_fields


class ObserverConnectorInline(TabularInline):
    model = ObserverConnector
    fields = ("name", "connector_type", "is_active")
    readonly_fields = ("name", "connector_type", "is_active")
    show_change_link = True
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        user = request.user
        # observers only see connectors of the types PlatformAdmin allowed them
        if user_in_group(user, "ObserverAdmin"):
            observer = user.observers.first()
            allowed = observer.allowed_connector_types or [] if observer else []
            return queryset.filter(connector_type__in=allowed)
        return queryset


@admin.register(Observer, site=admin_site)
class ObserverAdmin(CustomTranslatableAdmin):
    form = ObserverAdminForm

    class Media:
        css = {"all": ("admin/css/observer_admin.css",)}

    list_display = [
        "name_display",
        "full_name_display",
        "description_display",
    ]
    search_fields = [
        "translations__name",
        "translations__full_name",
        "translations__description",
    ]
    translated_fields = ["name", "description", "full_name"]

    inlines = (
        ObserverUserInline,
        ObserverRegulationInline,
        ObserverConnectorInline,
    )

    def get_fieldsets(self, request, obj=None):
        fields = [
            "name",
            "full_name",
            "description",
            "country",
            "address",
            "email_for_notification",
            "notification_mode",
        ]
        # the allowed-connectors filter is PlatformAdmin-only and hidden from observers
        if user_in_group(request.user, "PlatformAdmin"):
            fields.append("allowed_connector_types")
        return [(None, {"fields": fields})]

    def has_change_permission(self, request, obj=None):
        user = request.user
        if user_in_group(user, "ObserverAdmin") and obj != user.observers.first():
            return False
        return super().has_change_permission(request, obj)

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        user = request.user
        # Observer Admin
        if user_in_group(user, "ObserverAdmin"):
            return queryset.filter(
                user=user,
            )

        return queryset

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        # switch off connectors whose type is no longer allowed for this observer
        obj.deactivate_disallowed_connectors()


@admin.register(ObserverConnector, site=admin_site)
class ObserverConnectorAdmin(ModelAdmin):
    form = ObserverConnectorAdminForm
    list_display = ["name", "observer", "connector_type", "is_active"]
    list_filter = ["connector_type", "is_active"]

    def get_fields(self, request, obj=None):
        fields = ["connector_type", "name", "is_active"]
        if obj is None:
            return fields

        impl = obj.get_impl()
        fields += [f"config__{field_name}" for field_name in impl.config_form().fields]
        if impl.requires_secret:
            fields.append("secret")
        fields.append("test_button")
        return fields

    def save_model(self, request, obj, form, change):
        if not change and user_in_group(request.user, "ObserverAdmin"):
            obj.observer = request.user.observers.first()
        super().save_model(request, obj, form, change)

    def response_add(self, request, obj, post_url_continue=None):
        # two-step flow: the type-specific configuration fields only exist on the
        # change view, so land there right after the connector is created
        messages.info(request, _("Now complete the connector configuration below."))
        return redirect(reverse("admin:governanceplatform_observerconnector_change", args=[obj.pk]))

    def get_form(self, request, obj=None, **kwargs):
        if obj is not None:
            impl = obj.get_impl()
            # per-type fields must be declared on the form class for modelform_factory
            attrs = {f"config__{field_name}": field for field_name, field in impl.config_form().fields.items()}
            if impl.requires_secret:
                attrs["secret"] = forms.CharField(
                    widget=UnfoldAdminPasswordWidget,
                    required=False,
                    label=impl.secret_label,
                )
            kwargs["form"] = type(self.form)("DynamicObserverConnectorAdminForm", (self.form,), attrs)
        form = super().get_form(request, obj, **kwargs)
        # observers may only pick connector types PlatformAdmin allowed for their observer
        if user_in_group(request.user, "ObserverAdmin") and "connector_type" in form.base_fields:
            observer = request.user.observers.first()
            allowed = set(observer.allowed_connector_types or []) if observer else set()
            field = form.base_fields["connector_type"]
            field.choices = [choice for choice in field.choices if choice[0] == "" or choice[0] in allowed]
        return form

    def get_readonly_fields(self, request, obj=None):
        if obj is None:
            return ()
        return ("connector_type", "test_button")

    def has_change_permission(self, request, obj=None):
        user = request.user
        if user_in_group(user, "ObserverAdmin") and obj and obj.observer != user.observers.first():
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        user = request.user
        if user_in_group(user, "ObserverAdmin") and obj and obj.observer != user.observers.first():
            return False
        return super().has_delete_permission(request, obj)

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        user = request.user
        if user_in_group(user, "ObserverAdmin"):
            observer = user.observers.first()
            allowed = observer.allowed_connector_types or [] if observer else []
            # hide connectors of types no longer allowed for this observer
            return queryset.filter(observer__user=user, connector_type__in=allowed)

        return queryset

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "observer" and user_in_group(request.user, "ObserverAdmin"):
            kwargs["queryset"] = Observer.objects.filter(user=request.user)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    @admin.display(description="")
    def test_button(self, obj):
        if not obj or not obj.pk:
            return ""
        url = reverse("admin:observerconnector-test-connection", args=[obj.pk])
        return format_html(
            """
            <button type="button" class="admin-button admin-button--primary connector-test-btn" data-url="{}">{}</button>
            <span id="connector-test-result"></span>
            <p id="connector-test-help" class="help">{}</p>
            """,
            url,
            _("Test connection"),
            _("Before testing the connection, make sure to save the configuration."),
        )

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "<int:connector_id>/test-connection/",
                self.admin_site.admin_view(self.test_connection_view),
                name="observerconnector-test-connection",
            ),
        ]
        return custom_urls + urls

    def test_connection_view(self, request, connector_id):
        try:
            connector = ObserverConnector.objects.get(pk=connector_id)
        except ObserverConnector.DoesNotExist:
            return JsonResponse({"success": False, "message": _("Connector not found.")}, status=404)

        if not self.has_change_permission(request, connector):
            raise Http404()

        if request.method != "POST":
            return JsonResponse({"success": False, "message": _("Method not allowed.")}, status=405)

        user = request.user

        if not (user_in_group(user, "ObserverAdmin") and connector.observer == user.observers.first()):
            return JsonResponse({"success": False, "message": _("Permission denied.")}, status=403)

        ok, message = connector.get_impl().test_connection()
        return JsonResponse({"success": ok, "message": message})

    class Media:
        js = ("admin/js/connector_test_button.js",)
        css = {"all": ("admin/css/connector_test_button.css",)}


for name, method in generate_display_methods(["name", "full_name", "description"]).items():
    setattr(ObserverAdmin, name, method)


@admin.register(Regulation, site=admin_site)
class RegulationAdmin(CustomTranslatableAdmin):
    list_display = ["label_display", "get_regulators"]
    search_fields = ["translations__label", "regulators__translations__name"]
    fields = (
        "label",
        "regulators",
    )
    filter_horizontal = [
        "regulators",
    ]
    translated_fields = ["label"]


for name, method in generate_display_methods(["label"]).items():
    setattr(RegulationAdmin, name, method)


@admin.register(ScriptLogEntry, site=admin_site)
class ScriptLogEntryAdmin(ModelAdmin):
    list_display = ["action_time", "action", "object_repr", "additional_info"]
    readonly_fields = [
        "action_time",
        "action",
        "object_id",
        "object_repr",
        "additional_info",
    ]
    search_fields = ["object_repr"]
