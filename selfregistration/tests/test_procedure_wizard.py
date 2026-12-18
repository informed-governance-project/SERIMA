import re
from datetime import timedelta
from uuid import uuid4

import pytest
from django.contrib.auth.models import Group
from django.http import QueryDict
from django.urls import reverse
from django.utils import timezone

from governanceplatform.models import Company, CompanyUser, Functionality, Regulation, Regulator, Sector, User
from selfregistration.dashboard import ALLOWED_SORT_FIELDS
from selfregistration.forms import ProcedurePageForm
from selfregistration.models import (
    PageInTemplate,
    ProcedureTemplate,
    ProcedureTemplateAnswer,
    ProcedureTemplateConditionalQuestion,
    ProcedureTemplatePage,
    ProcedureTemplateQuestion,
    ProcedureTemplateQuestionGroup,
    ProcedureTemplateQuestionPlacement,
)
from selfregistration.register import format_payload


@pytest.fixture
def wizard(db, otp_client):
    user = User.objects.create(
        email="operator-sr@example.test", email_verified=True, accepted_terms=True, accepted_terms_date=timezone.now()
    )
    company = Company.objects.create(identifier="WIZARD", name="Wizard Operator", address="10 Example Street")
    CompanyUser.objects.create(user=user, company=company, approved=True)
    functionality = Functionality.objects.create(type="selfregistration", name="Self-registration")
    functionality.roles.set(user.groups.all())
    regulator = Regulator.objects.create(name="Regulator")
    regulation = Regulation.objects.create(label="NIS2")
    procedure = ProcedureTemplate.objects.create(
        name="NIS2 procedure", regulation=regulation, regulator=regulator, state=ProcedureTemplate.State.PUBLISHED, signature_required=False
    )
    first, second = [
        PageInTemplate.objects.create(
            template_version=procedure, category=ProcedureTemplatePage.objects.create(owner=regulator, title=title), position=position
        )
        for position, title in enumerate(["Entity identification", "Activities and Scope"], start=1)
    ]
    ProcedureTemplateQuestionPlacement.objects.create(
        page=first, question=ProcedureTemplateQuestion.objects.create(owner=regulator, label="Entity number"), position=1
    )
    ProcedureTemplateQuestionPlacement.objects.create(
        page=second,
        question=ProcedureTemplateQuestion.objects.create(
            owner=regulator, label="Contact email", question_type=ProcedureTemplateQuestion.Kind.EMAIL
        ),
        position=1,
    )
    client = otp_client(user)
    client.post(reverse("selfregistration_confirm_company"), {"company_choice": "current"})
    url = reverse("selfregistration_new_procedure")
    return client, url, procedure, first, second


def advance(client, response, action=None, **answers):
    if action is None:
        button = re.search(rb'<button\b(?=[^>]*\bid="sr-wizard-primary")(?=[^>]*\bvalue="([^"]*)")[^>]*>', response.content)
        assert button is not None
        action = button[1].decode()
    return client.post(response.request["PATH_INFO"], {"draft": response.context["draft"], "action": action, **answers})


def choose(client, url, procedure):
    token = client.get(url).context["creation_token"]
    response = client.post(url, {"creation_token": token, "regulation": procedure.reference, "procedure": procedure.reference}, follow=True)
    assert response.status_code == 200
    return advance(client, response)


def test_question_widgets_keep_self_registration_answer_formats(wizard, monkeypatch):
    client, url, procedure, page, _ = wizard
    kind = ProcedureTemplateQuestion.Kind
    regions = [("LU_CA", "Capellen"), ("LU_CL", "Clervaux")]
    monkeypatch.setattr("selfregistration.forms.REGIONAL_AREA", regions)
    monkeypatch.setattr("selfregistration.register.REGIONAL_AREA", regions)
    for position, question_type in enumerate((kind.DATE, kind.COUNTRY, kind.REGION, kind.SINGLE_CHOICE, kind.MULTIPLE_CHOICE), start=2):
        question = ProcedureTemplateQuestion.objects.create(
            owner=procedure.regulator, label=question_type.label, question_type=question_type
        )
        page.placements.create(question=question, position=position)
        if question_type in ProcedureTemplateQuestion.CHOICE_TYPES:
            question.choices.create(label="First", position=1)
            question.choices.create(label="Second", position=2)

    response = choose(client, url, procedure)
    assert b'data-td-target-toggle="nearest"' in response.content
    for name in ("question-3", "question-4"):
        select = re.search(rf'<select\b[^>]*name="{name}"[^>]*>', response.content.decode())
        assert select is not None
        assert "multiselectcheckbox" in select[0]
        assert "multiple" in select[0]
    assert re.search(rb'<input\b(?=[^>]*type="radio")(?=[^>]*name="question-5")', response.content)
    assert re.search(rb'<input\b(?=[^>]*type="checkbox")(?=[^>]*name="question-6")', response.content)

    placements = list(page.placements.select_related("question").prefetch_related("question__choices"))
    radio_ref = str(placements[4].question.choices.all()[1].reference)
    checkbox_refs = [str(choice.reference) for choice in placements[5].question.choices.all()]
    data = QueryDict("question-1=ACME&question-2=2030-07-29", mutable=True)
    data.setlist("question-3", ["LU", "FR"])
    data.setlist("question-4", ["LU_CA", "LU_CL"])
    data["question-5"] = radio_ref
    data.setlist("question-6", checkbox_refs)
    form = ProcedurePageForm(page, data=data)
    assert form.is_valid()
    payloads = form.response_payloads()
    assert [payloads[placement.pk]["value"] for placement in placements[1:]] == [
        "2030-07-29",
        {"choice_references": ["FR", "LU"]},
        {"choice_references": ["LU_CA", "LU_CL"]},
        {"choice_reference": radio_ref},
        {"choice_references": sorted(checkbox_refs)},
    ]
    assert format_payload(placements[2].question, payloads[placements[2].pk]) == "France, Luxembourg"
    assert format_payload(placements[3].question, payloads[placements[3].pk]) == "Capellen, Clervaux"
    assert format_payload(placements[3].question, {"value": "LU_CA"}) == "Capellen"


def test_autofill_uses_only_allowed_submitted_answers_for_the_active_operator(wizard):
    client, url, procedure, first, _ = wizard
    company = Company.objects.get(identifier="WIZARD")
    other_company = Company.objects.create(identifier="FOREIGN", name="Foreign operator")
    destination = first.placements.get()
    source_template = ProcedureTemplate.objects.create(
        name="Other procedure", regulation=Regulation.objects.create(label="Other regulation"), regulator=procedure.regulator
    )
    source_page = source_template.pages.create(category=first.category, position=1)
    allowed = source_page.placements.create(question=destination.question, position=1)
    confidential = source_page.placements.create(question=destination.question, position=2, autofill_allowed=False)
    different_question = source_page.placements.create(
        question=ProcedureTemplateQuestion.objects.create(owner=procedure.regulator, label="Entity number"), position=3
    )
    source = source_template.procedure_answers.create(
        company=company, status=ProcedureTemplateAnswer.Status.UNDER_REVIEW, submission_date=timezone.now()
    )
    older = source_template.procedure_answers.create(
        company=company, status=ProcedureTemplateAnswer.Status.PASSED, submission_date=timezone.now() - timedelta(days=1)
    )
    duplicate = source_template.procedure_answers.create(
        company=company, status=ProcedureTemplateAnswer.Status.PASSED, submission_date=timezone.now() - timedelta(days=2)
    )
    same_regulation = procedure.procedure_answers.create(
        company=company, status=ProcedureTemplateAnswer.Status.PASSED, submission_date=timezone.now() - timedelta(days=3)
    )
    draft = source_template.procedure_answers.create(company=company)
    foreign = source_template.procedure_answers.create(
        company=other_company, status=ProcedureTemplateAnswer.Status.PASSED, submission_date=timezone.now()
    )
    for submission, placement, value in (
        (source, allowed, "123 known"),
        (older, allowed, "456 known"),
        (duplicate, allowed, "123 known"),
        (same_regulation, destination, "789 known"),
        (source, confidential, "Confidential value"),
        (source, different_question, "Unrelated value"),
        (draft, allowed, "Draft value"),
        (foreign, allowed, "Foreign value"),
    ):
        submission.question_responses.create(placement=placement, payload={"value": value})

    response = choose(client, url, procedure)
    assert response.context["form"]["question-1"].value() is None
    item = response.context["form"].sections[0].rows[0][0]
    assert [(suggestion.label, suggestion.reference) for suggestion in item.suggestions] == [
        ("123 known", source.reference),
        ("456 known", older.reference),
        ("789 known", same_regulation.reference),
    ]
    for excluded in (b"Confidential value", b"Unrelated value", b"Draft value", b"Foreign value"):
        assert excluded not in response.content

    second_page = advance(client, response, **{"question-1": "123 known", "question-1-source": source.reference})
    back = advance(client, second_page, action="go:1")
    assert back.context["form"].sections[0].rows[0][0].taken_from.reference == source.reference
    edited = advance(client, back, action="refresh", **{"question-1": "Manual value", "question-1-source": source.reference})
    assert edited.context["form"].sections[0].rows[0][0].taken_from is None

    destination.autofill_allowed = False
    destination.save(update_fields=["autofill_allowed"])
    blocked = advance(client, edited, action="refresh")
    assert b"123 known" not in blocked.content
    assert b"data-sr-open-suggestions" not in blocked.content


def test_required_page_answers_are_retained_and_summarized(wizard):
    client, url, procedure, first, second = wizard
    response = choose(client, url, procedure)
    assert response.context["navigation_steps"] == ["Procedure information", str(first.category), str(second.category), "Confirmation"]

    response = advance(client, response, action="go:3")
    assert response.context["step"] == 1
    response = advance(client, response)
    assert response.context["form"].has_error("question-1", "required")
    response = advance(client, response, **{"question-1": "ABC-12"})
    response = advance(client, response, **{"question-1": "invalid"})
    assert response.context["form"].has_error("question-1", "invalid")
    response = advance(client, response, **{"question-1": "contact@example.test"})
    assert response.context["step"] == response.context["confirmation_step"]
    assert response.context["summary"] == [
        (first.category, [("Entity number", "ABC-12")]),
        (second.category, [("Contact email", "contact@example.test")]),
    ]
    assert b"Submit procedure" in response.content
    assert response.content.count(b"<details ") == 3
    assert b"I confirm that the information provided is accurate and complete" in response.content
    assert "ABC-12" not in repr(dict(client.session))
    assert "no-store" in response.headers["Cache-Control"]
    confirmation = advance(client, response)
    assert confirmation.context["confirmation_error"]
    answer = ProcedureTemplateAnswer.objects.get()
    assert answer.status == ProcedureTemplateAnswer.Status.UNSUBMITTED
    assert not answer.question_responses.exists()

    submitted = advance(client, confirmation, confirm_information="1")
    assert submitted.url == reverse("selfregistration")
    answer.refresh_from_db()
    assert answer.status == ProcedureTemplateAnswer.Status.UNDER_REVIEW
    assert answer.submission_date is not None
    responses = list(answer.question_responses.order_by("placement__page__position"))
    assert [item.payload for item in responses] == [{"value": "ABC-12"}, {"value": "contact@example.test"}]
    assert all(item.created_by == answer.created_by and item.creator_name == answer.creator_name for item in responses)
    assert all(item.company_name == answer.company_name for item in responses)
    assert advance(client, confirmation, confirm_information="1").url == submitted.url
    assert client.get(confirmation.request["PATH_INFO"]).url == submitted.url
    assert answer.question_responses.count() == 2
    assert ProcedureTemplateAnswer.objects.get(pk=answer.pk).submission_date == answer.submission_date
    assert list(answer.logs.values_list("action", "version_submitted_at")) == [
        ("SUBMIT", answer.submission_date),
        ("READ", None),
        ("CREATE", None),
    ]


def test_step_bar_only_lets_the_operator_return_to_reached_steps(wizard):
    client, url, procedure, _, _ = wizard
    response = choose(client, url, procedure)
    assert b'aria-current="step"' in response.content
    assert b'value="go:1"' not in response.content

    response = advance(client, response, **{"question-1": "ABC"})
    assert response.context["step"] == 2
    assert b'value="go:0"' in response.content
    assert b'value="go:1"' in response.content
    assert b'value="go:3"' not in response.content


def test_signature_is_a_separate_step_after_confirmation(wizard):
    client, url, procedure, _, _ = wizard
    procedure.signature_required = True
    procedure.save(update_fields=["signature_required"])
    response = choose(client, url, procedure)
    assert response.context["navigation_steps"][-1] == "Signature"
    response = advance(client, response, **{"question-1": "ABC"})
    response = advance(client, response, **{"question-1": "contact@example.test"})
    assert b"Submit procedure" not in response.content
    assert b'value="signature"' in response.content
    response = advance(client, response)
    assert response.context["step"] == response.context["confirmation_step"]
    assert response.context["confirmation_error"]
    response = advance(client, response, confirm_information="1")
    assert response.context["step"] == response.context["confirmation_step"] + 1
    assert b"Signing is not yet available" in response.content
    assert ProcedureTemplateAnswer.objects.get().status == ProcedureTemplateAnswer.Status.UNSUBMITTED
    assert not ProcedureTemplateAnswer.objects.get().question_responses.exists()
    signature_step = response.context["step"]
    response = advance(client, response, action=f"go:{signature_step - 1}")
    response = advance(client, response, action=f"go:{signature_step}")
    assert response.context["step"] == signature_step - 1
    assert response.context["confirmation_error"]


def test_step_menu_reopens_a_visited_page_with_validation(wizard):
    client, url, procedure, _, _ = wizard
    response = choose(client, url, procedure)
    response = advance(client, response, **{"question-1": "ABC"})
    response = advance(client, response, action="go:1", **{"question-1": "contact@example.test"})
    assert response.context["form"]["question-1"].value() == "ABC"
    assert b'value="go:2"' in response.content
    response = advance(client, response, action="go:2")
    assert response.context["step"] == 1
    assert response.context["form"].has_error("question-1", "required")
    response = advance(client, response, action="go:2", **{"question-1": "ABC"})
    assert response.context["step"] == 2
    assert response.context["form"]["question-1"].value() == "contact@example.test"


def test_tampered_draft_and_mismatched_selection_are_rejected(wizard):
    client, url, procedure, _, _ = wizard
    response = client.get(url)
    invalid = client.post(url, {"creation_token": f"{response.context['creation_token']}x"})
    assert invalid.status_code == 400
    other = ProcedureTemplate.objects.create(
        name="Other procedure",
        regulator=procedure.regulator,
        regulation=Regulation.objects.create(label="Other regulation"),
        state=ProcedureTemplate.State.PUBLISHED,
    )
    response = client.get(url)
    assert b"Other regulation" in response.content
    response = client.post(
        url, {"creation_token": response.context["creation_token"], "regulation": other.reference, "procedure": procedure.reference}
    )
    assert response.status_code == 400
    assert response.context["error"]
    assert not ProcedureTemplateAnswer.objects.exists()
    response = choose(client, url, procedure)
    invalid = client.post(response.request["PATH_INFO"], {"draft": f"{response.context['draft']}x", "action": "next"})
    assert invalid.status_code == 400


def test_popup_creates_one_version_and_dashboard_is_scoped_to_active_operator(wizard):
    client, url, procedure, _, _ = wizard
    dashboard = reverse("selfregistration")
    response = client.get(dashboard)
    assert b'data-bs-target="#sr-new-procedure"' in response.content
    assert b"Start procedure" in response.content
    assert not ProcedureTemplateAnswer.objects.exists()

    data = {"creation_token": response.context["creation_token"], "regulation": procedure.reference, "procedure": procedure.reference}
    created = client.post(url, data)
    assert created.status_code == 302
    assert client.post(url, data).url == created.url
    answer = ProcedureTemplateAnswer.objects.get()
    assert answer.procedure_template == procedure
    assert answer.status == ProcedureTemplateAnswer.Status.UNSUBMITTED
    assert answer.company.name == answer.company_name == "Wizard Operator"
    assert answer.created_by.email == answer.creator_name == "operator-sr@example.test"
    assert answer.creation_date <= answer.last_update
    details = client.get(created.url)
    assert re.search(rb'value="NIS2"\s+readonly\b', details.content)
    assert b'value="10 Example Street"' in details.content

    newer = ProcedureTemplateAnswer.objects.create(
        reference_group=answer.reference_group,
        company=answer.company,
        procedure_template=procedure,
        status=ProcedureTemplateAnswer.Status.PASSED,
    )
    ProcedureTemplateAnswer.objects.filter(pk=answer.pk).update(creation_date=newer.creation_date, last_update=timezone.now())
    foreign = ProcedureTemplateAnswer.objects.create(
        company=Company.objects.create(name="Another Operator", identifier="OTHER"),
        procedure_template=procedure,
    )
    response = client.get(dashboard, {"search": "NIS2", "status": "PASSED"})
    assert list(response.context["answers"]) == [newer]
    assert b'data-bs-target="#sr-status-legend"' in response.content
    assert b"Update required" in response.content
    assert not client.get(dashboard, {"status": "UNSUBMITTED"}).context["answers"]
    assert not client.get(dashboard, {"search": "missing"}).context["answers"]
    assert client.get(reverse("selfregistration_procedure", args=[foreign.public_id])).status_code == 404
    assert client.get(reverse("selfregistration_versions", args=[foreign.public_id])).status_code == 404
    assert client.get(reverse("selfregistration_snapshot", args=[foreign.public_id])).status_code == 404
    assert client.post(reverse("selfregistration_new_version", args=[foreign.public_id])).status_code == 404
    assert client.post(reverse("selfregistration_delete_procedure", args=[foreign.public_id])).status_code == 404

    procedure.state = ProcedureTemplate.State.ARCHIVED
    procedure.save(update_fields=["state"])
    assert client.get(created.url).status_code == 200


def test_operator_can_delete_an_empty_unsubmitted_procedure_without_versions(wizard):
    client, _, procedure, _, _ = wizard
    company = Company.objects.get(identifier="WIZARD")
    answer = ProcedureTemplateAnswer.objects.create(company=company, procedure_template=procedure)
    delete_url = reverse("selfregistration_delete_procedure", args=[answer.public_id])

    dashboard = client.get(reverse("selfregistration"))
    assert f'data-delete-url="{delete_url}"'.encode() in dashboard.content
    assert b'data-bs-target="#sr-delete-procedure"' in dashboard.content
    assert b'id="sr-delete-procedure-form" method="post"' in dashboard.content
    assert b"Are you sure you want to delete this procedure?" in dashboard.content
    assert client.get(delete_url).status_code == 405

    response = client.post(delete_url)
    assert response.url == reverse("selfregistration")
    assert not ProcedureTemplateAnswer.objects.filter(pk=answer.pk).exists()


def test_operator_cannot_delete_a_procedure_with_responses(wizard):
    client, _, procedure, first, _ = wizard
    company = Company.objects.get(identifier="WIZARD")
    answered = ProcedureTemplateAnswer.objects.create(company=company, procedure_template=procedure)
    answered.question_responses.create(
        placement=first.placements.get(position=1),
        payload={"value": "ABC"},
        creator_name="Operator",
        company_name=company.name,
    )
    delete_url = reverse("selfregistration_delete_procedure", args=[answered.public_id])
    assert delete_url.encode() not in client.get(reverse("selfregistration")).content
    client.post(delete_url)
    assert ProcedureTemplateAnswer.objects.filter(pk=answered.pk).exists()


def test_operator_cannot_delete_a_submitted_procedure(wizard):
    client, _, procedure, _, _ = wizard
    company = Company.objects.get(identifier="WIZARD")
    submitted = ProcedureTemplateAnswer.objects.create(
        company=company,
        procedure_template=procedure,
        status=ProcedureTemplateAnswer.Status.PASSED,
    )
    delete_url = reverse("selfregistration_delete_procedure", args=[submitted.public_id])
    assert delete_url.encode() not in client.get(reverse("selfregistration")).content
    client.post(delete_url)
    assert ProcedureTemplateAnswer.objects.filter(pk=submitted.pk).exists()


def test_operator_can_delete_an_empty_draft_of_a_submitted_procedure(wizard):
    client, _, procedure, _, _ = wizard
    company = Company.objects.get(identifier="WIZARD")
    submitted = ProcedureTemplateAnswer.objects.create(
        company=company,
        procedure_template=procedure,
        status=ProcedureTemplateAnswer.Status.PASSED,
    )
    draft = ProcedureTemplateAnswer.objects.create(
        company=company,
        procedure_template=procedure,
        reference_group=submitted.reference_group,
    )
    delete_url = reverse("selfregistration_delete_procedure", args=[draft.public_id])
    assert delete_url.encode() in client.get(reverse("selfregistration")).content
    client.post(delete_url)
    assert not ProcedureTemplateAnswer.objects.filter(pk=draft.pk).exists()
    assert ProcedureTemplateAnswer.objects.filter(pk=submitted.pk).exists()


def test_cancelling_a_new_version_discards_its_draft(wizard):
    client, _, procedure, _, _ = wizard
    company = Company.objects.get(identifier="WIZARD")
    submitted = ProcedureTemplateAnswer.objects.create(
        company=company,
        procedure_template=procedure,
        status=ProcedureTemplateAnswer.Status.PASSED,
    )
    wizard_page = client.get(client.post(reverse("selfregistration_new_version", args=[submitted.public_id])).url)
    draft = ProcedureTemplateAnswer.objects.exclude(pk=submitted.pk).get(reference_group=submitted.reference_group)
    delete_url = reverse("selfregistration_delete_procedure", args=[draft.public_id])
    assert f'formaction="{delete_url}"'.encode() in wizard_page.content

    response = client.post(delete_url, {"draft": wizard_page.context["draft"]})
    assert response.url == reverse("selfregistration")
    assert list(ProcedureTemplateAnswer.objects.filter(reference_group=submitted.reference_group)) == [submitted]


def test_conditional_group_answers_are_required_only_when_shown(wizard):
    client, url, procedure, first, _ = wizard
    question = ProcedureTemplateQuestion.objects.create(
        owner=procedure.regulator, label="Provide contacts?", question_type=ProcedureTemplateQuestion.Kind.SINGLE_CHOICE
    )
    yes = question.choices.create(label="Yes", position=1)
    no = question.choices.create(label="No", position=2)
    trigger = ProcedureTemplateQuestionPlacement.objects.create(page=first, question=question, position=2)
    group = ProcedureTemplateQuestionGroup.objects.create(owner=procedure.regulator, title="Contacts", max_occurrences=2)
    target = ProcedureTemplateQuestionPlacement.objects.create(page=first, question_group=group, position=3, is_conditional=True)
    ProcedureTemplateConditionalQuestion.objects.create(
        template_version=procedure, trigger_question=trigger, trigger_choice=yes, target=target
    )
    child = ProcedureTemplateQuestionPlacement.objects.create(
        parent_group=group, question=ProcedureTemplateQuestion.objects.create(owner=procedure.regulator, label="Name"), position=1
    )
    response = choose(client, url, procedure)
    answers = {"question-1": "ABC", "question-2": yes.reference}
    response = advance(client, response, action="add:group-3", **answers)
    response = advance(client, response, **(answers | {"group-3-1-question-1": "Alice"}))
    assert response.context["form"].has_error("group-3-2-question-1", "required")
    response = advance(client, response, **(answers | {"question-2": no.reference, "group-3-1-question-1": "Alice"}))
    response = advance(client, response, **{"question-1": "contact@example.test"})
    assert response.context["summary"][0][1] == [("Entity number", "ABC"), ("Provide contacts?", "No")]
    assert advance(client, response, confirm_information="1").url == reverse("selfregistration")
    stored = ProcedureTemplateAnswer.objects.get().question_responses
    assert not stored.filter(placement=child).exists()
    assert stored.get(placement=trigger).payload == {"value": {"choice_reference": str(no.reference)}}


def test_submission_keeps_typed_values_and_shared_group_occurrences(wizard):
    client, url, procedure, first, _ = wizard
    group = ProcedureTemplateQuestionGroup.objects.create(owner=procedure.regulator, title="Sites", min_occurrences=2)
    first.placements.create(question_group=group, position=2)
    count = group.questions.create(
        position=1, question=ProcedureTemplateQuestion.objects.create(owner=procedure.regulator, question_type="integer")
    )
    date = group.questions.create(
        position=2, question=ProcedureTemplateQuestion.objects.create(owner=procedure.regulator, question_type="date")
    )
    activities = ProcedureTemplateQuestion.objects.create(owner=procedure.regulator, question_type="multi_comment")
    first_choice = activities.choices.create(position=1)
    second_choice = activities.choices.create(position=2)
    choice = first.placements.create(question=activities, position=3)
    response = choose(client, url, procedure)
    response = advance(
        client,
        response,
        **{
            "question-1": "ABC",
            "group-2-1-question-1": "0",
            "group-2-2-question-1": "5",
            "group-2-1-question-2": "2026-12-01",
            "group-2-2-question-2": "2026-12-02",
            "question-3": [second_choice.reference, first_choice.reference],
            "question-3-comment": "Both",
        },
    )
    response = advance(client, response, **{"question-1": "contact@example.test"})
    assert advance(client, response, confirm_information="1").url == reverse("selfregistration")
    stored = ProcedureTemplateAnswer.objects.get().question_responses
    counts = stored.get(placement=count).payload["occurrences"]
    dates = stored.get(placement=date).payload["occurrences"]
    assert [item["value"] for item in counts] == [0, 5]
    assert [item["value"] for item in dates] == ["2026-12-01", "2026-12-02"]
    ids = [item["occurrence_id"] for item in counts]
    assert len(set(ids)) == 2
    assert [item["occurrence_id"] for item in dates] == ids
    assert stored.get(placement=choice).payload == {
        "value": {"choice_references": sorted([str(first_choice.reference), str(second_choice.reference)]), "comment": "Both"}
    }

    original = ProcedureTemplateAnswer.objects.get()
    original.review_comment = "<p>Please confirm the site counts.</p>"
    original.save(update_fields=["review_comment"])
    new_version = reverse("selfregistration_new_version", args=[original.public_id])
    dashboard = client.get(reverse("selfregistration"))
    assert b"More options" in dashboard.content
    assert b"data-sr-versions" in dashboard.content
    assert re.search(
        rb'<form method="post"\s+action="' + re.escape(new_version.encode()) + rb'">[^<]*<input[^>]*>\s*<button[^>]*title="Edit procedure"',
        dashboard.content,
    )
    assert client.get(new_version).status_code == 405
    response = client.post(new_version, follow=True)
    draft = response.context["answer"]
    assert draft.reference == original.reference
    assert draft.reference_group == original.reference_group
    assert draft.public_id != original.public_id
    assert draft.status == ProcedureTemplateAnswer.Status.UNSUBMITTED
    assert not draft.review_comment
    assert not draft.submission_date
    assert client.post(new_version).url == response.request["PATH_INFO"]
    assert ProcedureTemplateAnswer.objects.filter(reference_group=original.reference_group).count() == 2
    assert list(client.get(reverse("selfregistration")).context["answers"]) == [draft]

    history = reverse("selfregistration_versions", args=[draft.public_id])
    dashboard = reverse("selfregistration")
    assert client.get(history).url == dashboard
    snapshot = reverse("selfregistration_snapshot", args=[original.public_id])
    assert f'data-sr-versions="{history}?dialog=1"'.encode() in client.get(dashboard).content
    fragment = client.get(history, {"dialog": "1"})
    assert list(fragment.context["versions"]) == [original]
    assert snapshot.encode() in fragment.content
    assert b"?step=confirmation" in fragment.content
    assert b"<html" not in fragment.content
    snapshot_response = client.get(snapshot, {"step": "confirmation"})
    assert b"Please confirm the site counts." in snapshot_response.content
    assert re.search(rb'<a[^>]+href="' + re.escape(dashboard.encode()) + rb'">\s*Close', snapshot_response.content)
    assert client.post(snapshot).status_code == 405

    response = advance(client, response)
    assert response.context["form"]["group-2-2-question-1"].value() == "5"
    response = advance(
        client,
        response,
        **{
            "question-1": "ABC",
            "group-2-1-question-1": "1",
            "group-2-2-question-1": "5",
            "group-2-1-question-2": "2026-12-01",
            "group-2-2-question-2": "2026-12-02",
            "question-3": [second_choice.reference],
        },
    )
    assert response.context["form"]["question-1"].value() == "contact@example.test"
    response = advance(client, response, **{"question-1": "contact@example.test"})
    assert advance(client, response, confirm_information="1").url == reverse("selfregistration")
    new_counts = draft.question_responses.get(placement=count).payload["occurrences"]
    assert [item["occurrence_id"] for item in new_counts] == ids
    assert [item["value"] for item in new_counts] == [1, 5]
    assert stored.get(placement=count).payload["occurrences"] == counts
    assert list(client.get(history, {"dialog": "1"}).context["versions"]) == [draft, original]


def test_dashboard_filters_combine_with_search_and_multiple_statuses(wizard):
    client, _, procedure, _, _ = wizard
    company = Company.objects.get(identifier="WIZARD")
    telecom = Sector.objects.create(acronym="TEL", name="Telecom")
    energy = Sector.objects.create(acronym="ENE", name="Energy")
    company.sectors.set([telecom, energy])
    procedure.sectors.add(telecom)
    other = ProcedureTemplate.objects.create(
        name="Other procedure",
        regulation=Regulation.objects.create(label="Other regulation"),
        regulator=Regulator.objects.create(name="Other regulator"),
    )
    other.sectors.add(energy)
    passed = ProcedureTemplateAnswer.objects.create(
        company=company, procedure_template=procedure, status=ProcedureTemplateAnswer.Status.PASSED
    )
    under_review = ProcedureTemplateAnswer.objects.create(
        company=company, procedure_template=procedure, status=ProcedureTemplateAnswer.Status.UNDER_REVIEW
    )
    unrelated = ProcedureTemplateAnswer.objects.create(
        company=company, procedure_template=other, status=ProcedureTemplateAnswer.Status.PASSED
    )

    dashboard = reverse("selfregistration")
    assert client.get(reverse("selfregistration_register_data")).status_code == 404
    for field in ("regulation", "regulator"):
        assert list(client.get(dashboard, {field: str(other.reference)}).context["answers"]) == [unrelated]
    assert list(client.get(dashboard, {"sector": "ENE"}).context["answers"]) == [unrelated]
    response = client.get(
        dashboard,
        {"search": "NIS2", "regulation": str(procedure.reference), "sector": "TEL", "status": ["PASSED", "UNDER_REVIEW"]},
    )
    assert set(response.context["answers"]) == {passed, under_review}
    assert response.context["filter"].form["status"].value() == ["PASSED", "UNDER_REVIEW"]
    assert not client.get(dashboard, {"regulator": str(other.reference), "sector": "TEL"}).context["answers"]


def test_dashboard_remembers_filters_and_search_until_reset(wizard):
    client, _, procedure, _, _ = wizard
    company = Company.objects.get(identifier="WIZARD")
    passed = ProcedureTemplateAnswer.objects.create(
        company=company, procedure_template=procedure, status=ProcedureTemplateAnswer.Status.PASSED
    )
    under_review = ProcedureTemplateAnswer.objects.create(
        company=company, procedure_template=procedure, status=ProcedureTemplateAnswer.Status.UNDER_REVIEW
    )
    dashboard = reverse("selfregistration")

    client.get(dashboard, {"status": "PASSED"})
    client.get(dashboard, {"search": str(passed.reference)})
    response = client.get(dashboard)
    assert list(response.context["answers"]) == [passed]
    assert response.context["is_filtered"]

    reset = client.get(dashboard, {"reset": "true"})
    assert reset.url == dashboard
    response = client.get(dashboard)
    assert set(response.context["answers"]) == {passed, under_review}
    assert not response.context["is_filtered"]


def test_dashboard_ignores_a_remembered_filter_that_no_longer_applies(wizard):
    client, _, procedure, _, _ = wizard
    company = Company.objects.get(identifier="WIZARD")
    answer = ProcedureTemplateAnswer.objects.create(company=company, procedure_template=procedure)
    dashboard = reverse("selfregistration")

    response = client.get(dashboard, {"regulation": str(uuid4())})
    assert list(response.context["answers"]) == [answer]
    assert not response.context["is_filtered"]


def test_submission_filter_uses_latest_submission_even_when_latest_version_is_a_draft(wizard):
    client, _, procedure, _, _ = wizard
    company = Company.objects.get(identifier="WIZARD")
    now = timezone.now()
    earlier = ProcedureTemplateAnswer.objects.create(
        company=company,
        procedure_template=procedure,
        submission_date=now - timedelta(days=8),
        status=ProcedureTemplateAnswer.Status.PASSED,
    )
    ProcedureTemplateAnswer.objects.create(
        company=company,
        procedure_template=procedure,
        reference_group=earlier.reference_group,
        submission_date=now - timedelta(days=2),
        status=ProcedureTemplateAnswer.Status.PASSED,
    )
    current = ProcedureTemplateAnswer.objects.create(company=company, procedure_template=procedure, reference_group=earlier.reference_group)
    ProcedureTemplateAnswer.objects.create(company=company, procedure_template=procedure)

    dashboard = reverse("selfregistration")
    date_filter = {"regulation": str(procedure.reference), "submission_date": timezone.localdate(now - timedelta(days=4)).isoformat()}
    assert not client.get(dashboard, date_filter | {"submission_comparison": "before"}).context["answers"]
    assert list(client.get(dashboard, date_filter | {"submission_comparison": "after"}).context["answers"]) == [current]
    date_filter["submission_date"] = timezone.localdate(now).isoformat()
    assert list(client.get(dashboard, date_filter).context["answers"]) == [current]


CONFIRM_ON_HOME = f"{reverse('index')}?confirm-selfregistration"


def test_operator_confirms_company_from_the_homepage(wizard):
    client, *_ = wizard
    home = client.get(reverse("index"))
    assert home.status_code == 200
    assert b'data-bs-target="#sr-confirm-company"' in home.content
    assert b'id="sr-confirm-company"' in home.content
    assert b"data-sr-open" not in home.content
    assert b"Wizard Operator" in home.content

    response = client.post(reverse("selfregistration_confirm_company"), {"company_choice": "current"})
    assert response.url == reverse("selfregistration")
    dashboard = client.get(response.url)
    assert dashboard.status_code == 200
    assert b'id="sr-confirm-company"' not in dashboard.content


def test_invalid_company_choice_is_refused(wizard):
    client, *_ = wizard
    assert client.post(reverse("selfregistration_confirm_company"), {"company_choice": "unknown"}).status_code == 400
    assert client.get(reverse("selfregistration_confirm_company")).status_code == 405


def test_module_without_a_company_choice_reopens_the_homepage_dialog(wizard):
    client, url, *_ = wizard
    session = client.session
    del session["selfregistration_company"]
    session.save()
    response = client.get(reverse("selfregistration"))
    assert response.url == CONFIRM_ON_HOME
    assert b"data-sr-open" in client.get(response.url).content
    assert client.get(url).status_code == 404


def test_operator_with_only_selfregistration_is_asked_on_the_homepage(wizard):
    client, *_ = wizard
    Functionality.objects.filter(type="incidents").update(is_active=False)
    session = client.session
    del session["selfregistration_company"]
    session.save()
    assert client.get(reverse("index")).url == reverse("selfregistration")
    assert client.get(CONFIRM_ON_HOME).status_code == 200


def test_module_chosen_before_login_still_asks_for_the_company(wizard):
    client, *_ = wizard
    session = client.session
    del session["selfregistration_company"]
    session.save()
    response = client.get(reverse("index"), {"module": "selfregistration"}, follow=True)
    assert response.redirect_chain[-1][0] == CONFIRM_ON_HOME
    assert b"data-sr-open" in response.content


def test_module_chosen_before_login_asks_to_select_the_company_first(wizard):
    client, *_ = wizard
    other = Company.objects.create(identifier="SUBSIDIARY", name="Subsidiary")
    CompanyUser.objects.create(user=User.objects.get(email="operator-sr@example.test"), company=other, approved=True)
    session = client.session
    del session["company_in_use"]
    session.save()
    home = f"{reverse('index')}?module=selfregistration"
    assert "registration/select_company.html" in [template.name for template in client.get(home).templates]
    response = client.post(home, {"select_company": other.pk}, follow=True)
    assert response.redirect_chain[-1][0] == CONFIRM_ON_HOME
    assert b"Subsidiary" in response.content


def test_changing_active_company_requires_a_new_confirmation(wizard):
    client, url, *_ = wizard
    other = Company.objects.create(identifier="SUBSIDIARY", name="Subsidiary")
    CompanyUser.objects.create(user=User.objects.get(email="operator-sr@example.test"), company=other, approved=True)
    session = client.session
    session["company_in_use"] = other.pk
    session.save()
    assert client.get(reverse("selfregistration")).url == CONFIRM_ON_HOME
    assert b"Subsidiary" in client.get(CONFIRM_ON_HOME).content
    assert client.get(url).status_code == 404


def test_operator_choosing_another_company_works_without_a_linked_company(wizard):
    client, url, procedure, _, _ = wizard
    user = User.objects.get(email="operator-sr@example.test")
    company_answer = ProcedureTemplateAnswer.objects.create(company=Company.objects.get(identifier="WIZARD"), procedure_template=procedure)
    ProcedureTemplateAnswer.objects.create(procedure_template=procedure, created_by=User.objects.create(email="someone-else@example.test"))
    dashboard = reverse("selfregistration")

    assert client.post(reverse("selfregistration_confirm_company"), {"company_choice": "other"}).url == dashboard
    response = client.get(dashboard)
    assert not response.context["answers"]
    data = {"creation_token": response.context["creation_token"], "regulation": procedure.reference, "procedure": procedure.reference}
    assert client.post(url, data).status_code == 302

    answer = ProcedureTemplateAnswer.objects.get(created_by=user)
    assert answer.company is None
    assert answer.company_name == ""
    assert list(client.get(dashboard).context["answers"]) == [answer]
    assert client.get(reverse("selfregistration_procedure", args=[company_answer.public_id])).status_code == 404


def test_independent_user_enters_without_company_confirmation(db, otp_client):
    user = User.objects.create(
        email="independent-sr@example.test", email_verified=True, accepted_terms=True, accepted_terms_date=timezone.now()
    )
    group, _ = Group.objects.get_or_create(name="IncidentUser")
    user.groups.add(group)
    Functionality.objects.create(type="selfregistration", name="Self-registration").roles.add(group)
    client = otp_client(user)

    response = client.get(reverse("selfregistration"))
    assert response.status_code == 200
    assert "operator/sr_dashboard.html" in [template.name for template in response.templates]
    assert b'id="sr-confirm-company"' not in client.get(CONFIRM_ON_HOME, follow=True).content
    assert client.post(reverse("selfregistration_confirm_company"), {"company_choice": "other"}).status_code == 404


def test_dashboard_sorts_by_a_column_and_remembers_it(wizard):
    client, _, procedure, _, _ = wizard
    company = Company.objects.get(identifier="WIZARD")
    first = ProcedureTemplateAnswer.objects.create(company=company, procedure_template=procedure)
    second = ProcedureTemplateAnswer.objects.create(company=company, procedure_template=procedure)
    dashboard = reverse("selfregistration")

    ascending = sorted([first, second], key=lambda answer: answer.reference.lower())
    response = client.get(dashboard, {"sort_field": "reference", "sort_direction": "asc"})
    assert list(response.context["answers"]) == ascending
    assert list(client.get(dashboard).context["answers"]) == ascending
    descending = client.get(dashboard, {"sort_field": "reference", "sort_direction": "desc"})
    assert list(descending.context["answers"]) == ascending[::-1]


def test_dashboard_lists_procedures_in_pages(wizard):
    client, _, procedure, _, _ = wizard
    company = Company.objects.get(identifier="WIZARD")
    for _index in range(11):
        ProcedureTemplateAnswer.objects.create(company=company, procedure_template=procedure)
    dashboard = reverse("selfregistration")

    first_page = client.get(dashboard, {"per_page": "10"})
    assert len(first_page.context["answers"]) == 10
    assert first_page.context["answers"].paginator.count == 11
    assert len(client.get(dashboard, {"page": "2"}).context["answers"]) == 1


@pytest.mark.parametrize("sort_field", list(ALLOWED_SORT_FIELDS))
def test_dashboard_sorts_by_every_column(wizard, sort_field):
    client, _, procedure, _, _ = wizard
    answer = ProcedureTemplateAnswer.objects.create(company=Company.objects.get(identifier="WIZARD"), procedure_template=procedure)

    response = client.get(reverse("selfregistration"), {"sort_field": sort_field, "sort_direction": "asc"})
    assert list(response.context["answers"]) == [answer]


@pytest.mark.parametrize("status", [ProcedureTemplateAnswer.Status.PASSED, ProcedureTemplateAnswer.Status.REVISION_REQUIRED])
def test_operator_edits_a_submitted_procedure_through_a_new_version(wizard, status):
    client, _, procedure, _, _ = wizard
    submitted = ProcedureTemplateAnswer.objects.create(
        company=Company.objects.get(identifier="WIZARD"), procedure_template=procedure, status=status
    )
    content = client.get(reverse("selfregistration")).content.decode()
    new_version = reverse("selfregistration_new_version", args=[submitted.public_id])
    assert re.search(
        rf'<form method="post"\s+action="{re.escape(new_version)}">[^<]*<input[^>]*>\s*<button[^>]*title="Edit procedure"', content
    )
    # Reading the submission without starting a version is in Version control, not a View entry of More options.
    menu = content.split('class="dropdown-menu more-actions-dropdown"', 1)[1].split("</ul>", 1)[0]
    assert "custom-icon-view" not in menu
    assert reverse("selfregistration_versions", args=[submitted.public_id]) in menu


def test_nested_contacts_are_counted_and_restored_per_company(wizard):
    client, url, procedure, first, _ = wizard
    companies = ProcedureTemplateQuestionGroup.objects.create(owner=procedure.regulator, title="Companies", max_occurrences=2)
    contacts = ProcedureTemplateQuestionGroup.objects.create(owner=procedure.regulator, title="Contacts", max_occurrences=2)
    first.placements.create(question_group=companies, position=2)
    company = companies.questions.create(
        question=ProcedureTemplateQuestion.objects.create(owner=procedure.regulator, label="Company name"), position=1
    )
    companies.questions.create(question_group=contacts, position=2)
    email = contacts.questions.create(
        question=ProcedureTemplateQuestion.objects.create(owner=procedure.regulator, label="Contact e-mail", question_type="email"),
        position=1,
    )

    response = choose(client, url, procedure)
    answers = {"question-1": "ABC", "group-2-1-question-1": "Alpha", "group-2-1-group-2-1-question-1": "alice@example.test"}
    assert response.context["form"].groups["group-2"].answer_count == 0
    response = advance(client, response, "add:group-2", **answers)
    assert b'value="add:group-2-1-group-2"' in response.content
    assert b'value="add:group-2-2-group-2"' in response.content
    answers["group-2-2-question-1"] = "Beta"
    response = advance(client, response, "add:group-2-1-group-2", **answers)
    assert response.context["form"].counts == {"group-2": 2, "group-2-1-group-2": 2, "group-2-2-group-2": 1}
    assert {key: group.answer_count for key, group in response.context["form"].groups.items()} == {
        "group-2": 2,
        "group-2-1-group-2": 1,
        "group-2-2-group-2": 0,
    }

    answers["group-2-1-group-2-2-question-1"] = "anna@example.test"
    response = advance(client, response, **answers)
    assert response.context["form"].has_error("group-2-2-group-2-1-question-1", "required")
    answers["group-2-2-group-2-1-question-1"] = "bob@example.test"
    response = advance(client, response, **answers)
    response = advance(client, response, **{"question-1": "operator@example.test"})
    assert b"Companies 1" in response.content
    assert b"Contacts 2" in response.content
    assert advance(client, response, confirm_information="1").url == reverse("selfregistration")

    original = procedure.procedure_answers.get()
    alpha, beta = original.question_responses.get(placement=company).payload["occurrences"]
    alice, anna, bob = original.question_responses.get(placement=email).payload["occurrences"]
    assert [entry["parent_occurrence_id"] for entry in (alice, anna, bob)] == [
        alpha["occurrence_id"],
        alpha["occurrence_id"],
        beta["occurrence_id"],
    ]
    assert [entry["position"] for entry in (alice, anna, bob)] == [1, 2, 1]

    snapshot = client.get(reverse("selfregistration_snapshot", args=[original.public_id]), {"step": "1"})
    assert b"anna@example.test" in snapshot.content
    assert b"bob@example.test" in snapshot.content
    assert snapshot.context["form"].groups["group-2-1-group-2"].answer_count == 2
    assert b'value="add:group-2-1-group-2"' not in snapshot.content

    response = client.post(reverse("selfregistration_new_version", args=[original.public_id]), follow=True)
    revision = response.context["answer"]
    response = advance(client, response)
    assert response.context["form"]["group-2-1-group-2-2-question-1"].value() == "anna@example.test"
    assert response.context["form"]["group-2-2-group-2-1-question-1"].value() == "bob@example.test"

    response = advance(client, response, "remove:group-2", **answers)
    assert "group-2-2-group-2" not in response.context["form"].counts
    response = advance(client, response, "add:group-2", **answers)
    assert not response.context["form"]["group-2-2-group-2-1-question-1"].value()
    answers["group-2-2-question-1"] = "Gamma"
    answers["group-2-2-group-2-1-question-1"] = "grace@example.test"
    response = advance(client, response, **answers)
    response = advance(client, response, **{"question-1": "operator@example.test"})
    assert advance(client, response, confirm_information="1").url == reverse("selfregistration")
    revised_contacts = revision.question_responses.get(placement=email).payload["occurrences"]
    assert revised_contacts[:2] == [alice, anna]
    assert revised_contacts[2]["parent_occurrence_id"] != beta["occurrence_id"]
    assert revised_contacts[2]["occurrence_id"] != bob["occurrence_id"]


def test_conditional_subgroup_is_visible_only_for_the_company_that_enables_it(wizard):
    client, url, procedure, first, _ = wizard
    companies = ProcedureTemplateQuestionGroup.objects.create(owner=procedure.regulator, title="Companies", min_occurrences=2)
    contacts = ProcedureTemplateQuestionGroup.objects.create(owner=procedure.regulator, title="Contacts")
    first.placements.create(question_group=companies, position=2)
    question = ProcedureTemplateQuestion.objects.create(
        owner=procedure.regulator, question_type=ProcedureTemplateQuestion.Kind.SINGLE_CHOICE
    )
    yes = question.choices.create(position=1, label="Yes")
    no = question.choices.create(position=2, label="No")
    trigger = companies.questions.create(question=question, position=1)
    target = companies.questions.create(question_group=contacts, position=2, is_conditional=True)
    email = contacts.questions.create(
        question=ProcedureTemplateQuestion.objects.create(owner=procedure.regulator, question_type="email"), position=1
    )
    procedure.conditional_questions.create(trigger_question=trigger, trigger_choice=yes, target=target)

    response = choose(client, url, procedure)
    response = advance(
        client,
        response,
        **{
            "question-1": "ABC",
            "group-2-1-question-1": yes.reference,
            "group-2-2-question-1": no.reference,
            "group-2-2-group-2-1-question-1": "hidden@example.test",
        },
    )
    form = response.context["form"]
    assert form.has_error("group-2-1-group-2-1-question-1", "required")
    assert not form.groups["group-2-2-group-2"].visible
    assert form.groups["group-2-2-group-2"].answer_count == 0
    assert "group-2-2-group-2-1-question-1" not in form.draft_answers()

    response = advance(
        client,
        response,
        **{
            "question-1": "ABC",
            "group-2-1-question-1": yes.reference,
            "group-2-2-question-1": no.reference,
            "group-2-1-group-2-1-question-1": "visible@example.test",
        },
    )
    response = advance(client, response, **{"question-1": "operator@example.test"})
    assert advance(client, response, confirm_information="1").status_code == 302
    entries = procedure.procedure_answers.get().question_responses.get(placement=email).payload["occurrences"]
    assert [entry["value"] for entry in entries] == ["visible@example.test"]
