import pytest
from captcha.models import CaptchaStore
from django.contrib.auth.models import Group
from django.test import RequestFactory
from django.urls import reverse
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice

from governanceplatform.context_processors import user_modules
from governanceplatform.globals import FUNCTIONALITIES, FUNCTIONALITY_ELIGIBLE_ROLES, SIGNUP_ROLE
from governanceplatform.models import (
    APIModuleAccess,
    CompanyUser,
    Functionality,
    Observer,
    ObserverUser,
    Regulation,
    Regulator,
    Sector,
    User,
)
from governanceplatform.permissions import GROUP_PERMISSIONS
from incidents.models import Incident
from selfregistration.models import ProcedureTemplate

# The shared fixture enables every eligible role on both functionalities, and only REG1 has SO.


def get_user(email: str) -> User:
    return User.objects.get(email=email)


def disable_role(functionality_type: str, role: str) -> None:
    Functionality.objects.get(type=functionality_type).roles.remove(Group.objects.get(name=role))


def menu_types(user: User) -> list[str]:
    request = RequestFactory().get("/")
    request.user = user
    return [module["type"] for module in user_modules(request)["user_modules"]]


@pytest.mark.django_db
def test_regulator_with_role_and_entity_enabled_reaches_module(otp_client, populate_db):
    client = otp_client(get_user("reguser@reg1.lu"))

    assert client.get(reverse("securityobjectives")).status_code == 200


@pytest.mark.django_db
def test_regulator_with_role_disabled_is_refused_although_entity_enabled(otp_client, populate_db):
    disable_role("securityobjectives", "RegulatorUser")
    client = otp_client(get_user("reguser@reg1.lu"))

    assert client.get(reverse("securityobjectives")).status_code == 404


@pytest.mark.django_db
def test_regulator_with_entity_disabled_is_refused_although_role_enabled(otp_client, populate_db):
    client = otp_client(get_user("reguser@reg2.lu"))

    assert client.get(reverse("securityobjectives")).status_code == 404


@pytest.mark.django_db
def test_disabling_one_regulator_role_leaves_the_other_untouched(otp_client, populate_db):
    disable_role("securityobjectives", "RegulatorUser")
    client = otp_client(get_user("regadmin@reg1.lu"))

    assert client.get(reverse("securityobjectives")).status_code == 200


@pytest.mark.django_db
def test_regulator_admin_pages_follow_role(otp_client, populate_db):
    disable_role("securityobjectives", "RegulatorAdmin")
    client = otp_client(get_user("regadmin@reg1.lu"))

    assert client.get(reverse("admin:app_list", args=["securityobjectives"])).status_code == 404


@pytest.mark.django_db
def test_regulator_admin_pages_open_with_role_and_entity(otp_client, populate_db):
    client = otp_client(get_user("regadmin@reg1.lu"))

    assert client.get(reverse("admin:app_list", args=["securityobjectives"])).status_code == 200


@pytest.mark.django_db
def test_operator_with_role_enabled_reaches_module_without_any_regulator(otp_client, populate_db):
    Functionality.objects.get(type="securityobjectives").regulator_set.clear()
    client = otp_client(get_user("opuser@com1.lu"))

    assert client.get(reverse("securityobjectives")).status_code == 200


@pytest.mark.django_db
def test_operator_with_role_disabled_is_refused(otp_client, populate_db):
    disable_role("securityobjectives", "OperatorUser")
    client = otp_client(get_user("opuser@com1.lu"))

    assert client.get(reverse("securityobjectives")).status_code == 404


@pytest.mark.django_db
def test_operator_user_home_offers_incidents_and_selfregistration(otp_client, populate_db):
    user = get_user("opuser@com1.lu")
    functionality, _ = Functionality.objects.get_or_create(type="selfregistration", defaults={"name": "Self-registration"})
    functionality.roles.set(user.groups.all())

    response = otp_client(user).get(reverse("index"))

    assert response.status_code == 200
    assert f'href="{reverse("incidents")}"'.encode() in response.content
    assert b'data-bs-target="#sr-confirm-company"' in response.content


@pytest.mark.django_db
def test_operator_user_opens_selfregistration_dashboard(otp_client, populate_db):
    user = get_user("opuser@com1.lu")
    functionality, _ = Functionality.objects.get_or_create(type="selfregistration", defaults={"name": "Self-registration"})
    functionality.roles.set(user.groups.all())
    client = otp_client(user)
    client.post(reverse("selfregistration_confirm_company"), {"company_choice": "current"})

    response = client.get(reverse("selfregistration"), {"search": "example"})
    assert response.status_code == 200
    assert "operator/sr_dashboard.html" in [template.name for template in response.templates]
    assert b'value="example"' in response.content
    assert f'href="{reverse("selfregistration_new_procedure")}"'.encode() in response.content


@pytest.mark.django_db
def test_operator_admin_home_offers_module_choice(otp_client, operator_admin_with_pending_link):
    user = operator_admin_with_pending_link["operator_admin"]
    functionality, _ = Functionality.objects.get_or_create(type="selfregistration", defaults={"name": "Self-registration"})
    functionality.roles.set(user.groups.all())
    client = otp_client(user)

    response = client.get(reverse("index"))
    assert response.status_code == 200
    assert f'href="{reverse("incidents")}"'.encode() in response.content
    assert b'data-bs-target="#sr-confirm-company"' in response.content
    client.post(reverse("selfregistration_confirm_company"), {"company_choice": "current"})
    assert client.get(reverse("selfregistration")).status_code == 200


@pytest.mark.django_db
def test_operator_without_selfregistration_uses_existing_home(otp_client, populate_db):
    functionality, _ = Functionality.objects.get_or_create(type="selfregistration")
    functionality.roles.remove(Group.objects.get(name="OperatorUser"))
    client = otp_client(get_user("opuser@com1.lu"))

    assert client.get(reverse("index")).status_code == 200
    assert client.get(reverse("selfregistration")).status_code == 404
    assert client.get(reverse("selfregistration_new_procedure")).status_code == 404


@pytest.mark.django_db
def test_operator_new_procedure_offers_only_eligible_procedures(otp_client, populate_db):
    user = get_user("opuser@com1.lu")
    functionality = Functionality.objects.create(type="selfregistration", name="Self-registration")
    functionality.roles.set(user.groups.all())
    regulator = Regulator.objects.first()
    regulator.functionalities.add(functionality)

    nis2 = Regulation.objects.create(label="SR NIS2")
    nis2.regulators.add(regulator)
    eligible = ProcedureTemplate.objects.create(
        name="NIS2 procedure", regulation=nis2, regulator=regulator, state=ProcedureTemplate.State.PUBLISHED
    )
    ProcedureTemplate.objects.create(name="Hidden draft", regulation=nis2, regulator=regulator)
    other = Regulation.objects.create(label="Other SR regulation")
    other.regulators.add(regulator)
    sector = Sector.objects.create(acronym="ZSRX", name="Unrelated sector")
    outside_scope = ProcedureTemplate.objects.create(
        name="Outside scope", regulation=other, regulator=regulator, state=ProcedureTemplate.State.PUBLISHED
    )
    outside_scope.sectors.add(sector)

    client = otp_client(user)
    client.post(reverse("selfregistration_confirm_company"), {"company_choice": "current"})
    response = client.get(reverse("selfregistration_new_procedure"))
    assert response.status_code == 200
    assert response.context["regulations"] == [("SR NIS2", [eligible])]
    assert str(eligible.reference).encode() in response.content
    assert b"NIS2 procedure" in response.content
    assert b"Hidden draft" not in response.content
    assert b"Other SR regulation" not in response.content


@pytest.mark.django_db
def test_regulator_admin_cannot_open_operator_new_procedure_page(otp_client, populate_db):
    user = get_user("regadmin@reg1.lu")
    functionality = Functionality.objects.create(type="selfregistration", name="Self-registration")
    functionality.roles.set(user.groups.all())
    user.regulators.get().functionalities.add(functionality)

    assert otp_client(user).get(reverse("selfregistration_new_procedure")).status_code == 404


@pytest.mark.django_db
def test_observer_gets_only_incidents_although_entity_enabled(populate_db):
    Observer.objects.get(id=1).functionalities.add(*Functionality.objects.all())

    assert get_user("obsadm@cert1.lu").get_module_permissions() == ["incidents"]


@pytest.mark.django_db
def test_menu_lists_module_when_both_checks_pass(populate_db):
    assert "securityobjectives" in menu_types(get_user("reguser@reg1.lu"))


@pytest.mark.django_db
def test_menu_hides_module_when_role_disabled(populate_db):
    disable_role("securityobjectives", "RegulatorUser")

    assert "securityobjectives" not in menu_types(get_user("reguser@reg1.lu"))


@pytest.mark.django_db
def test_menu_hides_module_for_operator_when_role_disabled(populate_db):
    disable_role("securityobjectives", "OperatorUser")

    assert "securityobjectives" not in menu_types(get_user("opuser@com1.lu"))


@pytest.mark.django_db
def test_incident_user_never_gets_a_module(populate_db):
    assert menu_types(get_user("iu1@iu.lu")) == ["incidents"]


def post_roles(client, functionality: Functionality, roles: list[str], *, is_active: bool = True, confirm: bool = False):
    url = reverse("admin:governanceplatform_functionality_change", args=[functionality.pk]) + "?language=en"
    data = {
        "type": functionality.type,
        "name": functionality.safe_translation_getter("name", any_language=True),
        "roles": list(Group.objects.filter(name__in=roles).values_list("pk", flat=True)),
    }
    # An unticked checkbox is absent from the POST.
    if is_active:
        data["is_active"] = "on"
    if confirm:
        data["confirm_deactivation"] = "on"
    return client.post(url, data)


@pytest.mark.django_db
def test_admin_form_offers_only_eligible_roles(otp_client, populate_db):
    client = otp_client(get_user("pa@pa.lu"))
    reporting = Functionality.objects.get(type="reporting")

    response = client.get(reverse("admin:governanceplatform_functionality_change", args=[reporting.pk]))

    offered = {group.name for group in response.context["adminform"].form.fields["roles"].queryset}
    assert offered == {"RegulatorAdmin", "RegulatorUser"}


@pytest.mark.django_db
def test_admin_form_saves_eligible_roles(otp_client, populate_db):
    client = otp_client(get_user("pa@pa.lu"))
    reporting = Functionality.objects.get(type="reporting")

    response = post_roles(client, reporting, ["RegulatorAdmin"])

    assert response.status_code == 302
    assert list(reporting.roles.values_list("name", flat=True)) == ["RegulatorAdmin"]


@pytest.mark.django_db
def test_admin_form_rejects_role_not_eligible_for_functionality(otp_client, populate_db):
    client = otp_client(get_user("pa@pa.lu"))
    reporting = Functionality.objects.get(type="reporting")

    response = post_roles(client, reporting, ["RegulatorAdmin", "OperatorAdmin"])

    assert response.status_code == 200
    assert "roles" in response.context["adminform"].form.errors
    assert "OperatorAdmin" not in reporting.roles.values_list("name", flat=True)


@pytest.mark.django_db
def test_admin_form_rejects_observer_role(otp_client, populate_db):
    client = otp_client(get_user("pa@pa.lu"))
    so = Functionality.objects.get(type="securityobjectives")

    response = post_roles(client, so, ["RegulatorAdmin", "ObserverAdmin"])

    assert "roles" in response.context["adminform"].form.errors
    assert "ObserverAdmin" not in so.roles.values_list("name", flat=True)


@pytest.mark.django_db
def test_regulator_cannot_change_roles(otp_client, populate_db):
    client = otp_client(get_user("regadmin@reg1.lu"))
    reporting = Functionality.objects.get(type="reporting")

    post_roles(client, reporting, [])

    assert reporting.roles.count() == 2


@pytest.mark.django_db
def test_view_only_user_can_open_functionality(otp_client, populate_db):
    client = otp_client(get_user("regadmin@reg1.lu"))
    reporting = Functionality.objects.get(type="reporting")

    response = client.get(reverse("admin:governanceplatform_functionality_change", args=[reporting.pk]))

    assert response.status_code == 200


@pytest.mark.django_db
def test_observer_admin_page_hides_functionalities(otp_client, populate_db):
    client = otp_client(get_user("pa@pa.lu"))

    response = client.get(reverse("admin:governanceplatform_observer_change", args=[1]))

    assert response.status_code == 200
    assert "functionalities" not in response.context["adminform"].form.fields


@pytest.mark.django_db
def test_admin_form_renders_only_eligible_roles(otp_client, populate_db):
    client = otp_client(get_user("pa@pa.lu"))
    reporting = Functionality.objects.get(type="reporting")

    response = client.get(reverse("admin:governanceplatform_functionality_change", args=[reporting.pk]))

    rendered = response.content.decode()
    assert "selectfilter" in rendered
    assert ">RegulatorUser</option>" in rendered
    assert ">OperatorAdmin</option>" not in rendered


@pytest.mark.django_db
@pytest.mark.parametrize("email", ["opadmin@com1.lu", "opuser@com1.lu", "obsadm@cert1.lu", "iu1@iu.lu"])
def test_reporting_is_refused_to_roles_without_access(otp_client, populate_db, email):
    client = otp_client(get_user(email))

    assert client.get(reverse("reporting")).status_code == 404


def get_user_with_role(role: str) -> User:
    """Roles follow the entity links, so the two the dataset lacks are made by flipping an admin flag."""
    if role == "OperatorAdmin":
        CompanyUser.objects.filter(user__email="opadmin@com1.lu").update(is_company_administrator=True)
        CompanyUser.objects.get(user__email="opadmin@com1.lu").save()
    if role == "ObserverUser":
        ObserverUser.objects.filter(user__email="obsadm@cert1.lu").update(is_observer_administrator=False)
        ObserverUser.objects.get(user__email="obsadm@cert1.lu").save()
    return User.objects.filter(groups__name=role).first()


# PlatformAdmin is redirected to the admin before any role check, so it has no pair to test.
NOT_ELIGIBLE_PAIRS = [
    (functionality_type, role)
    for functionality_type in FUNCTIONALITIES
    for role in GROUP_PERMISSIONS
    if role != "PlatformAdmin" and role not in FUNCTIONALITY_ELIGIBLE_ROLES[functionality_type]
]


@pytest.mark.django_db
@pytest.mark.parametrize(("functionality_type", "role"), NOT_ELIGIBLE_PAIRS)
def test_restrict_views_blocks_every_role_not_eligible(otp_client, populate_db, functionality_type, role):
    """A role row the admin form would refuse must still not open the module, so
    RestrictViewsMiddleware has to stay in step with FUNCTIONALITY_ELIGIBLE_ROLES."""
    user = get_user_with_role(role)
    functionality, _ = Functionality.objects.get_or_create(type=functionality_type)
    functionality.roles.add(Group.objects.get(name=role))
    if functionality_type == "selfregistration":
        functionality.regulator_set.add(*user.regulators.all())
    client = otp_client(user)

    assert client.get(reverse(functionality_type)).status_code == 404


def switch_off(functionality_type: str) -> None:
    Functionality.objects.filter(type=functionality_type).update(is_active=False)


@pytest.mark.django_db
@pytest.mark.parametrize("email", ["regadmin@reg1.lu", "reguser@reg2.lu", "opuser@com1.lu", "obsadm@cert1.lu", "iu1@iu.lu"])
def test_every_role_reaches_incidents_without_a_regulator_switch(otp_client, populate_db, email):
    client = otp_client(get_user(email))

    assert client.get(reverse("incidents")).status_code == 200
    assert "incidents" in menu_types(get_user(email))


@pytest.mark.django_db
@pytest.mark.parametrize("email", ["regadmin@reg1.lu", "opuser@com1.lu", "obsadm@cert1.lu", "iu1@iu.lu"])
def test_incidents_switched_off_is_refused_and_hidden(otp_client, populate_db, email):
    switch_off("incidents")
    client = otp_client(get_user(email))

    assert client.get(reverse("incidents")).status_code == 404
    assert "incidents" not in menu_types(get_user(email))


@pytest.mark.django_db
def test_incidents_switched_off_closes_its_admin(otp_client, populate_db):
    client = otp_client(get_user("regadmin@reg1.lu"))
    assert client.get(reverse("admin:incidents_workflow_changelist")).status_code == 200

    switch_off("incidents")

    assert client.get(reverse("admin:incidents_workflow_changelist")).status_code == 404


@pytest.mark.django_db
def test_switched_off_module_keeps_its_roles_for_switching_back_on(otp_client, populate_db):
    switch_off("securityobjectives")
    client = otp_client(get_user("reguser@reg1.lu"))
    assert client.get(reverse("securityobjectives")).status_code == 404

    Functionality.objects.filter(type="securityobjectives").update(is_active=True)

    assert client.get(reverse("securityobjectives")).status_code == 200


@pytest.mark.django_db
def test_module_without_its_row_stays_closed(otp_client, populate_db):
    Functionality.objects.filter(type="securityobjectives").delete()
    client = otp_client(get_user("reguser@reg1.lu"))

    assert client.get(reverse("securityobjectives")).status_code == 404


@pytest.mark.django_db
def test_api_follows_incidents_switch(populate_db):
    user = get_user("opuser@com1.lu")
    APIModuleAccess.objects.get(module="incidents").roles.add(Group.objects.get(name="OperatorUser"))
    assert "incidents" in user.get_api_modules()

    switch_off("incidents")

    assert "incidents" not in user.get_api_modules()


@pytest.mark.django_db
def test_regulator_admin_form_does_not_offer_incidents(otp_client, populate_db):
    client = otp_client(get_user("pa@pa.lu"))

    response = client.get(reverse("admin:governanceplatform_regulator_change", args=[Regulator.objects.first().pk]))

    offered = {functionality.type for functionality in response.context["adminform"].form.fields["functionalities"].queryset}
    assert "incidents" not in offered
    assert "securityobjectives" in offered


@pytest.mark.django_db
def test_switching_incidents_off_with_an_ongoing_incident_needs_confirmation(otp_client, populate_db):
    Incident.objects.create(incident_id="ONGOING")
    incidents = Functionality.objects.get(type="incidents")
    roles = list(incidents.roles.values_list("name", flat=True))

    response = post_roles(otp_client(get_user("pa@pa.lu")), incidents, roles, is_active=False)

    assert response.status_code == 200
    assert "is_active" in response.context["adminform"].form.errors
    incidents.refresh_from_db()
    assert incidents.is_active


@pytest.mark.django_db
def test_switching_incidents_off_with_confirmation(otp_client, populate_db):
    Incident.objects.create(incident_id="ONGOING")
    incidents = Functionality.objects.get(type="incidents")
    roles = list(incidents.roles.values_list("name", flat=True))

    response = post_roles(otp_client(get_user("pa@pa.lu")), incidents, roles, is_active=False, confirm=True)

    assert response.status_code == 302
    incidents.refresh_from_db()
    assert not incidents.is_active


@pytest.mark.django_db
def test_switching_incidents_off_when_every_incident_is_closed(otp_client, populate_db):
    Incident.objects.create(incident_id="CLOSED", incident_status="CLOSE")
    incidents = Functionality.objects.get(type="incidents")
    roles = list(incidents.roles.values_list("name", flat=True))

    response = post_roles(otp_client(get_user("pa@pa.lu")), incidents, roles, is_active=False)

    assert response.status_code == 302
    incidents.refresh_from_db()
    assert not incidents.is_active


@pytest.mark.django_db
def test_incidents_row_cannot_be_deleted(otp_client, populate_db):
    incidents = Functionality.objects.get(type="incidents")
    client = otp_client(get_user("pa@pa.lu"))

    client.post(reverse("admin:governanceplatform_functionality_delete", args=[incidents.pk]), {"post": "yes"})

    assert Functionality.objects.filter(type="incidents").exists()


def home_types(response) -> list[str]:
    return [module["type"] for module in response.context["modules"]]


@pytest.mark.django_db
def test_logged_out_home_offers_the_modules_a_new_account_reaches(client, populate_db):
    response = client.get(reverse("index"))

    assert response.status_code == 200
    # Security objectives and reporting are not open to the sign-up role
    assert home_types(response) == ["incidents"]
    # ?next= goes through the homepage, not the module: an existing account that cannot use the module would land on a 404
    assert f'href="{reverse("login")}?next=%2F%3Fmodule%3Dincidents"'.encode() in response.content
    assert f'href="{reverse("registration")}"'.encode() in response.content


@pytest.mark.django_db
def test_logged_out_home_follows_the_sign_up_role(client, populate_db):
    selfregistration = Functionality.objects.create(type="selfregistration", name="Self-registration")
    assert "selfregistration" not in home_types(client.get(reverse("index")))

    selfregistration.roles.add(Group.objects.get(name=SIGNUP_ROLE))

    assert home_types(client.get(reverse("index"))) == ["incidents", "selfregistration"]


@pytest.mark.django_db
def test_logged_out_home_hides_a_switched_off_module(client, populate_db):
    switch_off("incidents")

    response = client.get(reverse("index"))

    assert response.status_code == 200
    assert home_types(response) == []


@pytest.mark.django_db
def test_home_with_a_single_module_opens_it(otp_client, populate_db):
    response = otp_client(get_user("iu1@iu.lu")).get(reverse("index"))

    assert response.status_code == 302
    assert response.url == reverse("incidents")


@pytest.mark.django_db
def test_home_opens_the_module_chosen_before_login(otp_client, populate_db):
    response = otp_client(get_user("opuser@com1.lu")).get(reverse("index"), {"module": "securityobjectives"})

    assert response.status_code == 302
    assert response.url == reverse("securityobjectives")


@pytest.mark.django_db
def test_home_ignores_a_chosen_module_the_account_cannot_use(otp_client, populate_db):
    response = otp_client(get_user("reguser@reg2.lu")).get(reverse("index"), {"module": "securityobjectives"})

    # Their own homepage, which with a single module opens that module
    assert response.status_code == 302
    assert response.url == reverse("incidents")


@pytest.mark.django_db
def test_login_from_a_module_card_opens_that_module(client, populate_db):
    user = get_user("opuser@com1.lu")
    user.set_password("A-strong-password-1!")
    user.save()
    device = TOTPDevice.objects.create(user=user, name="default")
    login_url = f"{reverse('login')}?next=%2F%3Fmodule%3Dsecurityobjectives"
    client.get(login_url)

    client.post(login_url, {"login_view-current_step": "auth", "auth-username": user.email, "auth-password": "A-strong-password-1!"})
    response = client.post(login_url, {"login_view-current_step": "token", "token-otp_token": totp(device.bin_key)}, follow=True)

    assert response.redirect_chain[-1][0] == reverse("securityobjectives")


@pytest.mark.django_db
def test_home_with_several_modules_offers_the_choice(otp_client, populate_db):
    response = otp_client(get_user("opuser@com1.lu")).get(reverse("index"))

    assert response.status_code == 200
    assert home_types(response) == ["incidents", "securityobjectives"]
    assert f'href="{reverse("securityobjectives")}"'.encode() in response.content


@pytest.mark.django_db
def test_logging_out_lands_on_the_public_home(otp_client, populate_db):
    client = otp_client(get_user("opuser@com1.lu"))

    response = client.get(reverse("logout"), follow=True)

    assert response.redirect_chain[-1][0] == reverse("index")
    assert "_auth_user_id" not in client.session
    assert home_types(response) == ["incidents"]


@pytest.mark.django_db
def test_home_without_any_module_says_so(otp_client, populate_db):
    switch_off("incidents")

    response = otp_client(get_user("iu1@iu.lu")).get(reverse("index"))

    assert response.status_code == 200
    assert home_types(response) == []
    assert b"No module is available for your account" in response.content


@pytest.mark.django_db
def test_sign_up_gives_the_sign_up_role(client, populate_db):
    client.get(reverse("registration"))
    captcha = CaptchaStore.objects.get(hashkey=CaptchaStore.generate_key())
    data = {
        "csrfmiddlewaretoken": client.cookies["csrftoken"].value,
        "email": "newcomer@example.lu",
        "first_name": "New",
        "last_name": "Comer",
        "accept_terms": True,
        "captcha_0": captcha.hashkey,
        "captcha_1": captcha.response,
    }

    client.post(reverse("registration"), data)

    assert list(User.objects.get(email="newcomer@example.lu").groups.values_list("name", flat=True)) == [SIGNUP_ROLE]


@pytest.mark.django_db
def test_home_card_shows_the_functionality_description(otp_client, populate_db):
    so = Functionality.objects.get(type="securityobjectives")
    so.set_current_language("en")
    so.description = "Declare how you meet the security objectives"
    so.save()

    response = otp_client(get_user("opuser@com1.lu")).get(reverse("index"))

    assert b"Declare how you meet the security objectives" in response.content


@pytest.mark.django_db
def test_admin_saves_the_functionality_description(otp_client, populate_db):
    reporting = Functionality.objects.get(type="reporting")
    url = reverse("admin:governanceplatform_functionality_change", args=[reporting.pk]) + "?language=en"
    data = {
        "type": "reporting",
        "name": "Reporting",
        "description": "Build reports for the operators",
        "is_active": "on",
        "roles": list(reporting.roles.values_list("pk", flat=True)),
    }

    response = otp_client(get_user("pa@pa.lu")).post(url, data)

    assert response.status_code == 302
    reporting.refresh_from_db()
    assert reporting.safe_translation_getter("description", language_code="en") == "Build reports for the operators"


@pytest.mark.django_db
def test_incidents_keeps_its_card_text_after_the_migration():
    incidents = Functionality.objects.get(type="incidents")

    english = incidents.safe_translation_getter("description", language_code="en")
    french = incidents.safe_translation_getter("description", language_code="fr")

    assert english == "Report cybersecurity incidents to the competent authority"
    assert french == "Signaler les incidents de cybersécurité à l'autorité compétente"
