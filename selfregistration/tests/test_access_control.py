"""Each rule of access_control.py refuses what it must: one test per refusal, plus the company-less applicant's own access."""

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone

from governanceplatform.models import Company, CompanyUser, Functionality, Regulation, Regulator, RegulatorUser, Sector, User
from selfregistration.access_control import (
    applicant_answers,
    register_templates,
    regulator_submissions,
)
from selfregistration.models import ProcedureTemplate, ProcedureTemplateAnswer

Status = ProcedureTemplateAnswer.Status
SR_ROLES = ["RegulatorAdmin", "RegulatorUser", "OperatorAdmin", "OperatorUser", "IncidentUser"]


def make_user(email: str) -> User:
    return User.objects.create(email=email, email_verified=True, accepted_terms=True, accepted_terms_date=timezone.now())


def regulator_member(regulator: Regulator, email: str, *, administrator: bool) -> User:
    user = make_user(email)
    user.is_staff = True
    user.save(update_fields=["is_staff"])
    RegulatorUser.objects.create(user=user, regulator=regulator, is_regulator_administrator=administrator)
    return user


def operator(company: Company, email: str) -> User:
    user = make_user(email)
    CompanyUser.objects.create(user=user, company=company, approved=True)
    return user


def independent_user(email: str) -> User:
    user = make_user(email)
    user.groups.add(Group.objects.get_or_create(name="IncidentUser")[0])
    return user


def record(template: ProcedureTemplate, *, company: Company | None, created_by: User, status: str) -> ProcedureTemplateAnswer:
    answer = ProcedureTemplateAnswer(
        procedure_template=template,
        company=company,
        created_by=created_by,
        status=status,
        company_name=company.name if company else "Unlisted entity",
        creator_name=created_by.email,
        submission_date=None if status == Status.UNSUBMITTED else timezone.now(),
    )
    answer.save()
    return answer


@pytest.fixture
def world(db):
    """Two regulators with the module, each with a published template; two operators; two users without a company."""
    functionality = Functionality.objects.create(type="selfregistration", name="Self-registration")
    functionality.roles.set([Group.objects.get_or_create(name=role)[0] for role in SR_ROLES])
    regulation = Regulation.objects.create(label="NIS2")

    regulators, templates = {}, {}
    for key in ("own", "other"):
        regulator = Regulator.objects.create(name=f"Regulator {key}")
        regulator.functionalities.add(functionality)
        regulators[key] = regulator
        templates[key] = ProcedureTemplate.objects.create(
            name=f"Procedure {key}",
            regulator=regulator,
            regulation=regulation,
            state=ProcedureTemplate.State.PUBLISHED,
            published_at=timezone.now(),
            signature_required=False,
        )
    templates["draft"] = ProcedureTemplate.objects.create(name="Unpublished", regulator=regulators["own"], regulation=regulation)

    companies = {key: Company.objects.create(identifier=key.upper(), name=f"Company {key}") for key in ("own", "other")}
    users = {
        "reviewer": regulator_member(regulators["own"], "reviewer@example.test", administrator=True),
        "reader": regulator_member(regulators["own"], "reader@example.test", administrator=False),
        "other_reviewer": regulator_member(regulators["other"], "other-reviewer@example.test", administrator=True),
        "operator": operator(companies["own"], "operator@example.test"),
        "other_operator": operator(companies["other"], "other-operator@example.test"),
        "independent": independent_user("independent@example.test"),
        "other_independent": independent_user("other-independent@example.test"),
    }
    records = {
        "submitted": record(templates["own"], company=companies["own"], created_by=users["operator"], status=Status.UNDER_REVIEW),
        "draft": record(templates["own"], company=companies["own"], created_by=users["operator"], status=Status.UNSUBMITTED),
        "other_company": record(
            templates["other"], company=companies["other"], created_by=users["other_operator"], status=Status.UNDER_REVIEW
        ),
        "independent": record(templates["own"], company=None, created_by=users["independent"], status=Status.UNDER_REVIEW),
        "operator_without_company": record(templates["own"], company=None, created_by=users["operator"], status=Status.UNDER_REVIEW),
    }
    return {
        "functionality": functionality,
        "regulators": regulators,
        "templates": templates,
        "companies": companies,
        "users": users,
        "records": records,
    }


def versions_url(answer: ProcedureTemplateAnswer) -> str:
    # The dashboard opens it as a dialog; without the flag the view redirects to the dashboard.
    return reverse("selfregistration_versions", args=[answer.public_id]) + "?dialog=1"


# Applicants


def test_operator_does_not_see_another_companys_records(world):
    visible = applicant_answers(world["users"]["operator"], world["companies"]["own"])

    assert world["records"]["other_company"] not in visible


def test_operator_acting_for_a_company_does_not_see_their_records_filed_without_one(world):
    visible = applicant_answers(world["users"]["operator"], world["companies"]["own"])

    assert world["records"]["operator_without_company"] not in visible


def test_user_without_a_company_sees_only_the_records_they_created(world):
    visible = applicant_answers(world["users"]["other_independent"], None)

    assert world["records"]["independent"] not in visible
    assert world["records"]["submitted"] not in visible


def test_operator_cannot_open_another_companys_record(world, otp_client):
    client = otp_client(world["users"]["other_operator"])
    client.post(reverse("selfregistration_confirm_company"), {"company_choice": "current"})

    assert client.get(versions_url(world["records"]["submitted"])).status_code == 404


def test_operator_must_confirm_the_company_before_opening_its_record(world, otp_client):
    client = otp_client(world["users"]["operator"])

    assert client.get(versions_url(world["records"]["submitted"])).status_code == 404


def test_user_without_a_company_cannot_open_another_users_record(world, otp_client):
    client = otp_client(world["users"]["other_independent"])

    assert client.get(versions_url(world["records"]["independent"])).status_code == 404


def test_user_without_a_company_opens_their_own_record(world, otp_client):
    client = otp_client(world["users"]["independent"])

    assert client.get(versions_url(world["records"]["independent"])).status_code == 200


def test_regulator_cannot_fill_a_procedure(world, otp_client):
    client = otp_client(world["users"]["reader"])

    assert client.get(reverse("selfregistration_new_procedure")).status_code == 404


# Reviewers


def test_reviewer_does_not_see_drafts(world):
    assert world["records"]["draft"] not in regulator_submissions(world["users"]["reviewer"])


def test_reviewer_does_not_see_another_regulators_records(world):
    assert world["records"]["other_company"] not in regulator_submissions(world["users"]["reviewer"])


def test_regulator_user_who_is_not_an_administrator_sees_every_submission_of_the_regulator(world):
    reader = world["users"]["reader"]
    sector = Sector()
    sector.set_current_language("en")
    sector.name = "Energy"
    sector.save()
    # Self-registration does not narrow a regulator user's procedures to their sectors.
    reader.regulatoruser_set.get().sectors.add(sector)

    assert set(regulator_submissions(reader)) == set(regulator_submissions(world["users"]["reviewer"]))
    assert world["records"]["submitted"] in regulator_submissions(reader)


def test_reviewer_of_a_regulator_without_the_module_reviews_nothing(world):
    world["regulators"]["own"].functionalities.remove(world["functionality"])

    assert not regulator_submissions(world["users"]["reviewer"]).exists()


def test_reviewer_cannot_open_another_regulators_record(world, otp_client):
    client = otp_client(world["users"]["other_reviewer"])

    assert client.get(versions_url(world["records"]["submitted"])).status_code == 404


# Register readers


def test_register_hides_unpublished_templates(world):
    assert world["templates"]["draft"] not in register_templates(world["users"]["reader"])


def test_register_hides_another_regulators_templates(world):
    assert world["templates"]["other"] not in register_templates(world["users"]["reader"])


def test_operator_is_not_a_register_reader(world, otp_client):
    client = otp_client(world["users"]["operator"])

    assert client.get(reverse("selfregistration_register_data")).status_code == 404


@pytest.mark.parametrize("role", ["reviewer", "reader"])
def test_switched_off_module_closes_review_and_register(world, otp_client, role):
    world["functionality"].is_active = False
    world["functionality"].save(update_fields=["is_active"])
    client = otp_client(world["users"][role])

    assert client.get(reverse("selfregistration")).status_code == 404
    assert client.get(reverse("selfregistration_register_data")).status_code == 404


@pytest.mark.parametrize("route", ["selfregistration_pdf", "selfregistration_version_pdf"])
@pytest.mark.parametrize("role,record_key", [("other_reviewer", "submitted"), ("other_independent", "independent"), ("operator", "draft")])
def test_pdf_refuses_foreign_records_and_unsubmitted_procedures(world, otp_client, route, role, record_key):
    client = otp_client(world["users"][role])
    if role == "operator":
        client.post(reverse("selfregistration_confirm_company"), {"company_choice": "current"})
    assert client.post(reverse(route, args=[world["records"][record_key].public_id])).status_code == 404
