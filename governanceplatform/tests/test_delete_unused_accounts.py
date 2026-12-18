"""
Regulators delete the operator accounts created by mistake and never used, then the operator once it has
no account and no data (#954).
"""

import pytest
from django.contrib.admin.models import DELETION, LogEntry
from django.contrib.auth.models import Group
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice

from governanceplatform.models import Company, CompanyUser, Regulation, Regulator, RegulatorUser, Sector, User
from incidents.models import Incident, SectorRegulation
from reporting.models import CompanyProject, Project
from securityobjectives.models import Standard, StandardAnswerGroup

USER_URL = "/admin/governanceplatform/user/"
COMPANY_URL = "/admin/governanceplatform/company/"


@pytest.fixture
def scope(populate_db):
    """
    The regulator user of REG1 handles Gas, the sector of COM1. The accounts of COM1, its administrator
    and an operator user, were created and never used.
    """
    gas = Sector.objects.get(acronym="GAS")
    RegulatorUser.objects.get(user__email="reguser@reg1.lu").sectors.add(gas)
    com1 = Company.objects.get(identifier="COM1")
    com1.sectors.add(gas)
    CompanyUser.objects.filter(user__email="opadmin@com1.lu", company=com1).update(is_company_administrator=True)
    return {"gas": gas, "com1": com1, "opuser": User.objects.get(email="opuser@com1.lu")}


@pytest.fixture
def reguser_client(otp_client, scope):
    return otp_client(User.objects.get(email="reguser@reg1.lu"))


@pytest.fixture
def regadmin_client(otp_client, scope):
    return otp_client(User.objects.get(email="regadmin@reg1.lu"))


def delete(client, url, pk):
    return client.post(f"{url}{pk}/delete/", {"post": "yes"})


def incident(contact_user=None, company=None):
    regulator = Regulator.objects.get(translations__name="REG1")
    workflow = SectorRegulation.objects.create(regulator=regulator, regulation=Regulation.objects.first(), name="Workflow")
    return Incident.objects.create(sector_regulation=workflow, contact_user=contact_user, company=company, company_name="Company")


def admin_history(user):
    LogEntry.objects.create(user=user, content_type=ContentType.objects.get_for_model(User), object_repr="x", action_flag=1)


# --- Accounts ---------------------------------------------------------------------------------


@pytest.mark.django_db
def test_regulator_user_deletes_an_unused_operator_account(reguser_client, scope):
    response = delete(reguser_client, USER_URL, scope["opuser"].pk)

    assert response.status_code == 302
    assert not User.objects.filter(pk=scope["opuser"].pk).exists()


@pytest.mark.django_db
def test_deleting_an_account_is_logged(reguser_client, scope):
    delete(reguser_client, USER_URL, scope["opuser"].pk)

    assert LogEntry.objects.filter(object_id=str(scope["opuser"].pk), action_flag=DELETION).exists()


@pytest.mark.django_db
def test_change_form_offers_delete_for_an_unused_account(reguser_client, scope):
    response = reguser_client.get(f"{USER_URL}{scope['opuser'].pk}/change/")

    assert response.context["has_delete_permission"] is True


@pytest.mark.django_db
@pytest.mark.parametrize(
    "use",
    [
        pytest.param(lambda user: User.objects.filter(pk=user.pk).update(last_login=timezone.now()), id="logged-in"),
        pytest.param(lambda user: User.objects.filter(pk=user.pk).update(email_verified=True), id="email-verified"),
        pytest.param(lambda user: TOTPDevice.objects.create(user=user, name="phone"), id="2fa-device"),
        pytest.param(lambda user: incident(contact_user=user), id="notified-an-incident"),
        pytest.param(admin_history, id="admin-history"),
    ],
)
def test_a_used_account_cannot_be_deleted(reguser_client, scope, use):
    use(scope["opuser"])

    response = delete(reguser_client, USER_URL, scope["opuser"].pk)

    assert response.status_code == 403
    assert User.objects.filter(pk=scope["opuser"].pk).exists()


@pytest.mark.django_db
def test_change_form_offers_no_delete_for_a_used_account(reguser_client, scope):
    incident(contact_user=scope["opuser"])

    response = reguser_client.get(f"{USER_URL}{scope['opuser'].pk}/change/")

    assert response.context["has_delete_permission"] is False


@pytest.mark.django_db
def test_regulator_delete_button_still_says_delete(reguser_client, scope):
    content = reguser_client.get(f"{USER_URL}{scope['opuser'].pk}/change/").content.decode()

    assert "Delete User" in content
    assert "Remove from operator" not in content


@pytest.mark.django_db
def test_account_form_says_why_a_used_account_cannot_be_deleted(reguser_client, scope):
    incident(contact_user=scope["opuser"])

    response = reguser_client.get(f"{USER_URL}{scope['opuser'].pk}/change/")

    assert "This account cannot be deleted" in response.content.decode()


@pytest.mark.django_db
def test_account_form_of_an_unused_account_has_no_note(reguser_client, scope):
    response = reguser_client.get(f"{USER_URL}{scope['opuser'].pk}/change/")

    assert "delete_unavailable_message" not in response.context


@pytest.mark.django_db
def test_account_form_of_a_regulator_colleague_has_no_note(regadmin_client, scope):
    """Regulator accounts are deactivated once used, deleted when unused: the note would not apply."""
    colleague = User.objects.get(email="reguser@reg1.lu")

    response = regadmin_client.get(f"{USER_URL}{colleague.pk}/change/")

    assert "delete_unavailable_message" not in response.context


@pytest.mark.django_db
def test_regulator_admin_cannot_delete_a_used_operator_account_any_more(regadmin_client, scope):
    """It used to: the incidents of the account then lost who notified them."""
    incident(contact_user=scope["opuser"])

    response = delete(regadmin_client, USER_URL, scope["opuser"].pk)

    assert response.status_code == 403
    assert User.objects.filter(pk=scope["opuser"].pk).exists()


@pytest.mark.django_db
def test_regulator_admin_deletes_an_unused_operator_account(regadmin_client, scope):
    delete(regadmin_client, USER_URL, scope["opuser"].pk)

    assert not User.objects.filter(pk=scope["opuser"].pk).exists()


@pytest.mark.django_db
def test_regulator_user_cannot_delete_an_account_outside_their_sectors(reguser_client, scope):
    hidden = User.objects.get(email="opuser@com2.lu")

    delete(reguser_client, USER_URL, hidden.pk)

    assert User.objects.filter(pk=hidden.pk).exists()


@pytest.mark.django_db
def test_regulator_user_cannot_delete_a_regulator_account(reguser_client, scope):
    colleague = User.objects.get(email="reguser@reg1.lu")

    response = delete(reguser_client, USER_URL, colleague.pk)

    assert response.status_code == 403
    assert User.objects.get(pk=colleague.pk).is_active


@pytest.mark.django_db
def test_an_account_attached_to_two_operators_is_unused_if_never_used(regadmin_client, scope):
    CompanyUser.objects.create(user=scope["opuser"], company=Company.objects.get(identifier="COM2"), approved=True)

    delete(regadmin_client, USER_URL, scope["opuser"].pk)

    assert not User.objects.filter(pk=scope["opuser"].pk).exists()


# --- Regulator accounts -----------------------------------------------------------------------


@pytest.fixture
def colleague(scope):
    return User.objects.get(email="reguser@reg1.lu")


@pytest.mark.django_db
def test_regulator_admin_deletes_an_unused_account_created_with_add_user(regadmin_client):
    """Add User creates a regulator user attached to no regulator: one created by mistake can go."""
    created = User.objects.create(email="mistake@reg1.lu")
    created.groups.add(Group.objects.get(name="RegulatorUser"))

    response = delete(regadmin_client, USER_URL, created.pk)

    assert response.status_code == 302
    assert not User.objects.filter(pk=created.pk).exists()


@pytest.mark.django_db
def test_regulator_admin_deletes_an_unused_colleague_account(regadmin_client, colleague):
    delete(regadmin_client, USER_URL, colleague.pk)

    assert not User.objects.filter(pk=colleague.pk).exists()


@pytest.mark.django_db
def test_a_used_colleague_account_is_deactivated_not_deleted(regadmin_client, colleague):
    User.objects.filter(pk=colleague.pk).update(last_login=timezone.now())

    delete(regadmin_client, USER_URL, colleague.pk)

    colleague.refresh_from_db()
    assert colleague.is_active is False
    assert LogEntry.objects.filter(object_id=str(colleague.pk), change_message="Deactivated instead of deleted.").exists()


@pytest.mark.django_db
def test_deactivating_says_the_account_was_deactivated_not_deleted(regadmin_client, colleague):
    User.objects.filter(pk=colleague.pk).update(last_login=timezone.now())

    response = regadmin_client.post(f"{USER_URL}{colleague.pk}/delete/", {"post": "yes"}, follow=True)

    shown = [str(message) for message in response.context["messages"]]
    assert any("has been deactivated, not deleted" in message for message in shown)
    assert not any("deleted successfully" in message for message in shown)


@pytest.mark.django_db
def test_deleting_says_deleted_successfully(regadmin_client, scope):
    response = regadmin_client.post(f"{USER_URL}{scope['opuser'].pk}/delete/", {"post": "yes"}, follow=True)

    assert any("deleted successfully" in str(message) for message in response.context["messages"])


# --- Operators --------------------------------------------------------------------------------


@pytest.fixture
def empty_operator(scope):
    company = Company.objects.create(identifier="NEW1", name="Created by mistake")
    company.sectors.add(scope["gas"])
    return company


@pytest.mark.django_db
def test_regulator_admin_deletes_an_operator_without_accounts_or_data(regadmin_client, empty_operator):
    response = delete(regadmin_client, COMPANY_URL, empty_operator.pk)

    assert response.status_code == 302
    assert not Company.objects.filter(pk=empty_operator.pk).exists()
    assert LogEntry.objects.filter(object_id=str(empty_operator.pk), action_flag=DELETION).exists()


@pytest.mark.django_db
def test_reporting_project_links_do_not_keep_an_operator(regadmin_client, empty_operator, scope):
    """A project of its sector links it automatically (reporting/signals.py): not data of the operator."""
    regulator = Regulator.objects.get(translations__name="REG1")
    standard = Standard.objects.create(label="Standard", regulator=regulator, regulation=Regulation.objects.first())
    project = Project.objects.create(standard=standard, name="Project", reference_year=2026, years=[2026], top_ranking=3)
    project.sectors.add(scope["gas"])
    assert CompanyProject.objects.filter(company=empty_operator).exists()

    delete(regadmin_client, COMPANY_URL, empty_operator.pk)

    assert not Company.objects.filter(pk=empty_operator.pk).exists()


@pytest.mark.django_db
def test_an_operator_with_accounts_cannot_be_deleted(regadmin_client, scope):
    response = delete(regadmin_client, COMPANY_URL, scope["com1"].pk)

    assert response.status_code == 403
    assert Company.objects.filter(pk=scope["com1"].pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "add_data",
    [
        pytest.param(lambda company: incident(company=company), id="incident"),
        pytest.param(lambda company: StandardAnswerGroup.objects.create(company=company), id="declaration"),
    ],
)
def test_an_operator_with_data_cannot_be_deleted(regadmin_client, empty_operator, add_data):
    add_data(empty_operator)

    response = delete(regadmin_client, COMPANY_URL, empty_operator.pk)

    assert response.status_code == 403
    assert Company.objects.filter(pk=empty_operator.pk).exists()


@pytest.mark.django_db
def test_operator_form_says_why_it_cannot_be_deleted(regadmin_client, scope):
    response = regadmin_client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/")

    assert response.context["has_delete_permission"] is False
    assert "This operator cannot be deleted" in response.content.decode()


@pytest.mark.django_db
def test_regulator_user_cannot_delete_an_operator(reguser_client, empty_operator):
    response = delete(reguser_client, COMPANY_URL, empty_operator.pk)

    assert response.status_code == 403
    assert Company.objects.filter(pk=empty_operator.pk).exists()


def bulk_delete(client, *companies):
    data = {"action": "delete_selected", "_selected_action": [company.pk for company in companies], "post": "yes"}
    return client.post(COMPANY_URL, data)


@pytest.mark.django_db
def test_bulk_delete_deletes_operators_without_accounts_or_data(regadmin_client, empty_operator):
    bulk_delete(regadmin_client, empty_operator)

    assert not Company.objects.filter(pk=empty_operator.pk).exists()


@pytest.mark.django_db
def test_bulk_delete_deletes_nothing_when_one_operator_has_accounts(regadmin_client, scope, empty_operator):
    response = bulk_delete(regadmin_client, scope["com1"], empty_operator)

    assert response.status_code == 403
    assert Company.objects.filter(pk__in=[scope["com1"].pk, empty_operator.pk]).count() == 2


@pytest.mark.django_db
def test_bulk_delete_confirmation_names_the_operators_that_cannot_be_deleted(regadmin_client, scope, empty_operator):
    response = regadmin_client.post(COMPANY_URL, {"action": "delete_selected", "_selected_action": [scope["com1"].pk, empty_operator.pk]})

    assert response.context["perms_lacking"]


@pytest.mark.django_db
def test_an_operator_created_by_mistake_can_be_removed(reguser_client, regadmin_client, scope):
    """The case of the issue: its unused accounts first, by the regulator user, then the operator."""
    for email in ("opadmin@com1.lu", "opuser@com1.lu"):
        delete(reguser_client, USER_URL, User.objects.get(email=email).pk)

    delete(regadmin_client, COMPANY_URL, scope["com1"].pk)

    assert not Company.objects.filter(pk=scope["com1"].pk).exists()


# --- Removing an account from an entity ---------------------------------------------------------


@pytest.mark.django_db
def test_operator_form_offers_to_remove_an_account_not_to_delete_it(reguser_client, scope):
    """Removing a row of the operator's accounts unlinks the account: the control must not say Delete."""
    content = reguser_client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/").content.decode()

    assert 'title="Remove this account from the operator"' in content
    assert "person_remove" in content
    assert "This account will be removed from the operator when you save." in content
    assert "This item will be deleted." not in content


@pytest.mark.django_db
def test_regulator_form_offers_to_remove_an_account_not_to_delete_it(otp_client, populate_db):
    regulator = Regulator.objects.get(translations__name="REG1")
    # The platform administrator's form lists the regulator administrators.
    RegulatorUser.objects.filter(user__email="regadmin@reg1.lu").update(is_regulator_administrator=True)

    content = (
        otp_client(User.objects.get(email="pa@pa.lu")).get(f"/admin/governanceplatform/regulator/{regulator.pk}/change/").content.decode()
    )

    assert 'title="Remove this account from the regulator"' in content
    assert "This account will be removed from the regulator when you save. It is not deleted, but deactivated." in content
