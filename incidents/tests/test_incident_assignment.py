"""The notifier assigns each incident notified without an operator, instead of the first operator inheriting it (#924)."""

import importlib
import json

import pytest
from django.apps import apps
from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import translation

from governanceplatform.connectors.payload import _build_incident_payload
from governanceplatform.helpers import user_in_group
from governanceplatform.models import Company, CompanyUser, Regulation, RegulatorUser, Sector, User
from incidents.access_control import (
    assignable_incident_ids,
    can_access_incident,
    can_assign_incident,
    can_create_incident_report,
    can_edit_incident_report,
)
from incidents.models import Incident, LogReportRead


def get_user(email):
    return User.objects.get(email=email)


def logged_in(otp_client, user, company=None):
    client = otp_client(user)
    if company:
        session = client.session
        session["company_in_use"] = company.id
        session.save()
    return client


def notify_unassigned(notifier, populate_incident_db, declared_name="Declared Entity"):
    return Incident.objects.create(
        contact_user=notifier,
        company_name=declared_name,
        is_awaiting_assignment=True,
        sector_regulation=populate_incident_db["incidents_workflows"][0],
    )


def dashboard_incidents(client):
    return list(client.get(reverse("incidents")).context["incidents"].object_list)


def attach(user, company):
    """Approval by the operator administrator, which turns an IncidentUser into an OperatorUser."""
    link, _ = CompanyUser.objects.get_or_create(user=user, company=company)
    link.approved = True
    link.save()
    return link


def assign(client, incident, company):
    return client.post(reverse("assign_incident", args=[incident.public_id]), {"company": company.id})


@pytest.fixture
def com1():
    return Company.objects.get(identifier="COM1")


@pytest.fixture
def com2():
    return Company.objects.get(identifier="COM2")


# --- attachment ---------------------------------------------------------------------------------


@pytest.mark.django_db
def test_attachment_leaves_the_notified_incidents_with_their_notifier(populate_incident_db, com1):
    notifier = get_user("iu1@iu.lu")
    incident = notify_unassigned(notifier, populate_incident_db)

    attach(notifier, com1)

    incident.refresh_from_db()
    assert incident.company is None
    assert incident.is_awaiting_assignment
    assert incident.company_name == "Declared Entity"


@pytest.mark.django_db
def test_notifier_keeps_access_to_unassigned_incidents_once_attached(populate_incident_db, com1):
    notifier = get_user("iu1@iu.lu")
    incident = notify_unassigned(notifier, populate_incident_db)

    attach(notifier, com1)

    notifier.refresh_from_db()
    assert not user_in_group(notifier, "IncidentUser")
    assert can_access_incident(notifier, incident, com1.id)


@pytest.mark.django_db
def test_acceptance_each_operator_sees_only_the_incident_assigned_to_it(otp_client, populate_incident_db, com1, com2):
    """Scenario 1 of #924."""
    notifier = get_user("iu1@iu.lu")
    for_com1 = notify_unassigned(notifier, populate_incident_db, "Test Company 1")
    for_com2 = notify_unassigned(notifier, populate_incident_db, "Test Company 2")
    attach(notifier, com1)
    attach(notifier, com2)
    notifier_client = logged_in(otp_client, notifier, com1)

    assign(notifier_client, for_com1, com1)
    assign(notifier_client, for_com2, com2)

    com1_incidents = dashboard_incidents(logged_in(otp_client, get_user("opuser@com1.lu"), com1))
    com2_incidents = dashboard_incidents(logged_in(otp_client, get_user("opuser@com2.lu"), com2))
    assert for_com1 in com1_incidents and for_com2 not in com1_incidents
    assert for_com2 in com2_incidents and for_com1 not in com2_incidents


# --- notifying for another legal entity -------------------------------------------------------


def declare(otp_client, user, company, contact_overrides):
    """Run the declaration wizard to the end with the asectorial workflow of regulator 1."""
    Regulation.objects.get(id=1).regulators.add(2)
    client = logged_in(otp_client, user, company)
    url = reverse("declaration")

    def post(current_step, goto_step, data):
        return client.post(url, {"form_wizard_view-current_step": current_step, "wizard_goto_step": goto_step, **data})

    client.get(url)
    contact = {f"0-{field}": "Test" for field in ("contact_lastname", "contact_firstname", "technical_lastname", "technical_firstname")}
    contact |= {"0-contact_email": "a@a.lu", "0-contact_telephone": "1", "0-technical_email": "a@a.lu", "0-technical_telephone": "1"}
    post("0", "1", contact | contact_overrides)
    post("1", "2", {"1-regulations": ["2"]})
    existing = list(Incident.objects.values_list("id", flat=True))
    response = post("2", "3", {"2-regulators": ["1"]})
    return response, Incident.objects.exclude(id__in=existing).get()


@pytest.mark.django_db
def test_operator_user_notifies_for_the_operator_in_use_whatever_the_name_field_holds(otp_client, populate_incident_db, com1):
    _, incident = declare(otp_client, get_user("opuser@com1.lu"), com1, {"0-company_name": "Tampered"})

    assert incident.company == com1
    assert not incident.is_awaiting_assignment
    assert incident.company_name == com1.name


@pytest.mark.django_db
def test_operator_user_notifying_for_another_entity_files_the_incident_under_no_operator(otp_client, populate_incident_db, com1):
    response, incident = declare(
        otp_client,
        get_user("opuser@com1.lu"),
        com1,
        {"0-company_name": "Entity C", "0-notify_for_other_entity": "True"},
    )

    assert incident.company is None
    assert incident.is_awaiting_assignment
    assert incident.company_name == "Entity C"
    assert any("not linked to any operator" in str(m) for m in get_messages(response.wsgi_request))


@pytest.mark.django_db
def test_incident_user_declared_name_is_stored_as_typed(otp_client, populate_incident_db):
    _, incident = declare(otp_client, get_user("iu1@iu.lu"), None, {"0-company_name": "Entity C"})

    assert incident.company is None
    assert incident.company_name == "Entity C"


@pytest.mark.django_db
def test_acceptance_colleagues_do_not_see_an_incident_for_another_entity(otp_client, populate_incident_db, com1):
    """Scenario 2 of #924."""
    notifier = get_user("opuser@com1.lu")
    incident = notify_unassigned(notifier, populate_incident_db, "Entity C")

    assert incident in dashboard_incidents(logged_in(otp_client, notifier, com1))
    assert incident not in dashboard_incidents(logged_in(otp_client, get_user("opadmin@com1.lu"), com1))
    assert incident in dashboard_incidents(logged_in(otp_client, get_user("regadmin@reg1.lu")))


@pytest.mark.django_db
def test_unassigned_incidents_show_whichever_operator_is_in_use(otp_client, populate_incident_db, com2):
    notifier = get_user("opuser@com1.lu")
    attach(notifier, com2)
    incident = notify_unassigned(notifier, populate_incident_db)

    assert incident in dashboard_incidents(logged_in(otp_client, notifier, com2))


@pytest.mark.django_db
def test_dashboard_counts_the_incidents_awaiting_assignment(otp_client, populate_incident_db, com1):
    notifier = get_user("opuser@com1.lu")
    notify_unassigned(notifier, populate_incident_db)
    notify_unassigned(notifier, populate_incident_db)

    response = logged_in(otp_client, notifier, com1).get(reverse("incidents"))

    assert response.context["awaiting_assignment_count"] == 2


@pytest.mark.django_db
def test_colleague_cannot_open_an_unassigned_incident(populate_incident_db, com1):
    incident = notify_unassigned(get_user("opuser@com1.lu"), populate_incident_db)

    assert not can_access_incident(get_user("opadmin@com1.lu"), incident, com1.id)


# --- assignment by the notifier ---------------------------------------------------------------


@pytest.mark.django_db
def test_notifier_assigns_an_incident_to_an_operator_they_are_attached_to(otp_client, populate_incident_db, com1):
    notifier = get_user("opuser@com1.lu")
    incident = notify_unassigned(notifier, populate_incident_db, "Entity C")

    assign(logged_in(otp_client, notifier, com1), incident, com1)

    incident.refresh_from_db()
    assert incident.company == com1
    assert not incident.is_awaiting_assignment
    assert incident.company_name == "Entity C"


@pytest.mark.django_db
def test_assignment_is_logged_in_the_incident_history(otp_client, populate_incident_db, com1):
    notifier = get_user("opuser@com1.lu")
    incident = notify_unassigned(notifier, populate_incident_db)

    assign(logged_in(otp_client, notifier, com1), incident, com1)

    assert LogReportRead.objects.filter(incident=incident, user=notifier, action=f"ASSIGN {com1.name}").exists()


@pytest.mark.django_db
def test_notifier_cannot_assign_to_an_operator_they_are_not_attached_to(otp_client, populate_incident_db, com1, com2):
    notifier = get_user("opuser@com1.lu")
    incident = notify_unassigned(notifier, populate_incident_db)

    assign(logged_in(otp_client, notifier, com1), incident, com2)

    incident.refresh_from_db()
    assert incident.company is None


@pytest.mark.django_db
def test_pending_attachment_does_not_allow_assignment(otp_client, populate_incident_db, com1, com2):
    notifier = get_user("opuser@com1.lu")
    CompanyUser.objects.create(user=notifier, company=com2, approved=False)
    incident = notify_unassigned(notifier, populate_incident_db)

    assign(logged_in(otp_client, notifier, com1), incident, com2)

    incident.refresh_from_db()
    assert incident.company is None


@pytest.mark.django_db
def test_only_the_notifier_assigns_their_incident(otp_client, populate_incident_db, com1):
    incident = notify_unassigned(get_user("opuser@com1.lu"), populate_incident_db)

    assign(logged_in(otp_client, get_user("opadmin@com1.lu"), com1), incident, com1)

    incident.refresh_from_db()
    assert incident.company is None


@pytest.mark.django_db
def test_an_assigned_incident_cannot_be_reassigned(otp_client, populate_incident_db, com1, com2):
    notifier = get_user("opuser@com1.lu")
    attach(notifier, com2)
    incident = notify_unassigned(notifier, populate_incident_db)
    client = logged_in(otp_client, notifier, com1)
    assign(client, incident, com1)

    assign(client, incident, com2)

    incident.refresh_from_db()
    assert incident.company == com1


@pytest.mark.django_db
def test_a_regulator_incident_is_not_awaiting_assignment(populate_incident_db):
    regulator_incident = next(i for i in populate_incident_db["incidents"] if i.regulator_id)

    assert not regulator_incident.is_awaiting_assignment
    assert not can_assign_incident(regulator_incident.contact_user, regulator_incident)


# --- regulator side -----------------------------------------------------------------------------


@pytest.mark.django_db
def test_regulator_admin_assigns_at_the_operators_request(otp_client, populate_incident_db, com1):
    regulator_admin = get_user("regadmin@reg1.lu")
    incident = notify_unassigned(get_user("opuser@com1.lu"), populate_incident_db)

    assign(logged_in(otp_client, regulator_admin), incident, com1)

    incident.refresh_from_db()
    assert incident.company == com1
    assert LogReportRead.objects.filter(incident=incident, user=regulator_admin, action=f"ASSIGN {com1.name}").exists()


@pytest.mark.django_db
def test_regulator_admin_assigns_to_an_operator_the_notifier_is_not_a_member_of(otp_client, populate_incident_db, com2):
    """The operator concerned may not count the notifier among its users."""
    incident = notify_unassigned(get_user("iu1@iu.lu"), populate_incident_db)

    assign(logged_in(otp_client, get_user("regadmin@reg1.lu")), incident, com2)

    incident.refresh_from_db()
    assert incident.company == com2


@pytest.mark.django_db
def test_an_incident_user_keeps_access_once_the_regulator_assigns_elsewhere(otp_client, populate_incident_db, com2):
    notifier = get_user("iu1@iu.lu")
    incident = notify_unassigned(notifier, populate_incident_db)

    assign(logged_in(otp_client, get_user("regadmin@reg1.lu")), incident, com2)

    incident.refresh_from_db()
    assert can_access_incident(notifier, incident, None)


@pytest.mark.django_db
def test_an_operator_user_loses_access_once_the_regulator_assigns_to_another_operator(otp_client, populate_incident_db, com1, com2):
    notifier = get_user("opuser@com1.lu")
    incident = notify_unassigned(notifier, populate_incident_db)

    assign(logged_in(otp_client, get_user("regadmin@reg1.lu")), incident, com2)

    incident.refresh_from_db()
    assert not can_access_incident(notifier, incident, com1.id)


@pytest.mark.django_db
def test_regulator_admin_is_offered_every_operator_with_the_notifiers_first(otp_client, populate_incident_db, com1, com2):
    incident = notify_unassigned(get_user("opuser@com1.lu"), populate_incident_db)

    shown = next(i for i in dashboard_incidents(logged_in(otp_client, get_user("regadmin@reg1.lu"))) if i.pk == incident.pk)

    choices = json.loads(shown.assignable_companies)
    assert [(c["id"], c["notifier_is_member"], c["notifier_loses_access"]) for c in choices] == [
        (com1.id, True, False),
        (com2.id, False, True),
    ]


@pytest.mark.django_db
def test_regulator_admin_is_not_warned_of_access_loss_for_an_incident_user(otp_client, populate_incident_db):
    incident = notify_unassigned(get_user("iu1@iu.lu"), populate_incident_db)

    shown = next(i for i in dashboard_incidents(logged_in(otp_client, get_user("regadmin@reg1.lu"))) if i.pk == incident.pk)

    assert not any(c["notifier_loses_access"] for c in json.loads(shown.assignable_companies))


@pytest.mark.django_db
def test_notifier_is_offered_only_their_operators(otp_client, populate_incident_db, com1):
    notifier = get_user("opuser@com1.lu")
    incident = notify_unassigned(notifier, populate_incident_db)

    shown = next(i for i in dashboard_incidents(logged_in(otp_client, notifier, com1)) if i.pk == incident.pk)

    assert [c["id"] for c in json.loads(shown.assignable_companies)] == [com1.id]


@pytest.mark.django_db
def test_regulator_admin_of_another_regulator_cannot_assign(populate_incident_db):
    incident = notify_unassigned(get_user("opuser@com1.lu"), populate_incident_db)

    assert not can_assign_incident(get_user("regadmin@reg2.lu"), incident)


@pytest.mark.django_db
def test_regulator_user_cannot_assign_an_incident_outside_their_sectors(populate_incident_db):
    incident = notify_unassigned(get_user("opuser@com1.lu"), populate_incident_db)

    assert not can_assign_incident(get_user("reguser@reg1.lu"), incident)


@pytest.fixture
def gas_regulator_user(populate_incident_db, com1):
    """A regulator user of regulator 1 for the GAS sector, with an incident of that sector and COM1 in it."""
    gas = Sector.objects.get(acronym="GAS")
    user = get_user("reguser@reg1.lu")
    RegulatorUser.objects.get(user=user).sectors.set([gas])
    com1.sectors.add(gas)
    incident = notify_unassigned(get_user("iu1@iu.lu"), populate_incident_db)
    incident.affected_sectors.set([gas])
    return user, incident


@pytest.mark.django_db
def test_regulator_user_assigns_an_incident_of_their_sectors_to_an_operator_of_them(otp_client, gas_regulator_user, com1):
    user, incident = gas_regulator_user

    assign(logged_in(otp_client, user), incident, com1)

    incident.refresh_from_db()
    assert incident.company == com1


@pytest.mark.django_db
def test_regulator_user_cannot_assign_to_an_operator_outside_their_sectors(otp_client, gas_regulator_user, com2):
    user, incident = gas_regulator_user

    assign(logged_in(otp_client, user), incident, com2)

    incident.refresh_from_db()
    assert incident.company is None


@pytest.mark.django_db
def test_regulator_user_is_offered_only_the_operators_of_their_sectors(otp_client, gas_regulator_user, com1):
    user, incident = gas_regulator_user

    shown = next(i for i in dashboard_incidents(logged_in(otp_client, user)) if i.pk == incident.pk)

    assert [c["id"] for c in json.loads(shown.assignable_companies)] == [com1.id]


@pytest.mark.django_db
def test_regulator_filter_lists_only_incidents_awaiting_assignment(otp_client, populate_incident_db):
    unassigned = notify_unassigned(get_user("opuser@com1.lu"), populate_incident_db)
    regulator_admin = logged_in(otp_client, get_user("regadmin@reg1.lu"))

    shown = list(regulator_admin.get(reverse("incidents"), {"operator_assignment": "unassigned"}).context["incidents"].object_list)

    # The regulator's own incident and the operator's incident of the fixture have to stay out.
    assert shown == [unassigned]


@pytest.mark.django_db
def test_regulator_filter_lists_only_incidents_assigned_to_an_operator(otp_client, populate_incident_db):
    unassigned = notify_unassigned(get_user("opuser@com1.lu"), populate_incident_db)
    regulator_admin = logged_in(otp_client, get_user("regadmin@reg1.lu"))

    shown = list(regulator_admin.get(reverse("incidents"), {"operator_assignment": "assigned"}).context["incidents"].object_list)

    assert unassigned not in shown
    assert all(incident.company_id for incident in shown)


@pytest.mark.django_db
def test_regulator_dashboard_highlights_an_unassigned_incident_with_its_declared_name(otp_client, populate_incident_db):
    notify_unassigned(get_user("opuser@com1.lu"), populate_incident_db, "Entity C")

    body = logged_in(otp_client, get_user("regadmin@reg1.lu")).get(reverse("incidents")).content.decode()

    assert "awaiting-assignment" in body
    assert "Entity C" in body


# --- incidents of a deleted operator ------------------------------------------------------------


@pytest.mark.django_db
def test_incident_of_a_deleted_operator_cannot_be_reclaimed_by_its_notifier(populate_incident_db, com2):
    """Deleting a company leaves its incidents without one, but they were never awaiting assignment (#853)."""
    incident = next(i for i in populate_incident_db["incidents"] if i.incident_id == "XXXX-SSS-SSS-0001-2005")
    notifier = incident.contact_user
    attach(notifier, com2)
    incident.company = None
    incident.save()

    assert not can_access_incident(notifier, incident, com2.id)
    assert not can_assign_incident(notifier, incident)


@pytest.mark.django_db
def test_migration_flags_only_the_incidents_of_notifiers_attached_to_no_operator(populate_incident_db):
    migration = importlib.import_module("incidents.migrations.0079_incident_is_awaiting_assignment")
    workflow = populate_incident_db["incidents_workflows"][0]
    of_incident_user = Incident.objects.create(contact_user=get_user("iu1@iu.lu"), company_name="Entity C", sector_regulation=workflow)
    of_deleted_operator = Incident.objects.create(contact_user=get_user("opuser@com1.lu"), company_name="Gone", sector_regulation=workflow)

    migration.flag_incidents_awaiting_assignment(apps, None)

    of_incident_user.refresh_from_db()
    of_deleted_operator.refresh_from_db()
    assert of_incident_user.is_awaiting_assignment
    assert not of_deleted_operator.is_awaiting_assignment
    assert not Incident.objects.filter(regulator__isnull=False, is_awaiting_assignment=True).exists()


# --- "(Not verified)" -----------------------------------------------------------------------------


@pytest.mark.django_db
def test_an_unassigned_incident_is_marked_not_verified_in_the_readers_language(populate_incident_db):
    incident = notify_unassigned(get_user("iu1@iu.lu"), populate_incident_db, "Entity C")

    with translation.override("fr"):
        assert str(incident.legal_entity_name) == "Entity C (Non vérifié)"
    assert str(incident.legal_entity_name) == "Entity C (Not verified)"


@pytest.mark.django_db
def test_an_assigned_incident_is_no_longer_marked_not_verified(otp_client, populate_incident_db, com1):
    notifier = get_user("opuser@com1.lu")
    incident = notify_unassigned(notifier, populate_incident_db, "Entity C")

    assign(logged_in(otp_client, notifier, com1), incident, com1)

    incident.refresh_from_db()
    assert str(incident.legal_entity_name) == "Entity C"


@pytest.mark.django_db
def test_connector_payload_marks_an_unassigned_incident_not_verified(populate_incident_db):
    incident = notify_unassigned(get_user("iu1@iu.lu"), populate_incident_db, "Entity C")

    assert _build_incident_payload(incident)["incident"]["company_name"] == "Entity C (Not verified)"


@pytest.mark.django_db
def test_migration_strips_the_stored_mark_in_any_language(populate_incident_db):
    migration = importlib.import_module("incidents.migrations.0080_incident_company_name_without_not_verified")
    workflow = populate_incident_db["incidents_workflows"][0]
    marked_fr = Incident.objects.create(company_name="Entité C (Non vérifié)", sector_regulation=workflow)
    marked_de = Incident.objects.create(company_name="Firma D (Nicht verifiziert)", sector_regulation=workflow)
    bracketed = Incident.objects.create(company_name="Acme (Luxembourg)", sector_regulation=workflow)

    migration.strip_not_verified(apps, None)

    names = set(Incident.objects.filter(pk__in=[marked_fr.pk, marked_de.pk, bracketed.pk]).values_list("company_name", flat=True))
    assert names == {"Entité C", "Firma D", "Acme (Luxembourg)"}


@pytest.mark.django_db
def test_connector_payload_marks_not_verified_in_english_whatever_the_locale(populate_incident_db):
    incident = notify_unassigned(get_user("iu1@iu.lu"), populate_incident_db, "Entity C")

    with translation.override("fr"):
        assert _build_incident_payload(incident)["incident"]["company_name"] == "Entity C (Not verified)"


# --- review fixes ---------------------------------------------------------------------------------


@pytest.fixture
def reassigned_by_regulator(otp_client, populate_incident_db, com2):
    """An operator user of COM1 notified an incident that a regulator then assigned to COM2."""
    notifier = get_user("opuser@com1.lu")
    incident = notify_unassigned(notifier, populate_incident_db)
    assign(logged_in(otp_client, get_user("regadmin@reg1.lu")), incident, com2)
    incident.refresh_from_db()
    return notifier, incident


@pytest.mark.django_db
def test_former_notifier_cannot_file_a_report_once_assigned_to_another_operator(reassigned_by_regulator, com1):
    notifier, incident = reassigned_by_regulator

    assert not can_create_incident_report(notifier, incident, com1.id)


@pytest.mark.django_db
def test_former_notifier_cannot_edit_a_report_once_assigned_to_another_operator(reassigned_by_regulator, com1):
    notifier, incident = reassigned_by_regulator

    assert not can_edit_incident_report(notifier, incident, com1.id)


@pytest.mark.django_db
def test_former_notifier_cannot_delete_once_assigned_to_another_operator(otp_client, reassigned_by_regulator, com1):
    notifier, incident = reassigned_by_regulator

    logged_in(otp_client, notifier, com1).post(reverse("delete_incident", args=[incident.public_id]))

    assert Incident.objects.filter(pk=incident.pk).exists()


@pytest.mark.django_db
def test_no_access_loss_warning_once_the_notifier_account_is_gone(otp_client, populate_incident_db):
    incident = Incident.objects.create(
        company_name="Entity C", is_awaiting_assignment=True, sector_regulation=populate_incident_db["incidents_workflows"][0]
    )

    shown = next(i for i in dashboard_incidents(logged_in(otp_client, get_user("regadmin@reg1.lu"))) if i.pk == incident.pk)

    assert not any(c["notifier_loses_access"] for c in json.loads(shown.assignable_companies))


@pytest.mark.django_db
@pytest.mark.parametrize("email", ["regadmin@reg1.lu", "reguser@reg1.lu"])
def test_assignable_incidents_cost_the_same_queries_for_a_whole_page(populate_incident_db, django_assert_max_num_queries, email):
    gas = Sector.objects.get(acronym="GAS")
    user = get_user(email)
    RegulatorUser.objects.filter(user=user).first().sectors.set([gas])
    incidents = [notify_unassigned(get_user("iu1@iu.lu"), populate_incident_db) for _ in range(20)]
    for incident in incidents:
        incident.affected_sectors.set([gas])
    user = get_user(email)

    with django_assert_max_num_queries(6):
        assignable = assignable_incident_ids(user, incidents)

    assert assignable == {incident.pk for incident in incidents}
