from typing import TYPE_CHECKING

from colorfield.fields import ColorField
from django import forms
from django.contrib import messages
from django.contrib.admin.utils import unquote
from django.template.loader import render_to_string
from django.utils.translation import gettext_lazy as _
from unfold.contrib.forms.widgets import WysiwygWidget

from .helpers import can_change_or_delete_obj, filter_languages_not_translated
from .widgets import ColorPickerWidget

if TYPE_CHECKING:
    from collections.abc import Sequence

    from .email import EmailPlaceholder


class TranslationUpdateMixin:
    def after_save_instance(self, instance, row, **kwargs):
        fields = instance._parler_meta.get_all_fields()
        defaults = {}
        for field in fields:
            field_value = getattr(instance, field)
            defaults[field] = field_value
        instance.translations.update_or_create(
            master_id=instance.id,
            language_code=instance.language_code,
            defaults=defaults,
        )


class PermissionMixin:
    # Set by admins whose form keeps some fields editable for the lifetime of the
    # object. Changing it relaxes the "in use" half of the change rule only:
    # ownership is still enforced, and deletion stays strict either way.
    change_ignores_in_use = False

    def has_change_permission(self, request, obj=None):
        permission = super().has_change_permission(request, obj)
        if obj and permission:
            permission = can_change_or_delete_obj(request, obj, ignore_in_use=self.change_ignores_in_use)
        return permission

    def has_delete_permission(self, request, obj=None):
        permission = super().has_delete_permission(request, obj)
        if obj and permission:
            permission = can_change_or_delete_obj(request, obj)
        return permission

    def render_change_form(self, request, context, add=False, change=False, form_url="", obj=None):
        has_permission = obj and not self.has_change_permission(request, obj)
        if has_permission:
            context.update(
                {
                    "show_save": False,
                    "show_save_and_continue": False,
                    "show_save_and_add_another": False,
                }
            )
        form = super().render_change_form(request, context, add, change, form_url, obj)
        if has_permission:
            form = filter_languages_not_translated(form)
        return form

    def delete_queryset(self, request, queryset):
        all_deleted = True
        for obj in queryset:
            if not can_change_or_delete_obj(request, obj):
                queryset = queryset.exclude(id=obj.id)
                all_deleted = False
        if not all_deleted:
            messages.add_message(
                request,
                messages.WARNING,
                "Some objects haven't been deleted because they are in used or you are not the owner",
            )
        super().delete_queryset(request, queryset)


class ShowReminderForTranslationsMixin:
    reminder_message = _("Save your changes before you leave the tab of the respective language.")

    def _add_reminder_message(self, request):
        messages.warning(request, self.reminder_message)

    # Only while the form is on screen. A save redirects to the changelist, where a
    # reminder about leaving a language tab has nothing to refer to.
    def change_view(self, request, object_id, form_url="", extra_context=None):
        obj = self.get_object(request, unquote(object_id))
        if request.method == "GET" and obj is not None and self.has_change_permission(request, obj):
            self._add_reminder_message(request)
        return super().change_view(request, object_id, form_url, extra_context)

    def add_view(self, request, form_url="", extra_context=None):
        if request.method == "GET" and self.has_add_permission(request):
            self._add_reminder_message(request)
        return super().add_view(request, form_url, extra_context)


class ColorPickerMixin:
    """Edits each ColorField with Unfold's colour picker.

    ColorField's own widget expects Bootstrap's styles, which the admin does not load, and ColorField sets
    that widget itself, so formfield_overrides cannot replace it.
    """

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        formfield = super().formfield_for_dbfield(db_field, request, **kwargs)
        if isinstance(db_field, ColorField):
            formfield.widget = ColorPickerWidget()
        return formfield


class EmailPlaceholdersMixin:
    """Lists the placeholders of an email template admin in a dialog, opened from the fieldset holding the content,
    and edits the content, which is HTML, in a rich-text editor.

    The dialog goes in the fieldset description rather than in a change form template, which some admins
    already take from another mixin (ExportActionModelAdmin).
    """

    email_placeholders: Sequence[EmailPlaceholder] = ()

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == "content":
            kwargs["widget"] = WysiwygWidget
        return super().formfield_for_dbfield(db_field, request, **kwargs)

    def get_fieldsets(self, request, obj=None):
        help_dialog = render_to_string("admin/includes/email_placeholders_help.html", {"email_placeholders": self.email_placeholders})
        return [
            (name, {**options, "description": help_dialog}) if "content" in options["fields"] else (name, options)
            for name, options in super().get_fieldsets(request, obj)
        ]

    @property
    def media(self):
        return super().media + forms.Media(js=["js/admin_email_placeholders.js"])


class FunctionalityMixin:
    def has_module_permission(self, request):
        return self.model._meta.app_label in request.user.get_module_permissions() and super().has_module_permission(request)
