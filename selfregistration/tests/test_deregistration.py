"""Operators ask to leave the register from the dashboard's More options menu.

Regulator administrators deregister them from the Register data page.
"""

import re
from datetime import timedelta

import pytest
from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone

from governanceplatform.models import Company, CompanyUser, Functionality, Regulation, Regulator, RegulatorUser, User
from selfregistration.models import (
    Deregistration,
    PageInTemplate,
    ProcedureTemplate,
    ProcedureTemplateAnswer,
    ProcedureTemplatePage,
    ProcedureTemplateQuestion,
    RegisterColumn,
    RegisterEntry,
)

Status = ProcedureTemplateAnswer.Status


@pytest.fixture
def operator_client(db, otp_client):
    user = User.objects.create(
        email="operator-dereg@example.test", email_verified=True, accepted_terms=True, accepted_terms_date=timezone.now()
    )
    company = Company.objects.create(identifier="DEREG", name="Dereg Operator")
    CompanyUser.objects.create(user=user, company=company, approved=True)
    functionality = Functionality.objects.create(type="selfregistration", name="Self-registration")
    functionality.roles.set(user.groups.all())
    procedure = ProcedureTemplate.objects.create(
        name="NIS2 procedure",
        regulation=Regulation.objects.create(label="NIS2"),
        regulator=Regulator.objects.create(name="Regulator"),
        state=ProcedureTemplate.State.PUBLISHED,
        signature_required=False,
    )
    client = otp_client(user)
    client.post(reverse("selfregistration_confirm_company"), {"company_choice": "current"})
    return client, user, company, procedure


def submitted(company: Company, procedure: ProcedureTemplate, status: str, **fields) -> ProcedureTemplateAnswer:
    return ProcedureTemplateAnswer.objects.create(
        company=company, procedure_template=procedure, status=status, submission_date=timezone.now(), **fields
    )


def request_url(answer: ProcedureTemplateAnswer) -> str:
    return reverse("selfregistration_request_deregistration", args=[answer.public_id])


def valid_request(**overrides) -> dict[str, str]:
    return {
        "reason": "Transfer to a group entity",
        "effective_date": (timezone.localdate() + timedelta(days=30)).isoformat(),
        "justification": "Our numbering resources moved to another group entity.",
        **overrides,
    }


def test_more_options_offers_deregistration_only_for_a_passed_procedure(operator_client):
    client, _, company, procedure = operator_client
    passed = submitted(company, procedure, Status.PASSED)
    under_review = submitted(company, procedure, Status.UNDER_REVIEW)

    content = client.get(reverse("selfregistration")).content.decode()

    assert f'data-sr-deregistration="{request_url(passed)}?dialog=1"' in content
    assert request_url(under_review) not in content
    assert 'id="sr-deregistration"' in content


def test_dialog_shows_the_three_fields(operator_client):
    client, _, company, procedure = operator_client
    passed = submitted(company, procedure, Status.PASSED)

    response = client.get(request_url(passed), {"dialog": "1"})

    assert response.status_code == 200
    content = response.content.decode()
    assert passed.reference in content
    assert 'name="reason"' in content
    date_input = re.search(r'<input[^>]*name="effective_date"[^>]*>', content)
    assert date_input is not None
    assert "datetimepicker-input" in date_input[0]
    assert f'data-min-date="{timezone.localdate().isoformat()}"' in date_input[0]
    assert "data-max-date" not in date_input[0]
    assert 'name="justification"' in content


def test_opening_the_request_outside_the_dashboard_returns_to_it(operator_client):
    client, _, company, procedure = operator_client
    passed = submitted(company, procedure, Status.PASSED)

    assert client.get(request_url(passed)).url == reverse("selfregistration")


def test_submitted_request_is_saved_and_awaits_the_regulator(operator_client):
    client, user, company, procedure = operator_client
    passed = submitted(company, procedure, Status.PASSED)

    response = client.post(request_url(passed), valid_request())

    assert response.url == reverse("selfregistration")
    passed.refresh_from_db()
    assert passed.status == Status.DEREGISTRATION_REQUESTED
    assert passed.logs.get().action == "REQUEST DEREGISTRATION"
    saved = Deregistration.objects.get(procedure_answer=passed)
    assert (saved.reason, saved.justification) == ("Transfer to a group entity", "Our numbering resources moved to another group entity.")
    assert saved.effective_date == timezone.localdate() + timedelta(days=30)
    assert (saved.initiated_by, saved.created_by) == (Deregistration.Initiator.OPERATOR, user)
    assert [str(message) for message in get_messages(response.wsgi_request)] == [
        "Your deregistration request has been sent to the regulator."
    ]


def test_effective_date_today_is_accepted(operator_client):
    client, _, company, procedure = operator_client
    passed = submitted(company, procedure, Status.PASSED)

    client.post(request_url(passed), valid_request(effective_date=timezone.localdate().isoformat()))

    assert Deregistration.objects.filter(procedure_answer=passed).exists()


def test_effective_date_in_the_past_is_refused(operator_client):
    client, _, company, procedure = operator_client
    passed = submitted(company, procedure, Status.PASSED)

    response = client.post(request_url(passed), valid_request(effective_date=(timezone.localdate() - timedelta(days=1)).isoformat()))

    assert response.status_code == 400
    assert "The effective date cannot be in the past." in response.content.decode()
    passed.refresh_from_db()
    assert passed.status == Status.PASSED
    assert not Deregistration.objects.exists()


@pytest.mark.parametrize("field", ["reason", "effective_date", "justification"])
def test_every_field_is_required(operator_client, field):
    client, _, company, procedure = operator_client
    passed = submitted(company, procedure, Status.PASSED)

    response = client.post(request_url(passed), valid_request(**{field: ""}))

    assert response.status_code == 400
    assert response.context["form"].errors[field]
    assert not Deregistration.objects.exists()


@pytest.mark.parametrize("status", [Status.UNDER_REVIEW, Status.REVISION_REQUIRED, Status.UPDATE_REQUIRED, Status.DEREGISTRATION_REQUESTED])
def test_only_a_passed_procedure_can_be_withdrawn(operator_client, status):
    client, _, company, procedure = operator_client
    answer = submitted(company, procedure, status)

    assert client.post(request_url(answer), valid_request()).status_code == 404
    assert not Deregistration.objects.exists()


def test_a_procedure_cannot_be_withdrawn_twice(operator_client):
    client, _, company, procedure = operator_client
    passed = submitted(company, procedure, Status.PASSED)
    client.post(request_url(passed), valid_request())

    assert client.post(request_url(passed), valid_request()).status_code == 404
    assert Deregistration.objects.count() == 1


def test_a_passed_version_with_a_newer_draft_cannot_be_withdrawn(operator_client):
    client, _, company, procedure = operator_client
    passed = submitted(company, procedure, Status.PASSED)
    ProcedureTemplateAnswer.objects.create(company=company, procedure_template=procedure, reference_group=passed.reference_group)

    assert client.post(request_url(passed), valid_request()).status_code == 404
    assert not Deregistration.objects.exists()


def test_operator_cannot_withdraw_another_companys_procedure(operator_client):
    client, _, _, procedure = operator_client
    foreign = submitted(Company.objects.create(identifier="OTHER", name="Other operator"), procedure, Status.PASSED)

    assert client.get(request_url(foreign), {"dialog": "1"}).status_code == 404
    assert client.post(request_url(foreign), valid_request()).status_code == 404
    foreign.refresh_from_db()
    assert foreign.status == Status.PASSED


def regulator_user(regulator: Regulator, email: str, *, administrator: bool) -> User:
    user = User.objects.create(email=email, is_staff=True, email_verified=True, accepted_terms=True, accepted_terms_date=timezone.now())
    RegulatorUser.objects.create(user=user, regulator=regulator, is_regulator_administrator=administrator)
    return user


@pytest.fixture
def regulator(db):
    """A regulator administrator and user, and a published template of theirs."""
    regulator = Regulator.objects.create(name="ILR")
    admin = regulator_user(regulator, "dereg-admin@example.test", administrator=True)
    reader = regulator_user(regulator, "dereg-reader@example.test", administrator=False)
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
    # The register lists its entries only once it has a column.
    page = PageInTemplate.objects.create(
        template_version=template, category=ProcedureTemplatePage.objects.create(owner=regulator, title="Entity"), position=1
    )
    name = page.placements.create(question=ProcedureTemplateQuestion.objects.create(owner=regulator, label="Name"), position=1)
    RegisterColumn.objects.create(procedure_template=template, placement=name, position=1)
    return {"admin": admin, "reader": reader, "template": template}


def registered(template: ProcedureTemplate, status: str = Status.PASSED) -> ProcedureTemplateAnswer:
    answer = ProcedureTemplateAnswer.objects.create(
        procedure_template=template, company_name="Post Telecom S.A.", status=status, submission_date=timezone.now()
    )
    RegisterEntry.objects.create(
        reference_group=answer.reference_group,
        answer=answer,
        first_registered_at=timezone.now(),
        registered_at=timezone.now(),
        registered_by_name="Regulator",
    )
    return answer


def deregister_url(answer: ProcedureTemplateAnswer) -> str:
    return reverse("selfregistration_deregister_operator", args=[answer.public_id])


def test_register_data_offers_deregistration_only_for_a_passed_latest_version(regulator, otp_client):
    passed = registered(regulator["template"])
    superseded = registered(regulator["template"])
    ProcedureTemplateAnswer.objects.create(
        procedure_template=regulator["template"],
        reference_group=superseded.reference_group,
        status=Status.UNDER_REVIEW,
        submission_date=timezone.now(),
    )

    content = otp_client(regulator["admin"]).get(reverse("selfregistration_register_data")).content.decode()

    assert f'data-sr-deregistration="{deregister_url(passed)}?dialog=1"' in content
    assert deregister_url(superseded) not in content
    assert 'id="sr-deregistration"' in content


def test_regulator_user_deregisters_as_an_administrator_does(regulator, otp_client):
    passed = registered(regulator["template"])
    client = otp_client(regulator["reader"])

    for page in ("selfregistration", "selfregistration_register_data"):
        assert deregister_url(passed) in client.get(reverse(page)).content.decode()
    assert client.post(deregister_url(passed), valid_request()).status_code == 302
    passed.refresh_from_db()
    assert passed.status == Status.DEREGISTERED
    assert passed.logs.get().action == "DEREGISTER"


def test_regulator_dialog_names_the_operator_and_confirms_with_deregister(regulator, otp_client):
    passed = registered(regulator["template"])

    response = otp_client(regulator["admin"]).get(deregister_url(passed), {"dialog": "1"})

    assert response.status_code == 200
    content = response.content.decode()
    assert "Post Telecom S.A. ·" in content
    assert passed.reference in content
    assert ">Deregister<" in content.replace("\n", "").replace(" ", "")


def test_opening_the_deregistration_outside_the_register_returns_to_it(regulator, otp_client):
    passed = registered(regulator["template"])

    assert otp_client(regulator["admin"]).get(deregister_url(passed)).url == reverse("selfregistration_register_data")


def test_regulator_deregisters_the_operator_at_once(regulator, otp_client):
    passed = registered(regulator["template"])

    response = otp_client(regulator["admin"]).post(deregister_url(passed), valid_request())

    assert response.url == reverse("selfregistration_register_data")
    passed.refresh_from_db()
    assert passed.status == Status.DEREGISTERED
    assert passed.logs.get().action == "DEREGISTER"
    saved = Deregistration.objects.get(procedure_answer=passed)
    assert (saved.initiated_by, saved.created_by) == (Deregistration.Initiator.REGULATOR, regulator["admin"])
    assert [str(message) for message in get_messages(response.wsgi_request)] == ["The operator has been deregistered."]
    assert RegisterEntry.objects.get().answer == passed


def test_regulator_deregistration_refuses_a_past_effective_date(regulator, otp_client):
    passed = registered(regulator["template"])

    response = otp_client(regulator["admin"]).post(
        deregister_url(passed), valid_request(effective_date=(timezone.localdate() - timedelta(days=1)).isoformat())
    )

    assert response.status_code == 400
    passed.refresh_from_db()
    assert passed.status == Status.PASSED
    assert not Deregistration.objects.exists()


@pytest.mark.parametrize("status", [Status.UNDER_REVIEW, Status.DEREGISTRATION_REQUESTED, Status.DEREGISTERED])
def test_regulator_deregisters_only_a_passed_version(regulator, otp_client, status):
    answer = registered(regulator["template"], status)

    assert otp_client(regulator["admin"]).post(deregister_url(answer), valid_request()).status_code == 404
    assert not Deregistration.objects.exists()


def test_regulator_cannot_deregister_once_a_newer_version_is_submitted(regulator, otp_client):
    passed = registered(regulator["template"])
    ProcedureTemplateAnswer.objects.create(
        procedure_template=regulator["template"],
        reference_group=passed.reference_group,
        status=Status.UNDER_REVIEW,
        submission_date=timezone.now(),
    )

    assert otp_client(regulator["admin"]).post(deregister_url(passed), valid_request()).status_code == 404
    assert not Deregistration.objects.exists()


def test_regulator_cannot_deregister_another_regulators_operator(regulator, otp_client):
    other = ProcedureTemplate.objects.create(
        regulator=Regulator.objects.create(name="Other"),
        regulation=regulator["template"].regulation,
        state=ProcedureTemplate.State.PUBLISHED,
    )
    foreign = registered(other)

    assert otp_client(regulator["admin"]).post(deregister_url(foreign), valid_request()).status_code == 404
    foreign.refresh_from_db()
    assert foreign.status == Status.PASSED


def test_regulator_dashboard_offers_deregistration_only_for_a_passed_procedure(regulator, otp_client):
    passed = registered(regulator["template"])
    under_review = registered(regulator["template"], Status.UNDER_REVIEW)

    content = otp_client(regulator["admin"]).get(reverse("selfregistration")).content.decode()

    assert f'data-sr-deregistration="{deregister_url(passed)}?dialog=1&amp;from=dashboard"' in content
    assert deregister_url(under_review) not in content
    assert 'id="sr-deregistration"' in content
    assert "Request deregistration" not in content


def test_deregistration_from_the_dashboard_returns_to_it(regulator, otp_client):
    passed = registered(regulator["template"])
    client = otp_client(regulator["admin"])

    dialog = client.get(deregister_url(passed), {"dialog": "1", "from": "dashboard"})
    form = re.search(r'action="([^"]+)"', dialog.content.decode())
    assert form is not None
    action = form[1].replace("&amp;", "&")
    response = client.post(action, valid_request())

    assert response.url == reverse("selfregistration")
    passed.refresh_from_db()
    assert passed.status == Status.DEREGISTERED
    assert passed.logs.get().action == "DEREGISTER"
