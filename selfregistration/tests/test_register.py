import datetime as dt
import re
from io import BytesIO

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from governanceplatform.models import Functionality, Regulation, Regulator, RegulatorUser, User, UserPreference
from selfregistration.models import (
    PageInTemplate,
    ProcedureTemplate,
    ProcedureTemplateAnswer,
    ProcedureTemplatePage,
    ProcedureTemplateQuestion,
    ProcedureTemplateQuestionGroup,
    RegisterColumn,
    RegisterEntry,
    RegisterValue,
)
from selfregistration.register import format_payload

Kind = ProcedureTemplateQuestion.Kind
Status = ProcedureTemplateAnswer.Status


def regulator_user(regulator: Regulator, email: str, *, administrator: bool) -> User:
    user = User.objects.create(email=email, is_staff=True, email_verified=True, accepted_terms=True, accepted_terms_date=timezone.now())
    RegulatorUser.objects.create(user=user, regulator=regulator, is_regulator_administrator=administrator)
    return user


@pytest.fixture
def register(db):
    """A published template with a register of three columns, and a regulator administrator and user who may read it."""
    regulator = Regulator.objects.create(name="ILR")
    admin = regulator_user(regulator, "sr-admin@example.test", administrator=True)
    reader = regulator_user(regulator, "sr-reader@example.test", administrator=False)
    functionality = Functionality.objects.create(type="selfregistration", name="Self-registration")
    functionality.roles.set([*admin.groups.all(), *reader.groups.all()])
    regulator.functionalities.add(functionality)

    template = ProcedureTemplate.objects.create(
        name="NIS2 registration",
        regulator=regulator,
        regulation=Regulation.objects.create(label="NIS2"),
        state=ProcedureTemplate.State.PUBLISHED,
        published_at=timezone.now(),
    )
    page = PageInTemplate.objects.create(
        template_version=template, category=ProcedureTemplatePage.objects.create(owner=regulator, title="Entity"), position=1
    )
    legal_form = ProcedureTemplateQuestion.objects.create(owner=regulator, label="Legal form", question_type=Kind.SINGLE_CHOICE)
    sa = legal_form.choices.create(position=1, label="Société anonyme")
    placements = {
        "name": page.placements.create(question=ProcedureTemplateQuestion.objects.create(owner=regulator, label="Name"), position=1),
        "legal_form": page.placements.create(question=legal_form, position=2),
        "address": page.placements.create(question=ProcedureTemplateQuestion.objects.create(owner=regulator, label="Address"), position=3),
    }
    columns = {
        "name": RegisterColumn.objects.create(procedure_template=template, placement=placements["name"], position=1),
        "legal_form": RegisterColumn.objects.create(procedure_template=template, placement=placements["legal_form"], position=2),
        "address": RegisterColumn.objects.create(procedure_template=template, placement=placements["address"], position=3),
    }

    def submit(name: str, address: str, *, status: str = Status.PASSED, after: ProcedureTemplateAnswer | None = None):
        answer = ProcedureTemplateAnswer(procedure_template=template, company_name=name, status=status, submission_date=timezone.now())
        if after:
            answer.reference_group = after.reference_group
        answer.save()
        for key, payload in (
            ("name", {"value": name}),
            ("legal_form", {"value": {"choice_reference": str(sa.reference)}}),
            ("address", {"value": address}),
        ):
            answer.question_responses.create(placement=placements[key], payload=payload, creator_name="Operator", company_name=name)
        return answer

    return {"admin": admin, "reader": reader, "regulator": regulator, "template": template, "columns": columns, "submit": submit}


def population(client, answer):
    return client.get(reverse("selfregistration_snapshot", args=[answer.public_id]), {"step": "confirmation"})


def save(client, answer, register, **values):
    columns = register["columns"]
    rows = {"name": "Post Telecom S.A.", "legal_form": "Société anonyme", "address": "1 rue Emile Bian"} | values
    data = {f"column-{columns[key].pk}": value for key, value in rows.items()}
    return client.post(reverse("selfregistration_save_register", args=[answer.public_id]), data)


@pytest.mark.parametrize(
    ("question_type", "value", "expected"),
    [
        (Kind.TEXT, "1 rue Emile Bian", "1 rue Emile Bian"),
        (Kind.INTEGER, 42, "42"),
        (Kind.COUNTRY, "LU", "Luxembourg"),
        (Kind.TEXT, None, ""),
    ],
)
def test_format_payload_renders_each_answer_type(db, question_type, value, expected):
    question = ProcedureTemplateQuestion.objects.create(owner=Regulator.objects.create(), label="Q", question_type=question_type)
    assert format_payload(question, {"value": value} if value is not None else {}) == expected


def test_format_payload_localises_dates(db):
    question = ProcedureTemplateQuestion.objects.create(owner=Regulator.objects.create(), label="Q", question_type=Kind.DATE)
    assert format_payload(question, {"value": "2025-03-05"}) == "05/03/25"


def test_format_payload_uses_choice_labels_and_keeps_the_comment(db):
    regulator = Regulator.objects.create()
    question = ProcedureTemplateQuestion.objects.create(owner=regulator, label="Q", question_type=Kind.MULTIPLE_WITH_COMMENT)
    first = question.choices.create(position=1, label="Energy")
    second = question.choices.create(position=2, label="Transport")
    payload = {"value": {"choice_references": [str(first.reference), str(second.reference)], "comment": "Rail only"}}
    assert format_payload(question, payload) == "Energy, Transport — Rail only"


def test_register_column_must_be_a_question_placed_on_the_template_itself(register):
    template, column = register["template"], register["columns"]["name"]
    other = ProcedureTemplate.objects.create(regulator=register["regulator"], regulation=template.regulation)
    with pytest.raises(ValidationError):
        RegisterColumn(procedure_template=other, placement=column.placement, position=1).full_clean()

    group = ProcedureTemplateQuestionGroup.objects.create(owner=register["regulator"], title="Contacts")
    column.placement.page.placements.create(question_group=group, position=9)
    in_group = group.questions.create(question=column.placement.question, position=1)
    with pytest.raises(ValidationError):
        RegisterColumn(procedure_template=template, placement=in_group, position=9).full_clean()


def test_passed_version_offers_its_answers_and_saves_corrections_to_the_register(register, otp_client):
    answer = register["submit"]("Post Telecom S.A.", "1 rue Emile Bian")
    client = otp_client(register["admin"])

    response = population(client, answer)
    assert response.status_code == 200
    rows = response.context["register"]["rows"]
    assert [(row.submitted, field.value()) for row, field in rows] == [
        ("Post Telecom S.A.", "Post Telecom S.A."),
        ("Société anonyme", "Société anonyme"),
        ("1 rue Emile Bian", "1 rue Emile Bian"),
    ]
    assert b"Save to register" in response.content

    assert save(client, answer, register, address="1, rue Émile Bian, L-1235 Luxembourg").status_code == 302
    entry = RegisterEntry.objects.get()
    assert entry.answer == answer
    assert entry.registered_by == register["admin"]
    address = RegisterValue.objects.get(column=register["columns"]["address"])
    assert (address.submitted_value, address.value) == ("1 rue Emile Bian", "1, rue Émile Bian, L-1235 Luxembourg")
    assert address.edited_by == register["admin"]
    assert address.edited_at is not None
    assert RegisterValue.objects.get(column=register["columns"]["name"]).edited_at is None

    saved = population(client, answer)
    assert saved.context["register"]["saved"]
    assert b"Edited by" in saved.content


def test_the_same_version_cannot_be_saved_twice(register, otp_client):
    answer = register["submit"]("Post Telecom S.A.", "1 rue Emile Bian")
    client = otp_client(register["admin"])
    save(client, answer, register)
    assert save(client, answer, register, address="Changed").status_code == 404
    assert RegisterValue.objects.get(column=register["columns"]["address"]).value == "1 rue Emile Bian"


def test_register_lists_saved_values_in_the_configured_columns(register, otp_client):
    answer = register["submit"]("Post Telecom S.A.", "1 rue Emile Bian")
    client = otp_client(register["admin"])
    save(client, answer, register, name="POST Luxembourg", address="1, rue Émile Bian")

    response = client.get(reverse("selfregistration_register_data"))
    assert response.status_code == 200
    assert [str(column) for column in response.context["columns"]] == ["Name", "Legal form", "Address"]
    ((_entry, cells),) = response.context["rows"]
    assert [value for _key, _shown, value in cells] == ["POST Luxembourg", "Société anonyme", "1, rue Émile Bian"]
    table = response.content.decode().split("sr-register-table", 1)[1]
    columns = register["columns"]
    keys = [str(columns[key].reference) for key in ("name", "legal_form", "address")]
    assert re.findall(r'data-sort-field="([^"]+)"', table) == ["registered_at", "first_registered_at", *keys]
    assert reverse("selfregistration_snapshot", args=[answer.public_id]).encode() in response.content
    assert b"registered entit" not in response.content


def test_a_new_passed_version_keeps_corrections_only_for_unchanged_answers(register, otp_client):
    submit, client = register["submit"], otp_client(register["admin"])
    first = submit("Post Telecom S.A.", "1 rue Emile Bian")
    save(client, first, register, name="POST Luxembourg", address="1, rue Émile Bian")
    first_registered_at = RegisterEntry.objects.get().first_registered_at

    second = submit("Post Telecom S.A.", "2 rue Neuve", after=first)
    rows = population(client, second).context["register"]["rows"]
    values = {str(row.column): (field.value(), row.edit is not None) for row, field in rows}
    assert values["Name"] == ("POST Luxembourg", True)
    assert values["Address"] == ("2 rue Neuve", False)

    assert save(client, second, register, name="POST Luxembourg", address="2 rue Neuve").status_code == 302
    entry = RegisterEntry.objects.get()
    assert entry.answer == second
    assert entry.first_registered_at == first_registered_at
    assert RegisterValue.objects.get(column=register["columns"]["address"]).edited_at is None


@pytest.mark.parametrize("status", [Status.UNDER_REVIEW, Status.REVISION_REQUIRED])
def test_only_a_passed_version_can_be_saved(register, otp_client, status):
    answer = register["submit"]("Post Telecom S.A.", "1 rue Emile Bian", status=status)
    client = otp_client(register["admin"])
    assert save(client, answer, register).status_code == 404
    assert not RegisterEntry.objects.exists()


def test_an_earlier_version_cannot_be_saved_once_a_newer_one_is_submitted(register, otp_client):
    first = register["submit"]("Post Telecom S.A.", "1 rue Emile Bian")
    register["submit"]("Post Telecom S.A.", "2 rue Neuve", status=Status.UNDER_REVIEW, after=first)
    client = otp_client(register["admin"])
    assert population(client, first).context["register"] is None
    assert save(client, first, register).status_code == 404


def test_regulator_user_reads_the_register_but_cannot_review_or_save(register, otp_client):
    answer = register["submit"]("Post Telecom S.A.", "1 rue Emile Bian")
    save(otp_client(register["admin"]), answer, register)
    client = otp_client(register["reader"])

    response = client.get(reverse("selfregistration_register_data"))
    assert response.status_code == 200
    assert len(response.context["rows"]) == 1
    assert reverse("selfregistration_snapshot", args=[answer.public_id]).encode() not in response.content
    assert client.get(reverse("selfregistration")).url == reverse("selfregistration_register_data")
    assert population(client, answer).status_code == 404
    assert save(client, answer, register).status_code == 404


@pytest.mark.parametrize(("administrator", "links"), [(True, 3), (False, 1)])
def test_sitemap_lists_only_the_self_registration_pages_the_regulator_can_open(register, otp_client, administrator, links):
    client = otp_client(register["admin"] if administrator else register["reader"])
    pages = dict(client.get(reverse("sitemap")).context["modules"])["Self-registration"]
    assert len(pages) == links
    for page in pages:
        assert client.get(page["url"]).status_code == 200


def test_register_of_another_regulator_is_not_found(register, otp_client):
    other = ProcedureTemplate.objects.create(
        regulator=Regulator.objects.create(), regulation=register["template"].regulation, state=ProcedureTemplate.State.PUBLISHED
    )
    client = otp_client(register["admin"])
    assert client.get(reverse("selfregistration_register_data"), {"template": str(other.reference)}).status_code == 404


def test_register_keeps_the_selected_form_version_across_pages(register, otp_client):
    archived = ProcedureTemplate.objects.create(
        name="Old form",
        regulator=register["regulator"],
        regulation=register["template"].regulation,
        state=ProcedureTemplate.State.ARCHIVED,
        published_at=timezone.now() - dt.timedelta(days=365),
    )
    client = otp_client(register["admin"])
    url = reverse("selfregistration_register_data")
    assert client.get(url).context["template"] == register["template"]
    assert client.get(url, {"template": str(archived.reference)}).context["template"] == archived
    assert client.get(url, {"page": "1"}).context["template"] == archived


def test_register_selector_groups_the_editions_of_each_regulation(register, otp_client):
    archived = ProcedureTemplate.objects.create(
        regulator=register["regulator"],
        regulation=register["template"].regulation,
        state=ProcedureTemplate.State.ARCHIVED,
        published_at=timezone.now() - dt.timedelta(days=365),
    )
    response = otp_client(register["admin"]).get(reverse("selfregistration_register_data"))
    [(group, editions)] = response.context["register_groups"]
    assert group == "NIS2"
    assert [reference for reference, _label in editions] == [str(register["template"].reference), str(archived.reference)]
    assert response.context["register_label"].startswith("NIS2 — Current version")
    assert '<optgroup label="NIS2">' in response.content.decode()


def test_register_page_queries_do_not_grow_with_entries(register, otp_client):
    client = otp_client(register["admin"])
    url = reverse("selfregistration_register_data")
    save(client, register["submit"]("Entity 1", "Address 1"), register)
    client.get(url)
    with CaptureQueriesContext(connection) as one:
        client.get(url)
    for index in range(2, 5):
        save(client, register["submit"](f"Entity {index}", f"Address {index}"), register)
    with CaptureQueriesContext(connection) as several:
        response = client.get(url)
    assert len(response.context["rows"]) == 4
    assert len(several) == len(one)


def test_an_invalid_register_value_redisplays_the_form_without_saving(register, otp_client):
    answer = register["submit"]("Post Telecom S.A.", "1 rue Emile Bian")
    client = otp_client(register["admin"])
    response = save(client, answer, register, address="x" * 4001)
    assert response.status_code == 400
    assert response.context["review_step"] == "confirmation"
    assert b"at most 4000 characters" in response.content
    assert not RegisterEntry.objects.exists()


def test_register_remembers_the_page_size(register, otp_client):
    client = otp_client(register["admin"])
    url = reverse("selfregistration_register_data")
    client.get(url, {"per_page": "25"})
    assert client.get(url).context["entries"].paginator.per_page == 25


def test_admin_configures_columns_of_a_published_template_without_changing_its_edition(register, otp_client):
    template = register["template"]
    last_update = ProcedureTemplate.objects.get(pk=template.pk).last_update
    other_page = PageInTemplate.objects.create(
        template_version=ProcedureTemplate.objects.create(regulator=register["regulator"], regulation=template.regulation),
        category=ProcedureTemplatePage.objects.create(owner=register["regulator"], title="Other"),
        position=1,
    )
    foreign = other_page.placements.create(question=ProcedureTemplateQuestion.objects.create(owner=register["regulator"]), position=1)
    client = otp_client(register["admin"])
    url = reverse("admin:selfregistration_registerconfiguration_change", args=[template.pk]) + "?language=en"

    response = client.get(url)
    assert response.status_code == 200
    choices = response.context["inline_admin_formsets"][0].formset.forms[0].fields["placement"].queryset
    assert set(choices) == {column.placement for column in register["columns"].values()}
    assert foreign not in choices

    columns = list(template.register_columns.order_by("position"))
    data = {
        "en": "",
        "register_columns-TOTAL_FORMS": "3",
        "register_columns-INITIAL_FORMS": "3",
        "register_columns-MIN_NUM_FORMS": "0",
        "register_columns-MAX_NUM_FORMS": "1000",
    }
    for index, column in enumerate(columns):
        data |= {
            f"register_columns-{index}-id": str(column.pk),
            f"register_columns-{index}-procedure_template": str(template.pk),
            f"register_columns-{index}-position": str(column.position),
            f"register_columns-{index}-placement": str(column.placement_id),
            f"register_columns-{index}-label": "Registered address" if index == 2 else "",
        }
    assert client.post(url, data).status_code == 302
    assert str(RegisterColumn.objects.get(pk=columns[2].pk)) == "Registered address"
    assert ProcedureTemplate.objects.get(pk=template.pk).last_update == last_update


def test_register_columns_follow_their_position(register, otp_client):
    answer = register["submit"]("Post Telecom S.A.", "1 rue Emile Bian")
    client = otp_client(register["admin"])
    save(client, answer, register)
    columns = register["columns"]
    RegisterColumn.objects.filter(pk=columns["address"].pk).update(position=0)

    response = client.get(reverse("selfregistration_register_data"))
    assert [str(column) for column in response.context["columns"]] == ["Address", "Name", "Legal form"]
    _entry, cells = response.context["rows"][0]
    assert [value for _key, _shown, value in cells] == ["1 rue Emile Bian", "Post Telecom S.A.", "Société anonyme"]


def register_names(response) -> list[str]:
    return [cells[0][2] for _entry, cells in response.context["rows"]]


@pytest.fixture
def three_entities(register, otp_client):
    client = otp_client(register["admin"])
    for name, address in (("Beta Telecom", "2 rue B"), ("Alpha Fibre", "3 rue C"), ("Gamma Data", "1 rue A")):
        save(client, register["submit"](name, address), register, name=name, address=address)
    return client


def test_register_search_matches_any_register_value(register, three_entities):
    url = reverse("selfregistration_register_data")
    assert register_names(three_entities.get(url, {"search": "rue c"})) == ["Alpha Fibre"]
    assert register_names(three_entities.get(url)) == ["Alpha Fibre"]
    empty = three_entities.get(url, {"search": "nowhere"})
    assert register_names(empty) == []
    assert b"No entity matches your search or filters." in empty.content
    assert len(register_names(three_entities.get(url, {"search": ""}, follow=True))) == 3


def test_register_filters_by_last_update_and_creation_date(register, three_entities):
    url = reverse("selfregistration_register_data")
    RegisterEntry.objects.filter(answer__company_name="Gamma Data").update(
        registered_at=timezone.now() - dt.timedelta(days=30), first_registered_at=timezone.now() - dt.timedelta(days=60)
    )
    week_ago = (timezone.localdate() - dt.timedelta(days=7)).isoformat()
    before = three_entities.get(url, {"last_update_comparison": "before", "last_update": week_ago})
    assert register_names(before) == ["Gamma Data"]
    assert response_is_filtered(before)
    after = three_entities.get(url, {"creation_comparison": "after", "creation_date": week_ago})
    assert sorted(register_names(after)) == ["Alpha Fibre", "Beta Telecom"]
    # A filter form carries the whole filter set: the last update filter no longer applies.
    assert three_entities.get(url, {"reset": "true"}, follow=True).context["is_filtered"] is False


def response_is_filtered(response) -> bool:
    return response.context["is_filtered"] and b"(Active)" in response.content


@pytest.mark.parametrize(
    ("direction", "expected"),
    [("asc", ["Alpha Fibre", "Beta Telecom", "Gamma Data"]), ("desc", ["Gamma Data", "Beta Telecom", "Alpha Fibre"])],
)
def test_register_sorts_by_a_configured_column_and_remembers_it(register, three_entities, direction, expected):
    url = reverse("selfregistration_register_data")
    name = str(register["columns"]["name"].reference)
    assert register_names(three_entities.get(url, {"sort_field": name, "sort_direction": direction})) == expected
    assert register_names(three_entities.get(url)) == expected
    address = str(register["columns"]["address"].reference)
    assert register_names(three_entities.get(url, {"sort_field": address, "sort_direction": "asc"})) == [
        "Gamma Data",
        "Beta Telecom",
        "Alpha Fibre",
    ]


def test_register_sort_on_an_unknown_column_falls_back_to_the_last_update(register, three_entities):
    response = three_entities.get(reverse("selfregistration_register_data"), {"sort_field": "unknown"})
    assert register_names(response) == ["Gamma Data", "Alpha Fibre", "Beta Telecom"]


def save_columns(client, value):
    return client.post(
        reverse("save_list_preference", args=["selfregistration_register", "columns"]), {"value": value}, content_type="application/json"
    )


@pytest.mark.parametrize("administrator", [True, False])
def test_regulator_hides_a_register_column_and_keeps_other_choices(register, otp_client, administrator):
    user = register["admin"] if administrator else register["reader"]
    save(otp_client(register["admin"]), register["submit"]("Post Telecom S.A.", "1 rue Emile Bian"), register)
    client = otp_client(user)
    address = str(register["columns"]["address"].reference)

    assert save_columns(client, {"registered_at": False}).status_code == 200
    assert save_columns(client, {address: False}).status_code == 200
    stored = UserPreference.objects.get(user=user, key="selfregistration_register.columns").value
    assert stored == {"registered_at": False, address: False}

    response = client.get(reverse("selfregistration_register_data"))
    assert response.context["visible_columns"][address] is False
    assert re.search(rf'class="[^"]*d-none[^"]*"\s+data-column="{address}"', response.content.decode())
    (toggle,) = re.findall(rf'<input class="form-check-input column-toggle"[^>]*data-column="{address}"[^>]*>', response.content.decode())
    assert "checked" not in toggle


def test_register_column_choice_refuses_columns_of_another_regulator(register, otp_client):
    other_template = ProcedureTemplate.objects.create(regulator=Regulator.objects.create(), regulation=register["template"].regulation)
    page = PageInTemplate.objects.create(
        template_version=other_template, category=ProcedureTemplatePage.objects.create(owner=other_template.regulator), position=1
    )
    placement = page.placements.create(question=ProcedureTemplateQuestion.objects.create(owner=other_template.regulator), position=1)
    foreign = RegisterColumn.objects.create(procedure_template=other_template, placement=placement, position=1)
    client = otp_client(register["admin"])
    assert save_columns(client, {str(foreign.reference): False}).status_code == 400
    assert save_columns(client, {"unknown": False}).status_code == 400
    assert not UserPreference.objects.filter(key="selfregistration_register.columns").exists()


def test_changing_form_version_returns_to_the_first_page(register, three_entities):
    url = reverse("selfregistration_register_data")
    three_entities.get(url, {"per_page": "10", "page": "1"})
    session = three_entities.session
    session["selfregistration_register_list_params"] = {"page": "2"}
    session.save()
    archived = ProcedureTemplate.objects.create(
        regulator=register["regulator"], regulation=register["template"].regulation, state=ProcedureTemplate.State.ARCHIVED
    )
    three_entities.get(url, {"template": str(archived.reference)})
    assert "page" not in three_entities.session["selfregistration_register_list_params"]


def export(client, template, file_format="csv", register="0"):
    return client.post(
        reverse("selfregistration_register_export"), {"register": register, "version": str(template.reference), "file_format": file_format}
    )


def exported_names(response) -> list[str]:
    return [line.split(",")[2] for line in response.content.decode("utf-8-sig").splitlines()[1:]]


def test_csv_export_lists_the_whole_register_with_its_column_headers(register, three_entities):
    three_entities.get(reverse("selfregistration_register_data"), {"search": "telecom"})
    response = export(three_entities, register["template"])
    assert response.status_code == 200
    assert response["Content-Type"] == "text/csv; charset=utf-8"
    assert re.fullmatch(r'attachment; filename="SR_register_nis2_\d{8}-\d{4}\.csv"', response["Content-Disposition"])
    assert response.content.decode("utf-8-sig").splitlines()[0] == '"Last update","Creation date","Name","Legal form","Address"'
    # The export is the register itself, not the page's search.
    assert exported_names(response) == ['"Gamma Data"', '"Alpha Fibre"', '"Beta Telecom"']


def test_xlsx_export_writes_the_register_on_one_sheet(register, three_entities):
    response = export(three_entities, register["template"], "xlsx")
    assert response["Content-Type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    sheet = load_workbook(BytesIO(response.content)).active
    rows = list(sheet.iter_rows(values_only=True))
    assert sheet.title == "NIS2"
    assert rows[0] == ("Last update", "Creation date", "Name", "Legal form", "Address")
    assert rows[1][2:] == ("Gamma Data", "Société anonyme", "1 rue A")


def test_export_of_an_archived_version_holds_only_that_versions_register(register, three_entities):
    archived = ProcedureTemplate.objects.create(
        regulator=register["regulator"],
        regulation=register["template"].regulation,
        state=ProcedureTemplate.State.ARCHIVED,
        published_at=timezone.now() - dt.timedelta(days=365),
    )
    response = export(three_entities, archived)
    assert response.status_code == 200
    assert exported_names(response) == []


def test_export_neutralises_spreadsheet_formulas(register, otp_client):
    client = otp_client(register["admin"])
    save(client, register["submit"]('=HYPERLINK("http://x")', "1 rue A"), register, name='=HYPERLINK("http://x")')
    assert "'=HYPERLINK" in export(client, register["template"]).content.decode("utf-8-sig")


def test_regulator_user_can_export_the_register(register, otp_client):
    assert export(otp_client(register["reader"]), register["template"]).status_code == 200


def test_export_modal_offers_each_register_with_its_versions_and_opens_on_the_one_shown(register, otp_client):
    other_regulation = ProcedureTemplate.objects.create(
        regulator=register["regulator"],
        regulation=Regulation.objects.create(label="EECC"),
        state=ProcedureTemplate.State.PUBLISHED,
        published_at=timezone.now() - dt.timedelta(days=1),
    )
    client = otp_client(register["admin"])
    client.get(reverse("selfregistration_register_data"), {"template": str(register["template"].reference)})
    response = client.get(reverse("selfregistration_register_export"))
    assert response.status_code == 200
    assert [(key, label, [reference for reference, _label in versions]) for key, label, versions in response.context["registers"]] == [
        ("0", "EECC", [str(other_regulation.reference)]),
        ("1", "NIS2", [str(register["template"].reference)]),
    ]
    form = response.context["form"]
    assert (form["register"].value(), form["version"].value()) == ("1", str(register["template"].reference))
    assert [reference for reference, _label in form.fields["version"].choices] == [str(register["template"].reference)]


@pytest.mark.parametrize("version", ["not-a-version", "00000000-0000-0000-0000-000000000000"])
def test_export_of_an_unknown_version_is_refused(register, otp_client, version):
    client = otp_client(register["admin"])
    response = client.post(reverse("selfregistration_register_export"), {"register": "0", "version": version, "file_format": "csv"})
    assert response.status_code == 400


def test_export_refuses_a_version_of_another_register(register, otp_client):
    other_regulation = ProcedureTemplate.objects.create(
        regulator=register["regulator"], regulation=Regulation.objects.create(label="EECC"), state=ProcedureTemplate.State.PUBLISHED
    )
    # "0" is EECC: the NIS2 version does not belong to it.
    assert export(otp_client(register["admin"]), register["template"], register="0").status_code == 400
    assert export(otp_client(register["admin"]), other_regulation, register="0").status_code == 200


def test_export_of_another_regulators_register_is_refused(register, otp_client):
    other = ProcedureTemplate.objects.create(
        regulator=Regulator.objects.create(), regulation=register["template"].regulation, state=ProcedureTemplate.State.PUBLISHED
    )
    assert export(otp_client(register["admin"]), other).status_code == 400


def test_export_in_an_unknown_format_is_refused(register, otp_client):
    assert export(otp_client(register["admin"]), register["template"], "pdf").status_code == 400


def test_subheader_export_opens_the_export_of_the_page_shown(register, otp_client):
    client = otp_client(register["admin"])
    register_page = client.get(reverse("selfregistration_register_data")).content.decode()
    dashboard = client.get(reverse("selfregistration")).content.decode()
    assert f'href="{reverse("selfregistration_register_export")}"' in register_page
    assert f'href="{reverse("selfregistration_export")}"' not in register_page
    assert f'href="{reverse("selfregistration_export")}"' in dashboard
    assert f'href="{reverse("selfregistration_register_export")}"' not in dashboard


def test_regulator_user_sees_the_register_export(register, otp_client):
    content = otp_client(register["reader"]).get(reverse("selfregistration_register_data")).content.decode()
    assert f'href="{reverse("selfregistration_register_export")}"' in content


def dashboard_export(client, regulation="0", file_format="csv", statuses=(Status.UNDER_REVIEW, Status.PASSED)):
    return client.post(
        reverse("selfregistration_export"), {"regulation": regulation, "file_format": file_format, "statuses": list(statuses)}
    )


def test_dashboard_export_lists_the_latest_version_of_each_procedure_of_the_regulation(register, otp_client):
    first = register["submit"]("Alpha Fibre", "1 rue A")
    first.status = Status.REVISION_REQUIRED
    first.save()
    latest = register["submit"]("Alpha Fibre", "1 rue A", status=Status.UNDER_REVIEW, after=first)
    register["submit"]("Beta Telecom", "2 rue B", status=Status.UNSUBMITTED)
    other_regulation = ProcedureTemplate.objects.create(
        regulator=register["regulator"], regulation=Regulation.objects.create(label="EECC"), state=ProcedureTemplate.State.PUBLISHED
    )
    ProcedureTemplateAnswer.objects.create(procedure_template=other_regulation, company_name="Gamma Data", status=Status.PASSED)
    client = otp_client(register["admin"])

    modal = client.get(reverse("selfregistration_export"))
    assert modal.status_code == 200
    assert list(modal.context["form"].fields["regulation"].choices) == [("0", "EECC"), ("1", "NIS2")]

    response = dashboard_export(client, regulation="1")
    assert response.status_code == 200
    assert re.fullmatch(r'attachment; filename="SR_procedures_nis2_\d{8}-\d{4}\.csv"', response["Content-Disposition"])
    lines = response.content.decode("utf-8-sig").splitlines()
    assert lines[0] == '"Status","Creation date","Operator","Regulation","Reference"'
    assert len(lines) == 2
    assert lines[1].startswith('"Under review",')
    assert f'"Alpha Fibre","NIS2","{latest.reference}"' in lines[1]


def test_dashboard_export_writes_an_excel_sheet(register, otp_client):
    register["submit"]("Alpha Fibre", "1 rue A")
    response = dashboard_export(otp_client(register["admin"]), file_format="xlsx")
    rows = list(load_workbook(BytesIO(response.content)).active.iter_rows(values_only=True))
    assert rows[0] == ("Status", "Creation date", "Operator", "Regulation", "Reference")
    assert rows[1][0] == "Passed"


def test_dashboard_export_is_for_regulator_administrators(register, otp_client):
    client = otp_client(register["reader"])
    assert client.get(reverse("selfregistration_export")).status_code == 404
    assert dashboard_export(client).status_code == 404


def test_dashboard_export_refuses_an_unknown_regulation(register, otp_client):
    register["submit"]("Alpha Fibre", "1 rue A")
    assert dashboard_export(otp_client(register["admin"]), regulation="5").status_code == 400


def test_dashboard_export_keeps_only_the_chosen_statuses(register, otp_client):
    register["submit"]("Alpha Fibre", "1 rue A")
    register["submit"]("Beta Telecom", "2 rue B", status=Status.UNDER_REVIEW)
    client = otp_client(register["admin"])
    lines = dashboard_export(client, statuses=[Status.UNDER_REVIEW]).content.decode("utf-8-sig").splitlines()
    assert [line.split(",")[0] for line in lines[1:]] == ['"Under review"']


def test_dashboard_export_offers_every_submitted_status_selected(register, otp_client):
    register["submit"]("Alpha Fibre", "1 rue A")
    field = otp_client(register["admin"]).get(reverse("selfregistration_export")).context["form"]["statuses"]
    assert Status.UNSUBMITTED not in dict(field.field.choices)
    assert field.value() == [status for status, _label in Status.choices if status != Status.UNSUBMITTED]


def test_dashboard_export_requires_a_status(register, otp_client):
    register["submit"]("Alpha Fibre", "1 rue A")
    assert dashboard_export(otp_client(register["admin"]), statuses=[]).status_code == 400


def test_regulator_dashboard_has_no_regulator_column(register, otp_client):
    register["submit"]("Alpha Fibre", "1 rue A")
    content = otp_client(register["admin"]).get(reverse("selfregistration")).content.decode()
    assert 'data-sort-field="regulator"' not in content
    assert 'data-sort-field="regulation"' in content


def test_regulator_hides_a_dashboard_column(register, otp_client):
    register["submit"]("Alpha Fibre", "1 rue A")
    client = otp_client(register["admin"])
    url = reverse("save_list_preference", args=["selfregistration", "columns"])
    assert client.post(url, {"value": {"reference": False}}, content_type="application/json").status_code < 300
    response = client.get(reverse("selfregistration"))
    assert response.context["visible_columns"]["reference"] is False
    assert re.search(r'class="[^"]*d-none[^"]*"\s+data-column="reference"', response.content.decode())
    (toggle,) = re.findall(r'<input class="form-check-input column-toggle"[^>]*data-column="reference"[^>]*>', response.content.decode())
    assert "checked" not in toggle


def test_dashboard_more_options_is_a_dropdown_with_version_control(register, otp_client):
    answer = register["submit"]("Alpha Fibre", "1 rue A")
    content = otp_client(register["admin"]).get(reverse("selfregistration")).content.decode()
    menu = content.split('class="dropdown-menu more-actions-dropdown"', 1)[1].split("</ul>", 1)[0]
    assert f"{reverse('selfregistration_versions', args=[answer.public_id])}?dialog=1" in menu
    assert "Version control" in menu
    assert "Request deregistration" not in menu
    assert f'id="sr-actions-{answer.public_id}"' not in content
