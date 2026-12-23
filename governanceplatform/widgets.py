from django.utils.translation import gettext_lazy as _
from import_export import widgets
from unfold.widgets import UnfoldAdminColorInputWidget, UnfoldAdminSelect2Widget

from .settings import LANGUAGES


# Custom widget to handle translated M2M relationships
class TranslatedNameM2MWidget(widgets.ManyToManyWidget):
    def clean(self, value, row=None, *args, **kwargs):
        if not value:
            return self.model.objects.none()

        names = value.split(self.separator)
        languages = [lang[0] for lang in LANGUAGES]

        instances = []
        for name in names:
            for lang_code in languages:
                instance = self.model._parler_meta.root_model.objects.filter(
                    **{self.field: name.strip()},
                    language_code=lang_code,
                ).first()

                if instance is not None:
                    instances.append(instance.master_id)
                    break

        return instances


# Custom widget to handle translated ForeignKey relationships
class TranslatedNameWidget(widgets.ForeignKeyWidget):
    def clean(self, value, row=None, *args, **kwargs):
        if not value:
            return None

        languages = [lang[0] for lang in LANGUAGES]

        for lang_code in languages:
            instance = self.model._parler_meta.root_model.objects.filter(
                **{self.field: value.strip()},
                language_code=lang_code,
            ).first()

            if instance is not None:
                return instance.master
        return None


class ColorPickerWidget(UnfoldAdminColorInputWidget):
    """Unfold's colour picker, made to work in an inline (see the template)."""

    template_name = "widgets/color_picker.html"


class MultilineSelectWidget(UnfoldAdminSelect2Widget):
    """Search long labels in Unfold. Options can provide data-title and data-path for a two-level display."""

    def __init__(self, attrs=None, choices=()):
        super().__init__({"data-multiline": "", "data-cancel": _("Cancel"), **(attrs or {})}, choices)

    class Media:
        css = {"screen": ("css/admin_multiline_select.css",)}
        js = ("js/admin_multiline_select.js",)
