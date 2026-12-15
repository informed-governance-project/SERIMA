from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from django.contrib.auth.models import AnonymousUser, Group
from django.core.exceptions import DisallowedRedirect
from django.test import RequestFactory, override_settings
from django.urls import reverse

from governanceplatform import helpers
from governanceplatform.models import User


def test_table_exists(monkeypatch):
    """Return whether the requested table is present in the database schema."""
    monkeypatch.setattr(helpers.connection.introspection, "table_names", lambda: ["users", "incidents"])

    assert helpers.table_exists("users") is True
    assert helpers.table_exists("missing") is False


def test_generate_token(monkeypatch):
    """Generate a URL-safe token limited to 32 characters."""
    monkeypatch.setattr(helpers.secrets, "token_urlsafe", lambda length: "a" * length + "ignored")

    assert helpers.generate_token() == "a" * 32


def _user_in_groups(email: str, *group_names: str):
    user = User.objects.create(email=email)
    for name in group_names:
        user.groups.add(Group.objects.get_or_create(name=name)[0])
    return user


@pytest.mark.django_db()
def test_user_in_group_matches_only_the_groups_the_user_has():
    """Check group membership against the user's own groups."""
    user = _user_in_groups("regulator-admin@example.org", "RegulatorAdmin")

    assert helpers.user_in_group(user, "RegulatorAdmin") is True
    assert helpers.user_in_group(user, "RegulatorUser") is False


@pytest.mark.parametrize(
    "helper",
    [helpers.user_in_group, helpers.is_user_regulator, helpers.is_user_operator, helpers.is_observer_user],
)
def test_role_helpers_reject_anonymous_users(helper):
    """These wrappers exist to absorb the AnonymousUser that request.user may hold."""
    extra_args = ("RegulatorAdmin",) if helper is helpers.user_in_group else ()

    assert helper(AnonymousUser(), *extra_args) is False


@pytest.mark.django_db()
@pytest.mark.parametrize(
    ("helper", "matching_group", "foreign_group"),
    [
        (helpers.is_user_regulator, "RegulatorUser", "OperatorUser"),
        (helpers.is_user_operator, "OperatorAdmin", "ObserverAdmin"),
        (helpers.is_observer_user, "ObserverUser", "RegulatorAdmin"),
    ],
)
def test_role_helpers_accept_one_of_their_groups(helper, matching_group, foreign_group):
    """Recognize users belonging to one of the groups for each supported role."""
    assert helper(_user_in_groups(f"{matching_group}@example.org", matching_group)) is True
    assert helper(_user_in_groups(f"{foreign_group}@example.org", foreign_group)) is False


def test_get_active_company_from_session():
    """Return the user's company selected in the current session."""
    company = object()
    companies = MagicMock()
    companies.filter.return_value.first.return_value = company
    request = SimpleNamespace(session={"company_in_use": 42}, user=SimpleNamespace(companies=companies))

    assert helpers.get_active_company_from_session(request) is company
    companies.filter.assert_called_once_with(id=42)


def test_get_active_company_from_session_without_selected_company():
    """Return no company when the session has no active company selection."""
    companies = MagicMock()
    request = SimpleNamespace(session={}, user=SimpleNamespace(companies=companies))

    assert helpers.get_active_company_from_session(request) is None
    companies.filter.assert_not_called()


def test_set_creator_sets_current_regulator_on_new_object():
    """Assign the current regulator as the creator of a new object."""
    regulator = SimpleNamespace(id=9)
    request = SimpleNamespace(user=SimpleNamespace(regulators=SimpleNamespace(first=lambda: regulator)))
    obj = SimpleNamespace(creator_name=None, creator_id=None)

    assert helpers.set_creator(request, obj, change=False) is obj
    assert obj.creator_name is regulator
    assert obj.creator_id == 9


def test_can_change_or_delete_unsaved_object():
    """Allow changes to an object that has not been saved yet."""
    request = SimpleNamespace()
    obj = SimpleNamespace(pk=None)

    assert helpers.can_change_or_delete_obj(request, obj) is True


def test_can_change_or_delete_unused_object_owned_by_regulator(monkeypatch):
    """Allow only the regulator owning an unused object to modify it."""
    regulator = object()
    other_regulator = object()
    owner_request = SimpleNamespace(user=SimpleNamespace(regulators=SimpleNamespace(first=lambda: regulator)))
    other_request = SimpleNamespace(user=SimpleNamespace(regulators=SimpleNamespace(first=lambda: other_regulator)))
    obj = SimpleNamespace(pk=4, creator=regulator, is_in_use=lambda: False, _meta=SimpleNamespace(verbose_name="workflow"))
    warning = MagicMock()
    monkeypatch.setattr(helpers.messages, "warning", warning)

    assert helpers.can_change_or_delete_obj(owner_request, obj) is True
    assert helpers.can_change_or_delete_obj(other_request, obj) is False
    warning.assert_called_once()


def test_can_change_or_delete_refuses_an_object_still_in_use(monkeypatch):
    """An object its owner still uses elsewhere is locked even for that owner."""
    regulator = object()
    request = SimpleNamespace(user=SimpleNamespace(regulators=SimpleNamespace(first=lambda: regulator)))
    obj = SimpleNamespace(pk=4, creator=regulator, is_in_use=lambda: True, _meta=SimpleNamespace(verbose_name="question"))
    monkeypatch.setattr(helpers.messages, "warning", MagicMock())

    assert helpers.can_change_or_delete_obj(request, obj) is False


def test_can_change_or_delete_treats_an_object_that_cannot_report_use_as_in_use(monkeypatch):
    """Without an is_in_use() the conservative answer is to refuse."""
    regulator = object()
    request = SimpleNamespace(user=SimpleNamespace(regulators=SimpleNamespace(first=lambda: regulator)))
    obj = SimpleNamespace(pk=4, creator=regulator, _meta=SimpleNamespace(verbose_name="sector"))
    monkeypatch.setattr(helpers.messages, "warning", MagicMock())

    assert helpers.can_change_or_delete_obj(request, obj) is False


def test_translated_queryset_adds_fallback_and_sort_annotations():
    """Add requested-language, fallback, and case-insensitive sort annotations."""
    initial = MagicMock()
    with_language_values = MagicMock()
    with_fallback = MagicMock()
    final = MagicMock()
    initial.annotate.return_value = with_language_values
    with_language_values.annotate.return_value = with_fallback
    with_fallback.annotate.return_value = final

    result = helpers.translated_queryset(initial, "fr", "en", ["label"], orderable=True)

    assert result is final
    assert set(initial.annotate.call_args.kwargs) == {"_label_lang", "_label_default"}
    assert set(with_language_values.annotate.call_args.kwargs) == {"_label"}
    assert set(with_fallback.annotate.call_args.kwargs) == {"_label_sort"}


@override_settings(PARLER_DEFAULT_LANGUAGE_CODE="en")
def test_annotate_translated_field_from_related_models(monkeypatch):
    """Annotate a related translated field with the configured language fallback."""
    monkeypatch.setattr(helpers.translation, "get_language", lambda: "fr")
    initial = MagicMock()
    translated = MagicMock()
    final = MagicMock()
    initial.annotate.return_value = translated
    translated.annotate.return_value = final

    result = helpers.annotate_translated_field_from_related_models(
        initial,
        full_path="sector__translations__label",
        annotated_name="sector_label",
    )

    assert result is final
    assert set(initial.annotate.call_args.kwargs) == {"_label_lang", "_label_default"}
    assert set(translated.annotate.call_args.kwargs) == {"sector_label"}


def test_generate_display_methods_for_direct_and_related_fields():
    """Generate admin display methods for direct and related translated fields."""
    methods = helpers.generate_display_methods(["label"], [("sector", "name")])
    admin = object()
    related = SimpleNamespace(safe_translation_getter=lambda field, any_language: "Energy")
    obj = SimpleNamespace(_label="Question", sector=related)

    assert methods["label_display"](admin, obj) == "Question"
    assert methods["label_display"].admin_order_field == "_label"
    assert methods["sector_display"](admin, obj) == "Energy"


@override_settings(LANGUAGE_CODE="en", LANGUAGES=(("en", "English"), ("fr", "French")))
def test_render_to_string_multi_languages_skips_identical_translation(monkeypatch):
    """Exclude duplicate non-default translations from multilingual rendering."""
    monkeypatch.setattr(helpers.translation, "override", lambda language: nullcontext())
    monkeypatch.setattr(helpers.translation, "gettext", lambda name: name)
    monkeypatch.setattr(helpers, "render_to_string", lambda template, context: "same content")

    assert helpers.render_to_string_multi_languages("email.html", {}) == "<h3>English (en)</h3>\n                same content"


@override_settings(LANGUAGE_CODE="en-us", LANGUAGES=[("en", "English"), ("fr", "French"), ("de", "German")])
def test_render_to_string_multi_languages_keeps_default_language_when_language_code_is_regional(monkeypatch):
    """Render English first and keep only the translations that differ from it, with LANGUAGE_CODE set to en-us."""
    monkeypatch.setattr(helpers.translation, "gettext", lambda name: name)
    rendered_by_language = {"en": "hello", "fr": "bonjour", "de": "hello"}
    monkeypatch.setattr(helpers, "render_to_string", lambda template, context: rendered_by_language[helpers.translation.get_language()])

    result = helpers.render_to_string_multi_languages("email.html", {})

    assert result == "<h3>English (en)</h3>\n                hello<hr><h3>French (fr)</h3>\n                bonjour"


def test_sanitize_html_removes_scripts_and_unsafe_styles():
    """Strip disallowed tags and CSS properties while retaining safe content."""
    html = '<p style="color: red; position: fixed">Safe</p><script>alert(1)</script>'

    sanitized = helpers.sanitize_html(html)

    assert sanitized == '<p style="color: red;">Safe</p>alert(1)'


def test_sanitize_html_keeps_what_the_rich_text_editor_writes():
    """Keep the paragraphs, quotes and underlines of the admin's rich-text editor (Trix)."""
    html = "<div>First</div><div>Second <u>line</u></div><blockquote>Quote</blockquote>"

    assert helpers.sanitize_html(html) == html


def test_render_to_string_multi_languages_sends_the_content_as_html(monkeypatch):
    """The content is HTML: sent sanitised, with no Markdown conversion of what it says."""
    monkeypatch.setattr(helpers, "render_to_string", lambda template, context: context["content"])
    content = SimpleNamespace(
        safe_translation_getter=lambda field, language_code: "<div>Use **bold**</div><script>x</script>",
        has_translation=lambda language_code: True,
    )

    result = helpers.render_to_string_multi_languages("email.html", {}, lambda text, obj: text, content=content, object=object())

    assert "<div>Use **bold**</div>x" in result


@override_settings(PARLER_DEFAULT_LANGUAGE_CODE="en", LANGUAGES=[("en", "English"), ("fr", "French"), ("de", "German")])
def test_render_to_string_multi_languages_skips_a_language_the_template_is_not_translated_into(monkeypatch):
    """A placeholder translated per pass must not repeat an untranslated template once per language (#947)."""
    monkeypatch.setattr(helpers, "render_to_string", lambda template, context: context["content"])
    content = SimpleNamespace(
        safe_translation_getter=lambda field, language_code: {"en": "Status: #S#", "fr": "Statut : #S#"}[language_code],
        has_translation=lambda language_code: language_code in ("en", "fr"),
    )

    result = helpers.render_to_string_multi_languages(
        "email.html", {}, lambda text, obj: text.replace("#S#", helpers.translation.get_language()), content=content, object=object()
    )

    assert "Status: en" in result
    assert "Statut : fr" in result
    assert "(de)" not in result


@pytest.fixture
def referer_request():
    """Build a request carrying the given Referer header, as a browser would send it."""
    factory = RequestFactory()

    def _build(referer=None):
        headers = {"HTTP_REFERER": referer} if referer is not None else {}
        return factory.get("/", **headers)

    return _build


def test_safe_redirect_to_referer_follows_relative_referer(referer_request):
    """A same-site Referer sends the user back to the page they came from."""
    response = helpers.safe_redirect_to_referer(referer_request("/securityobjectives/"), "reporting")

    assert response.url == "/securityobjectives/"


def test_safe_redirect_to_referer_follows_referer_on_the_request_host(referer_request):
    """An absolute Referer on our own host is still our own page."""
    response = helpers.safe_redirect_to_referer(referer_request("http://testserver/reporting/"), "reporting")

    assert response.url == "http://testserver/reporting/"


def test_safe_redirect_to_referer_rejects_external_host(referer_request):
    """A Referer pointing off-site must not be turned into a redirect."""
    response = helpers.safe_redirect_to_referer(referer_request("https://evil.example/phish"), "reporting")

    assert response.url == reverse("reporting")


def test_safe_redirect_to_referer_rejects_protocol_relative_url(referer_request):
    """`//host` is an absolute URL to another host, not a path on ours."""
    response = helpers.safe_redirect_to_referer(referer_request("//evil.example/phish"), "reporting")

    assert response.url == reverse("reporting")


def test_safe_redirect_to_referer_rejects_non_http_scheme(referer_request):
    """A `javascript:` Referer would execute in the user's session if followed."""
    response = helpers.safe_redirect_to_referer(referer_request("javascript:alert(1)"), "reporting")

    assert response.url == reverse("reporting")


def test_safe_redirect_to_referer_falls_back_without_referer(referer_request):
    """Browsers may strip the Referer entirely; the view must still land somewhere."""
    response = helpers.safe_redirect_to_referer(referer_request(), "securityobjectives")

    assert response.url == reverse("securityobjectives")


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", "\t", "\r", "\n"])
def test_sanitize_spreadsheet_cell_neutralizes_formula_prefixes(prefix):
    value = f"{prefix}dangerous"

    assert helpers.sanitize_spreadsheet_cell(value) == f"'{value}"


@pytest.mark.parametrize("value", ["ordinary text", "", None, 42])
def test_sanitize_spreadsheet_cell_preserves_safe_values(value):
    assert helpers.sanitize_spreadsheet_cell(value) == value


@pytest.mark.parametrize("control_char", ["\x00", "\x01", "\x08", "\x0b", "\x0c", "\x1f"])
def test_sanitize_spreadsheet_cell_strips_characters_openpyxl_rejects(control_char):
    assert helpers.sanitize_spreadsheet_cell(f"line one{control_char}line two") == "line oneline two"


def test_sanitize_spreadsheet_cell_neutralizes_formula_hidden_behind_control_character():
    assert helpers.sanitize_spreadsheet_cell("\x0b=HYPERLINK()") == "'=HYPERLINK()"


SORT_FIELDS = {
    "joined": {"field": "date_joined", "type": "datetime"},
    "email": {"field": "email", "type": "string"},
}


@pytest.mark.django_db
def test_an_unknown_sort_field_falls_back_to_the_default_key_field():
    qs = helpers.sort_queryset_by_field(User.objects.all(), "password", "asc", "joined", SORT_FIELDS)

    assert qs.query.order_by == ("-date_joined",)


@pytest.mark.django_db
def test_the_default_key_field_breaks_ties_on_another_sort():
    qs = helpers.sort_queryset_by_field(User.objects.all(), "email", "asc", "joined", SORT_FIELDS)

    assert qs.query.order_by[-1] == "-date_joined"


def test_redirect_to_current_page_stays_on_the_page():
    request = RequestFactory().get("/incidents/", {"reset": ""})

    assert helpers.redirect_to_current_page(request).url == "/incidents/"


def test_redirect_to_current_page_refuses_a_path_read_as_another_host():
    request = RequestFactory().get("/incidents/")
    request.path = "//evil.example/incidents/"

    with pytest.raises(DisallowedRedirect):
        helpers.redirect_to_current_page(request)


@pytest.mark.parametrize(
    ("email", "masked"),
    [
        ("john.doe@company.lu", "j***@company.lu"),
        ("j@company.lu", "j***@company.lu"),
    ],
)
def test_mask_email_keeps_the_first_character_and_the_domain(email, masked):
    assert helpers.mask_email(email) == masked
