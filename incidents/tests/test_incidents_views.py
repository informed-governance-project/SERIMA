from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from conftest import (
    list_admin_add_urls,
    list_url_freetext_filter,
    test_get_with_otp,
)
from governanceplatform.helpers import user_in_group
from governanceplatform.models import CompanyUser, Regulation, RegulatorUser
from governanceplatform.settings import TIME_ZONE
from incidents.access_control import (
    can_access_incident,
    can_create_incident_report,
    can_edit_incident_report,
)
from incidents.globals import CONNECTOR_LOG_ROLE, TRANSMIT_ACTION
from incidents.models import Incident, IncidentWorkflow, LogReportRead, ReportTimeline, SectorRegulation, SectorRegulationWorkflow


@pytest.mark.django_db
def test_incident_user_access_without_2FA(client, populate_incident_db):
    """
    Verify if the incident main pages are not accessible without 2FA
    """
    users = populate_incident_db["users"]

    for user in users:
        client.force_login(user)
        # The API authenticates by bearer key only, never by session, so its routes are covered by test_api.py
        url_list = [url for url in list_url_freetext_filter("incidents", "admin") if not url.startswith("api/")]
        for url in url_list:
            response = client.get("/" + url)
            assert response.status_code in (
                302,
                403,
            ), f"User {user.email} should not access to the admin without 2FA"


@pytest.mark.django_db
def test_incidents_admin_roles_addition_rights(otp_client, populate_incident_db):
    """
    Test the rights of each groups on the model of incidents
    """
    users = populate_incident_db["users"]
    regulator_admin_rights = [
        "email",
        "impact",
        "sectorregulation",
        "workflow",
        "question",
        "predefinedanswer",
        "sectorregulationworkflowemail",
    ]
    authorized_users = [u for u in users if user_in_group(u, "RegulatorAdmin")]
    # PlatformAdmin is not eligible for incident notification, so its admin is not found rather than forbidden
    module_unaccess_users = [u for u in users if user_in_group(u, "PlatformAdmin")]
    for u in list_admin_add_urls("incidents"):
        if any(model in u for model in regulator_admin_rights):
            url = "/" + u
            test_get_with_otp(otp_client, users, authorized_users, module_unaccess_users, url)


@pytest.mark.django_db
def test_pdf_download_of_operator_incident(otp_client, populate_incident_db):
    """
    Test if the PDF download is accessible to the right users
    """
    users = populate_incident_db["users"]
    incidents = populate_incident_db["incidents"]
    # operator admin
    authorized_users = [
        u
        for u in users
        if u.email == "opadmin@com1.lu"
        or u.email == "obsadm@cert1.lu"  # regulation rules without sectors
        or u.email == "opuser@com1.lu"
        or u.email == "regadmin@reg1.lu"
    ]
    # asectorial workflow
    incident = next((u for u in incidents if u.incident_id == "XXXX-SSS-SSS-0001-2005"), None)
    url = "/incidents/download-pdf/" + str(incident.public_id)
    assert_pdf_request_access(otp_client, users, authorized_users, url)

    # Add a sector to test RegUser see the incident
    sectors = populate_incident_db["sectors"]
    sector = next((u for u in sectors if u.acronym == "ELEC"), None)
    if sector:
        incident.affected_sectors.add(sector)
        incident.save()
        regulator_user = next((u for u in users if u.email == "reguser@reg1.lu"), None)
        ru = RegulatorUser.objects.get(user=regulator_user, regulator=regulator_user.regulators.first())
        if ru:
            url = "/incidents/download-pdf/" + str(incident.public_id)
            authorized_users.append(regulator_user)
            ru.sectors.add(sector)
            assert_pdf_request_access(otp_client, users, authorized_users, url)


def assert_pdf_request_access(otp_client, users, authorized_users, url):
    for user in users:
        client = otp_client(user)
        with patch("incidents.views.generate_incident_pdf_task.delay") as delay:
            delay.return_value.id = str(uuid4())
            response = client.post(url)
        if user in authorized_users:
            assert response.status_code == 200, user.email
            delay.assert_called_once()
        else:
            assert response.status_code in (302, 403), user.email
            delay.assert_not_called()


@pytest.mark.django_db
def test_can_access_incident_function(populate_incident_db):
    """
    Test the can_access_incident function
    """
    users = populate_incident_db["users"]
    incidents = populate_incident_db["incidents"]
    # operator admin
    authorized_users = [
        u
        for u in users
        if u.email == "opadmin@com1.lu"
        or u.email == "obsadm@cert1.lu"  # regulation rules without sectors
        or u.email == "opuser@com1.lu"
        or u.email == "regadmin@reg1.lu"
    ]
    # asectorial workflow
    incident_operator = next((u for u in incidents if u.incident_id == "XXXX-SSS-SSS-0001-2005"), None)
    incident_regulator = next((u for u in incidents if u.incident_id == "RRR-SSS-SSS-0001-2005"), None)

    for u in users:
        company = None
        if u.companies.first() is not None:
            company = u.companies.first().id
        if u in authorized_users:
            assert can_access_incident(u, incident_operator, company) is True
        else:
            assert can_access_incident(u, incident_operator, company) is False

    # Add a sector to test RegUser see the incident
    sectors = populate_incident_db["sectors"]
    sector = next((u for u in sectors if u.acronym == "ELEC"), None)
    regulator_user = next((u for u in users if u.email == "reguser@reg1.lu"), None)

    if sector:
        incident_operator.affected_sectors.add(sector)
        incident_operator.save()
        ru = RegulatorUser.objects.get(user=regulator_user, regulator=regulator_user.regulators.first())
        if ru:
            authorized_users.append(regulator_user)
            ru.sectors.add(sector)
            for u in users:
                company = None
                if u.companies.first() is not None:
                    company = u.companies.first().id
                if u in authorized_users:
                    assert can_access_incident(u, incident_operator, company) is True
                else:
                    assert can_access_incident(u, incident_operator, company) is False

    # emulate an incident submitted by a RegulatorUser
    authorized_users = [
        u
        for u in users
        if u.email == "obsadm@cert1.lu"  # regulation rules without sectors
        or u.email == "reguser@reg1.lu"
        or u.email == "regadmin@reg1.lu"
    ]
    for u in users:
        if u in authorized_users:
            assert can_access_incident(u, incident_regulator, None) is True
        else:
            assert can_access_incident(u, incident_regulator, None) is False


@pytest.mark.django_db()
def test_can_create_incident_report_function(populate_incident_db):
    """
    Test the can_create_incident_report function
    """
    users = populate_incident_db["users"]
    incidents = populate_incident_db["incidents"]
    incident_operator = next((u for u in incidents if u.incident_id == "XXXX-SSS-SSS-0001-2005"), None)
    incident_regulator = next((u for u in incidents if u.incident_id == "RRR-SSS-SSS-0001-2005"), None)
    # operator admin
    authorized_users = [u for u in users if u.email == "opadmin@com1.lu" or u.email == "opuser@com1.lu"]
    # operator incident
    for u in users:
        company = None
        if u.companies.first() is not None:
            company = u.companies.first().id
        if u in authorized_users:
            assert can_create_incident_report(u, incident_operator, company) is True
        else:
            assert can_create_incident_report(u, incident_operator, company) is False

    # emulate an incident submitted by a RegulatorUser
    authorized_users = [u for u in users if u.email == "reguser@reg1.lu" or u.email == "regadmin@reg1.lu"]
    for u in users:
        if u in authorized_users:
            assert can_create_incident_report(u, incident_regulator, None) is True
        else:
            assert can_create_incident_report(u, incident_regulator, None) is False


@pytest.mark.django_db()
def test_can_edit_incident_report_function(populate_incident_db):
    """
    Test the can_edit_incident_report function
    """
    users = populate_incident_db["users"]
    incidents = populate_incident_db["incidents"]
    incident_operator = next((u for u in incidents if u.incident_id == "XXXX-SSS-SSS-0001-2005"), None)
    incident_regulator = next((u for u in incidents if u.incident_id == "RRR-SSS-SSS-0001-2005"), None)
    if incident_operator:
        authorized_users = [
            u for u in users if u.email == "opadmin@com1.lu" or u.email == "opuser@com1.lu" or u.email == "regadmin@reg1.lu"
        ]
        for u in users:
            company_id = None
            if u.companies.first() is not None:
                company_id = u.companies.first().id
            if u in authorized_users:
                assert can_edit_incident_report(u, incident_operator, company_id) is True
            else:
                assert can_edit_incident_report(u, incident_operator, company_id) is False
    if incident_regulator:
        authorized_users = [u for u in users if u.email == "reguser@reg1.lu" or u.email == "regadmin@reg1.lu"]
        for u in users:
            if u in authorized_users:
                assert can_edit_incident_report(u, incident_regulator, None) is True
            else:
                assert can_edit_incident_report(u, incident_regulator, None) is False


def test_company_user_company_stays_non_nullable():
    """
    can_access_incident only stays safe for a null company_id because CompanyUser.company
    can never be NULL: `filter(company__id=None)` therefore matches no row. Making the
    field nullable would turn that lookup into a way to match unrelated memberships.
    """
    assert CompanyUser._meta.get_field("company").null is False


@pytest.mark.django_db()
def test_operator_cannot_access_incident_whose_company_was_deleted(populate_incident_db):
    """
    Incident.company is SET_NULL, so deleting a Company leaves company-less incidents.
    An operator with no company selected in session must not reach one of them.
    """
    users = populate_incident_db["users"]
    incidents = populate_incident_db["incidents"]
    operator = next(u for u in users if u.email == "opadmin@com1.lu")
    incident = next(i for i in incidents if i.incident_id == "XXXX-SSS-SSS-0001-2005")

    incident.company = None
    incident.save()

    assert can_access_incident(operator, incident, None) is False


@pytest.mark.django_db()
def test_access_check_skips_company_lookups_when_no_company_selected(populate_incident_db):
    """
    With no company in session the operator branch cannot apply, so it must short-circuit
    before querying. Without that guard the company lookups run as `IS NULL` comparisons.
    """
    users = populate_incident_db["users"]
    incidents = populate_incident_db["incidents"]
    operator = next(u for u in users if u.email == "opadmin@com1.lu")
    incident = next(i for i in incidents if i.incident_id == "XXXX-SSS-SSS-0001-2005")

    with CaptureQueriesContext(connection) as context:
        can_access_incident(operator, incident, None)

    company_queries = [query for query in context.captured_queries if "governanceplatform_companyuser" in query["sql"]]
    assert company_queries == []


@pytest.mark.django_db
def test_access_to_incident_log(otp_client, populate_incident_db):
    """
    Test access to the log of the incident (user view)
    """
    users = populate_incident_db["users"]
    incidents = populate_incident_db["incidents"]
    # operator admin
    authorized_users = [
        u
        for u in users
        if u.email == "opadmin@com1.lu"
        or u.email == "obsadm@cert1.lu"  # regulation rules without sectors
        or u.email == "opuser@com1.lu"
        or u.email == "regadmin@reg1.lu"
    ]
    # operator incident
    incident = next((u for u in incidents if u.incident_id == "XXXX-SSS-SSS-0001-2005"), None)
    url = "/incidents/access_log/" + str(incident.public_id)
    test_get_with_otp(otp_client, users, authorized_users, [], url)

    authorized_users = [
        u
        for u in users
        if u.email == "obsadm@cert1.lu"  # regulation rules without sectors
        or u.email == "reguser@reg1.lu"
        or u.email == "regadmin@reg1.lu"
    ]
    # regulator incident
    incident = next((u for u in incidents if u.incident_id == "RRR-SSS-SSS-0001-2005"), None)
    url = "/incidents/access_log/" + str(incident.public_id)
    test_get_with_otp(otp_client, users, authorized_users, [], url)


@pytest.mark.django_db
def test_incident_log_hides_deleted_regulator_user_from_operator(otp_client, populate_incident_db):
    users = populate_incident_db["users"]
    operator = next(u for u in users if u.email == "opadmin@com1.lu")
    regulator_user = next(u for u in users if u.email == "reguser@reg1.lu")
    incident = next(i for i in populate_incident_db["incidents"] if i.incident_id == "XXXX-SSS-SSS-0001-2005")
    log = LogReportRead.objects.create(user=regulator_user, incident=incident, action="READ", role="RegulatorUser")
    regulator_user.delete()

    response = otp_client(operator).get(reverse("access_log", args=[incident.public_id]))

    assert log not in response.context["log"]


@pytest.mark.django_db
def test_incident_log_shows_deleted_user_name(otp_client, populate_incident_db):
    users = populate_incident_db["users"]
    operator = next(u for u in users if u.email == "opadmin@com1.lu")
    operator_user = next(u for u in users if u.email == "opuser@com1.lu")
    incident = next(i for i in populate_incident_db["incidents"] if i.incident_id == "XXXX-SSS-SSS-0001-2005")
    log = LogReportRead.objects.create(user=operator_user, incident=incident, action="READ", role="OperatorUser")
    operator_user.delete()

    response = otp_client(operator).get(reverse("access_log", args=[incident.public_id]))

    assert log.user_full_name
    assert log.user_full_name in response.content.decode()


def _connector_transmit_entry(incident):
    return LogReportRead.objects.bulk_create(
        [
            LogReportRead(
                incident=incident,
                action=TRANSMIT_ACTION,
                role=CONNECTOR_LOG_ROLE,
                user_full_name="CERT webhook",
                entity_name="CERT1",
            )
        ]
    )[0]


@pytest.mark.django_db
def test_incident_log_hides_connector_transmission_from_operator(otp_client, populate_incident_db):
    operator = next(u for u in populate_incident_db["users"] if u.email == "opadmin@com1.lu")
    incident = next(i for i in populate_incident_db["incidents"] if i.incident_id == "XXXX-SSS-SSS-0001-2005")
    entry = _connector_transmit_entry(incident)

    response = otp_client(operator).get(reverse("access_log", args=[incident.public_id]))

    assert entry not in response.context["log"]


@pytest.mark.django_db
def test_incident_log_shows_connector_transmission_to_observer(otp_client, populate_incident_db):
    observer = next(u for u in populate_incident_db["users"] if u.email == "obsadm@cert1.lu")
    incident = next(i for i in populate_incident_db["incidents"] if i.incident_id == "XXXX-SSS-SSS-0001-2005")
    entry = _connector_transmit_entry(incident)

    response = otp_client(observer).get(reverse("access_log", args=[incident.public_id]))

    assert entry in response.context["log"]


@pytest.mark.django_db
def test_export_incidents_reports_list_every_sector_regulation(otp_client, populate_incident_db):
    """
    A report shared by several sector regulations must be selectable under each of them
    """
    users = populate_incident_db["users"]
    regulator_admin = next(u for u in users if u.email == "regadmin@reg1.lu")
    regulator = regulator_admin.regulators.first()
    RegulatorUser.objects.filter(user=regulator_admin, regulator=regulator).update(
        is_regulator_administrator=True,
        can_export_incidents=True,
    )

    sector_regulations = populate_incident_db["incidents_workflows"]
    own_sector_regulation = next(sr for sr in sector_regulations if sr.regulator == regulator)
    shared_report = own_sector_regulation.workflows.first()

    # Fixtures insert explicit primary keys, so the id sequence cannot be relied on here
    other_sector_regulation = SectorRegulation.objects.create(
        id=100,
        regulation=own_sector_regulation.regulation,
        regulator=regulator,
    )
    other_sector_regulation.set_current_language("en")
    other_sector_regulation.name = "second asectorial workflow"
    other_sector_regulation.save()
    SectorRegulationWorkflow.objects.create(
        sector_regulation=other_sector_regulation,
        workflow=shared_report,
        position=1,
    )
    # Owned by another regulator, so its id must stay out of the exposed list
    foreign_sector_regulation = next(sr for sr in sector_regulations if sr.regulator != regulator)
    SectorRegulationWorkflow.objects.create(
        sector_regulation=foreign_sector_regulation,
        workflow=shared_report,
        position=3,
    )

    response = otp_client(regulator_admin).get("/incidents/export_incidents")

    assert response.status_code == 200
    reports_by_sectorregulation = response.context["reports_by_sectorregulation"]
    assert shared_report.pk in reports_by_sectorregulation[str(own_sector_regulation.pk)]
    assert shared_report.pk in reports_by_sectorregulation[str(other_sector_regulation.pk)]
    assert str(foreign_sector_regulation.pk) not in reports_by_sectorregulation


def start_declaration(otp_client, populate_incident_db):
    """Log in an operator, fill the contact step, and return a function posting a wizard step"""
    # the fixture leaves REG2 unlinked, so the sectorial "NIS workflow" would not be selectable
    Regulation.objects.get(id=1).regulators.add(2)
    user = next(u for u in populate_incident_db["users"] if u.email == "opadmin@com1.lu")
    client = otp_client(user)
    url = reverse("declaration")

    def post(current_step, goto_step, data):
        return client.post(url, {"form_wizard_view-current_step": current_step, "wizard_goto_step": goto_step, **data})

    client.get(url)
    contact = {
        f"0-{field}": "Test"
        for field in ("company_name", "contact_lastname", "contact_firstname", "technical_lastname", "technical_firstname")
    }
    contact |= {"0-contact_email": "a@a.lu", "0-contact_telephone": "1", "0-technical_email": "a@a.lu", "0-technical_telephone": "1"}
    post("0", "1", contact)
    post("1", "2", {"1-regulations": ["1", "2"]})
    return post


@pytest.mark.django_db
def test_declaration_wizard_skips_sector_step_after_switching_to_asectorial_workflow(otp_client, populate_incident_db):
    """
    Going back to the regulators step and dropping the sectorial workflow must not leave the wizard on the sectors step
    """
    post = start_declaration(otp_client, populate_incident_db)
    response = post("2", "3", {"2-regulators": ["1", "2"]})
    assert response.context["wizard"]["steps"].current == "3"

    post("3", "2", {})
    existing_ids = list(Incident.objects.values_list("id", flat=True))
    response = post("2", "3", {"2-regulators": ["1"]})

    assert response.status_code == 302
    assert Incident.objects.exclude(id__in=existing_ids).get().sector_regulation_id == 1


@pytest.mark.django_db
def test_declaration_wizard_shows_sector_step_after_switching_to_sectorial_workflow(otp_client, populate_incident_db):
    """
    Going back to the regulators step and adding a sectorial workflow must not skip the sectors step,
    although the Next button of the page still points at the detection date step
    """
    SectorRegulation.objects.filter(id=1).update(is_detection_date_needed=True)
    post = start_declaration(otp_client, populate_incident_db)
    response = post("2", "4", {"2-regulators": ["1"]})
    assert response.context["wizard"]["steps"].current == "4"

    post("4", "2", {})
    response = post("2", "4", {"2-regulators": ["1", "2"]})

    assert response.context["wizard"]["steps"].current == "3"


@pytest.mark.django_db
def test_declaration_wizard_detection_date_step_defaults_to_platform_timezone_when_revisited(otp_client, populate_incident_db):
    """
    Leaving the detection date step without a date must not blank its time zone when the step is shown again
    """
    SectorRegulation.objects.filter(id=1).update(is_detection_date_needed=True)
    post = start_declaration(otp_client, populate_incident_db)
    post("2", "4", {"2-regulators": ["1"]})
    post("4", "2", {"4-incident_timezone": "Europe/Paris"})

    response = post("2", "4", {"2-regulators": ["1"]})

    form = response.context["wizard"]["form"]
    assert response.context["wizard"]["steps"].current == "4"
    assert form["incident_timezone"].value() == TIME_ZONE


@pytest.mark.django_db
def test_regulator_edits_report_with_incident_id_but_no_workflow_id(otp_client, populate_incident_db):
    """
    A regulator opening a report by incident_workflow_id must reach the editor even when incident_id is also in the URL
    """
    users = populate_incident_db["users"]
    regulator_admin = next(u for u in users if u.email == "regadmin@reg1.lu")
    incident = next(i for i in populate_incident_db["incidents"] if i.incident_id == "RRR-SSS-SSS-0001-2005")
    incident_workflow = IncidentWorkflow.objects.create(
        incident=incident, workflow=populate_incident_db["incidents_reports"][0], report_timeline=ReportTimeline.objects.create()
    )

    response = otp_client(regulator_admin).get(
        reverse("edit_workflow"), {"incident_id": incident.public_id, "incident_workflow_id": incident_workflow.public_id}
    )

    assert response.status_code == 200


def submit_regulator_review(otp_client, populate_incident_db, review_data, existing_comment=None, existing_review_status="DELIV"):
    """Walk a regulator through the review of an operator report and submit the last step with review_data"""
    users = populate_incident_db["users"]
    regulator_admin = next(u for u in users if u.email == "regadmin@reg1.lu")
    incident = next(i for i in populate_incident_db["incidents"] if i.incident_id == "XXXX-SSS-SSS-0001-2005")
    incident_workflow = IncidentWorkflow.objects.create(
        incident=incident,
        workflow=populate_incident_db["incidents_reports"][0],
        report_timeline=ReportTimeline.objects.create(),
        comment=existing_comment,
        review_status=existing_review_status,
    )
    client = otp_client(regulator_admin)
    url = f"{reverse('edit_workflow')}?incident_workflow_id={incident_workflow.public_id}"
    response = client.get(url)
    steps = response.context["wizard"]["steps"]
    for step in range(steps.count - 1):
        client.post(url, {"workflow_wizard_view-current_step": str(step)})
    last = str(steps.count - 1)
    response = client.post(url, {"workflow_wizard_view-current_step": last, **{f"{last}-{k}": v for k, v in review_data.items()}})
    assert response.status_code == 302
    return LogReportRead.objects.filter(incident_report=incident_workflow, user=regulator_admin)


@pytest.mark.django_db
def test_regulator_review_without_comment_logs_no_comment(otp_client, populate_incident_db):
    log = submit_regulator_review(otp_client, populate_incident_db, {"review_status": "PASS", "comment": ""})

    assert not log.filter(action="COMMENT").exists()


@pytest.mark.django_db
def test_regulator_review_with_comment_logs_comment(otp_client, populate_incident_db):
    log = submit_regulator_review(otp_client, populate_incident_db, {"review_status": "PASS", "comment": "<p>Missing impact</p>"})

    assert log.filter(action="COMMENT").exists()


@pytest.mark.django_db
def test_regulator_review_with_emptied_editor_logs_no_comment(otp_client, populate_incident_db):
    """Text typed then deleted leaves markup behind in the editor, which is not a comment"""
    log = submit_regulator_review(otp_client, populate_incident_db, {"review_status": "PASS", "comment": "<p><br></p>"})

    assert not log.filter(action="COMMENT").exists()


@pytest.mark.django_db
def test_regulator_review_keeping_existing_comment_logs_no_comment(otp_client, populate_incident_db):
    comment = "<p>Missing impact</p>"
    log = submit_regulator_review(otp_client, populate_incident_db, {"review_status": "FAIL", "comment": comment}, existing_comment=comment)

    assert not log.filter(action="COMMENT").exists()


@pytest.mark.django_db
def test_regulator_review_deleting_comment_logs_comment(otp_client, populate_incident_db):
    log = submit_regulator_review(
        otp_client, populate_incident_db, {"review_status": "PASS", "comment": ""}, existing_comment="<p>Missing impact</p>"
    )

    assert log.filter(action="COMMENT").exists()


@pytest.mark.django_db
def test_regulator_review_changing_status_logs_review_status(otp_client, populate_incident_db):
    log = submit_regulator_review(otp_client, populate_incident_db, {"review_status": "PASS", "comment": ""})

    assert list(log.filter(action__startswith="REVIEW STATUS").values_list("action", flat=True)) == ["REVIEW STATUS: Passed"]


@pytest.mark.django_db
def test_regulator_review_keeping_status_logs_no_review_status(otp_client, populate_incident_db):
    log = submit_regulator_review(
        otp_client, populate_incident_db, {"review_status": "PASS", "comment": "<p>Missing impact</p>"}, existing_review_status="PASS"
    )

    assert not log.filter(action__startswith="REVIEW STATUS").exists()
