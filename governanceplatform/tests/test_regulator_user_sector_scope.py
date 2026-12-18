"""A regulator user only reaches the operators of their sectors, and the users of those operators (#944)."""

import pytest
from django.db.models import Model

from governanceplatform.models import Company, CompanyUser, Regulation, Regulator, RegulatorUser, Sector, User
from incidents.models import Incident, SectorRegulation

COMPANY_URL = "/admin/governanceplatform/company/"
USER_URL = "/admin/governanceplatform/user/"


@pytest.fixture
def scope(populate_db):
    """
    The regulator user of REG1 handles Gas. COM1 is in Gas, COM2 in Road transport, and a third
    operator has no sector yet. COM1 needs an administrator for its form to save.
    """
    gas = Sector.objects.get(acronym="GAS")
    road = Sector.objects.get(acronym="ROAD")
    reguser = User.objects.get(email="reguser@reg1.lu")
    RegulatorUser.objects.get(user=reguser).sectors.add(gas)

    com1 = Company.objects.get(identifier="COM1")
    com1.sectors.add(gas)
    com2 = Company.objects.get(identifier="COM2")
    com2.sectors.add(road)
    no_sector = Company.objects.create(identifier="COM3", name="No sector company")
    CompanyUser.objects.filter(user__email="opadmin@com1.lu", company=com1).update(is_company_administrator=True)

    return {"reguser": reguser, "gas": gas, "road": road, "com1": com1, "com2": com2, "no_sector": no_sector}


@pytest.fixture
def reguser_client(otp_client, scope):
    return otp_client(scope["reguser"])


def listed(client, url):
    return set(client.get(url).context["cl"].result_list)


def notify(user, sector, regulator_name="REG1"):
    regulator = Regulator.objects.get(translations__name=regulator_name)
    workflow = SectorRegulation.objects.create(regulator=regulator, regulation=Regulation.objects.first(), name="Workflow")
    # As the notification form builds it: the recipient is the workflow's regulator, Incident.regulator
    # is only set when a regulator notifies an incident of its own.
    incident = Incident.objects.create(sector_regulation=workflow, contact_user=user, company_name="Company")
    incident.affected_sectors.add(sector)


def form_data(response, **changes):
    """The admin form and its inlines as the page shows them, ready to post back."""
    forms = [response.context["adminform"].form]
    for inline in response.context["inline_admin_formsets"]:
        forms.append(inline.formset.management_form)
        forms.extend(inline.formset.forms)
    data = {}
    for form in forms:
        for name, field in form.fields.items():
            if field.disabled:
                continue
            value = form.get_initial_for_field(field, name)
            if value is None or value is False:
                continue
            if value is True:
                value = "on"
            elif isinstance(value, Model):
                value = value.pk
            elif isinstance(value, (list, tuple)) or hasattr(value, "all"):
                value = [item.pk if isinstance(item, Model) else item for item in value]
            data[form.add_prefix(name)] = value
    data.update(changes)
    return data


# --- Operators -------------------------------------------------------------------------------


@pytest.mark.django_db
def test_operator_list_shows_the_operators_of_their_sectors(reguser_client, scope):
    assert listed(reguser_client, COMPANY_URL) == {scope["com1"]}


@pytest.mark.django_db
def test_operator_outside_their_sectors_cannot_be_opened(reguser_client, scope):
    response = reguser_client.get(f"{COMPANY_URL}{scope['com2'].pk}/change/")

    assert response.status_code == 302


@pytest.mark.django_db
def test_regulator_admin_still_sees_every_operator(otp_client, scope):
    client = otp_client(User.objects.get(email="regadmin@reg1.lu"))

    assert listed(client, COMPANY_URL) == {scope["com1"], scope["com2"], scope["no_sector"]}


@pytest.mark.django_db
def test_sectors_field_offers_only_their_sectors(reguser_client, scope):
    response = reguser_client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/")

    assert list(response.context["adminform"].form.fields["sectors"].queryset) == [scope["gas"]]


@pytest.mark.django_db
def test_saving_keeps_the_sectors_they_cannot_see(reguser_client, scope):
    com1 = scope["com1"]
    com1.sectors.add(scope["road"])
    page = reguser_client.get(f"{COMPANY_URL}{com1.pk}/change/")

    response = reguser_client.post(f"{COMPANY_URL}{com1.pk}/change/", form_data(page, sectors=[scope["gas"].pk]))

    assert response.status_code == 302
    assert set(com1.sectors.all()) == {scope["gas"], scope["road"]}


@pytest.mark.django_db
def test_removing_their_last_sector_keeps_the_others_and_warns(reguser_client, scope):
    com1 = scope["com1"]
    com1.sectors.add(scope["road"])
    page = reguser_client.get(f"{COMPANY_URL}{com1.pk}/change/")
    data = form_data(page)
    del data["sectors"]

    response = reguser_client.post(f"{COMPANY_URL}{com1.pk}/change/", data, follow=True)

    assert set(com1.sectors.all()) == {scope["road"]}
    assert response.redirect_chain[-1][0] == COMPANY_URL
    assert any("no longer in any of your sectors" in str(message) for message in response.context["messages"])


@pytest.mark.django_db
def test_change_form_carries_the_sector_removal_confirmation(reguser_client, scope):
    response = reguser_client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/")

    assert 'id="company-sector-removal-confirm"' in response.content.decode()


@pytest.mark.django_db
def test_regulator_admin_has_no_sector_removal_confirmation(otp_client, scope):
    client = otp_client(User.objects.get(email="regadmin@reg1.lu"))

    response = client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/")

    assert 'id="company-sector-removal-confirm"' not in response.content.decode()


@pytest.mark.django_db
def test_creating_an_operator_requires_one_of_their_sectors(reguser_client, scope):
    page = reguser_client.get(f"{COMPANY_URL}add/")
    data = form_data(page, name="New operator", identifier="NEW1", country="LU", address="1 rue")

    response = reguser_client.post(f"{COMPANY_URL}add/", data)

    assert response.status_code == 200
    assert "Select at least one of your sectors" in str(response.context["adminform"].form.errors["sectors"])
    assert not Company.objects.filter(identifier="NEW1").exists()


@pytest.mark.django_db
def test_creating_an_operator_in_their_sector_keeps_it_in_their_list(reguser_client, scope):
    incident_user = User.objects.get(email="iu1@iu.lu")
    page = reguser_client.get(f"{COMPANY_URL}add/")
    data = form_data(
        page,
        name="New operator",
        identifier="NEW1",
        country="LU",
        address="1 rue",
        sectors=[scope["gas"].pk],
        **{
            "companyuser_set-TOTAL_FORMS": "1",
            "companyuser_set-0-user": incident_user.pk,
            "companyuser_set-0-is_company_administrator": "on",
            "companyuser_set-0-approved": "on",
        },
    )

    response = reguser_client.post(f"{COMPANY_URL}add/", data)

    assert response.status_code == 302
    assert Company.objects.get(identifier="NEW1") in listed(reguser_client, COMPANY_URL)


# --- Users -----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_user_list_shows_the_users_of_their_operators(reguser_client, scope):
    emails = {user.email for user in listed(reguser_client, USER_URL)}

    assert {"opadmin@com1.lu", "opuser@com1.lu"} <= emails
    assert not {"opadmin@com2.lu", "opuser@com2.lu"} & emails


@pytest.mark.django_db
def test_user_list_shows_incident_users_who_notified_nothing(reguser_client, scope):
    assert "iu1@iu.lu" in {user.email for user in listed(reguser_client, USER_URL)}


@pytest.mark.django_db
def test_user_list_shows_incident_users_who_notified_them_in_their_sector(reguser_client, scope):
    notify(User.objects.get(email="iu1@iu.lu"), scope["gas"])

    assert "iu1@iu.lu" in {user.email for user in listed(reguser_client, USER_URL)}


@pytest.mark.django_db
def test_user_list_hides_incident_users_who_notified_another_sector(reguser_client, scope):
    notify(User.objects.get(email="iu1@iu.lu"), scope["road"])

    assert "iu1@iu.lu" not in {user.email for user in listed(reguser_client, USER_URL)}


@pytest.mark.django_db
def test_user_list_hides_incident_users_who_notified_another_regulator(reguser_client, scope):
    notify(User.objects.get(email="iu1@iu.lu"), scope["gas"], regulator_name="REG2")

    assert "iu1@iu.lu" not in {user.email for user in listed(reguser_client, USER_URL)}


@pytest.mark.django_db
def test_user_outside_their_sectors_cannot_be_opened(reguser_client, scope):
    hidden = User.objects.get(email="opuser@com2.lu")

    response = reguser_client.get(f"{USER_URL}{hidden.pk}/change/")

    assert response.status_code == 302


@pytest.mark.django_db
def test_user_list_still_shows_their_own_account(reguser_client, scope):
    assert "reguser@reg1.lu" in {user.email for user in listed(reguser_client, USER_URL)}


@pytest.mark.django_db
def test_operators_filter_lists_only_their_operators(reguser_client, scope):
    response = reguser_client.get(USER_URL)
    operator_filter = next(spec for spec in response.context["cl"].filter_specs if spec.parameter_name == "companies")

    assert [name for _, name in operator_filter.lookup_choices] == [scope["com1"].name]


@pytest.mark.django_db
def test_operator_form_offers_only_the_users_they_can_see(reguser_client, scope):
    response = reguser_client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/")
    formset = response.context["inline_admin_formsets"][0].formset
    emails = {user.email for user in formset.forms[0].fields["user"].queryset}

    assert "opuser@com2.lu" not in emails
    assert {"opuser@com1.lu", "iu1@iu.lu"} <= emails


@pytest.mark.django_db
def test_user_of_their_operator_can_be_opened(reguser_client, scope):
    """The counterpart of the hidden ones: a redirect there means out of reach, not a login page."""
    response = reguser_client.get(f"{USER_URL}{User.objects.get(email='opuser@com1.lu').pk}/change/")

    assert response.status_code == 200


@pytest.mark.django_db
def test_operator_of_their_sector_can_be_opened(reguser_client, scope):
    response = reguser_client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/")

    assert response.status_code == 200


@pytest.mark.django_db
def test_account_they_create_stays_in_reach_until_added_to_an_operator(reguser_client, scope):
    """Add User creates an operator user attached to no operator, which they then add to one."""
    reguser_client.post(
        f"{USER_URL}add/",
        {"first_name": "New", "last_name": "Account", "email": "new@operator.lu", "phone_number": "", "_save": "Save"},
    )
    created = User.objects.get(email="new@operator.lu")
    page = reguser_client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/")

    assert created in listed(reguser_client, USER_URL)
    assert created in page.context["inline_admin_formsets"][0].formset.forms[0].fields["user"].queryset


# --- The operator's administrator ---------------------------------------------------------------


def row_of(page, email):
    """The prefix of the row of an account in the operator's accounts."""
    formset = page.context["inline_admin_formsets"][0].formset
    return next(form.prefix for form in formset.forms if form.instance.pk and form.instance.user.email == email)


@pytest.mark.django_db
def test_row_of_the_only_administrator_warns_before_its_removal(reguser_client, scope):
    content = reguser_client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/").content.decode()

    assert "It is the operator&#x27;s only administrator" in content


@pytest.mark.django_db
def test_row_of_the_only_account_warns_too(reguser_client, scope):
    """Removing it would leave an operator that has an account without any."""
    CompanyUser.objects.filter(company=scope["com1"]).exclude(user__email="opadmin@com1.lu").delete()

    content = reguser_client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/").content.decode()

    assert "It is the operator&#x27;s only administrator" in content


@pytest.mark.django_db
def test_row_of_an_operator_user_has_the_plain_message(reguser_client, scope):
    page = reguser_client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/")

    formset = page.context["inline_admin_formsets"][0].formset
    form = next(form for form in formset.forms if form.instance.pk and form.instance.user.email == "opuser@com1.lu")
    assert not hasattr(form, "unlink_message")


@pytest.mark.django_db
def test_removing_the_only_administrator_is_refused_while_accounts_remain(reguser_client, scope):
    page = reguser_client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/")
    data = form_data(page, **{f"{row_of(page, 'opadmin@com1.lu')}-DELETE": "on"})

    response = reguser_client.post(f"{COMPANY_URL}{scope['com1'].pk}/change/", data)

    assert response.status_code == 200
    assert "There must be at least one administrator user." in response.content.decode()
    assert CompanyUser.objects.filter(company=scope["com1"], user__email="opadmin@com1.lu").exists()


@pytest.mark.django_db
def test_administrator_is_swapped_in_one_save(reguser_client, scope):
    page = reguser_client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/")
    changes = {
        f"{row_of(page, 'opadmin@com1.lu')}-DELETE": "on",
        f"{row_of(page, 'opuser@com1.lu')}-is_company_administrator": "on",
    }

    response = reguser_client.post(f"{COMPANY_URL}{scope['com1'].pk}/change/", form_data(page, **changes))

    assert response.status_code == 302
    assert CompanyUser.objects.get(company=scope["com1"]).user.email == "opuser@com1.lu"


@pytest.mark.django_db
def test_operator_without_accounts_can_be_saved(reguser_client, scope):
    """An operator whose unused accounts were deleted (#954) stays editable."""
    CompanyUser.objects.filter(company=scope["com1"]).delete()
    page = reguser_client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/")

    response = reguser_client.post(f"{COMPANY_URL}{scope['com1'].pk}/change/", form_data(page, name="Renamed"))

    assert response.status_code == 302
    assert Company.objects.get(pk=scope["com1"].pk).name == "Renamed"


@pytest.mark.django_db
def test_removing_every_account_is_refused(reguser_client, scope):
    page = reguser_client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/")
    changes = {f"{row_of(page, email)}-DELETE": "on" for email in ("opadmin@com1.lu", "opuser@com1.lu")}

    response = reguser_client.post(f"{COMPANY_URL}{scope['com1'].pk}/change/", form_data(page, **changes))

    assert response.status_code == 200
    assert CompanyUser.objects.filter(company=scope["com1"]).count() == 2


@pytest.mark.django_db
def test_removing_the_only_account_is_refused(reguser_client, scope):
    CompanyUser.objects.filter(company=scope["com1"]).exclude(user__email="opadmin@com1.lu").delete()
    page = reguser_client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/")

    response = reguser_client.post(
        f"{COMPANY_URL}{scope['com1'].pk}/change/", form_data(page, **{f"{row_of(page, 'opadmin@com1.lu')}-DELETE": "on"})
    )

    assert response.status_code == 200
    assert CompanyUser.objects.filter(company=scope["com1"], user__email="opadmin@com1.lu").exists()


@pytest.mark.django_db
def test_form_count_cannot_hide_the_accounts(reguser_client, scope):
    """The rule reads the operator's accounts from the database, not from the posted form count."""
    page = reguser_client.get(f"{COMPANY_URL}{scope['com1'].pk}/change/")
    data = {key: value for key, value in form_data(page).items() if not key.startswith("companyuser_set-")}
    data.update({"companyuser_set-TOTAL_FORMS": "0", "companyuser_set-INITIAL_FORMS": "0"})

    response = reguser_client.post(f"{COMPANY_URL}{scope['com1'].pk}/change/", data)

    assert response.status_code == 200
    assert "There must be at least one administrator user." in response.content.decode()
