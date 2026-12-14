import pytest
from django.test import RequestFactory

from governanceplatform.admin import admin_site
from governanceplatform.widgets import ColorPickerWidget
from reporting.admin import ColorInline
from reporting.models import Color, Configuration
from securityobjectives.admin import MaturityLevelAdmin
from securityobjectives.models import MaturityLevel


@pytest.mark.parametrize(
    ("admin_class", "parent_model", "model"),
    [(ColorInline, Configuration, Color), (MaturityLevelAdmin, MaturityLevel, MaturityLevel)],
)
def test_colour_fields_use_the_colour_picker(admin_class, parent_model, model):
    model_admin = admin_class(parent_model, admin_site)

    formfield = model_admin.formfield_for_dbfield(model._meta.get_field("color"), RequestFactory().get("/"))

    assert isinstance(formfield.widget, ColorPickerWidget)


def test_colour_picker_keeps_the_value_of_an_inline_row():
    """Unfold's template named its Alpine variable after the field: the hyphens of an inline row's name made
    it an invalid expression, and the row was posted without its colour."""
    rendered = ColorPickerWidget().render("colors-0-color", "#ef7d00")

    assert 'name="colors-0-color" x-model="colorValue"' in rendered
    assert "x-data=\"{'colorValue': '#ef7d00'}\"" in rendered
    assert "colorWidget" not in rendered
