"""Deleting a declaration version, and what the access log keeps of it (#952)."""

from datetime import timedelta

import pytest
from django.contrib.messages import get_messages
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse
from django.utils import timezone

from governanceplatform.models import RegulatorUser
from securityobjectives.models import LogStandardAnswer, StandardAnswer, StandardAnswerGroup
from securityobjectives.scripts import so_declarations_cleaning
from securityobjectives.views import create_entry_log


def get_user(populate_so_db, email: str):
    return next(u for u in populate_so_db["users"] if u.email == email)


def login(otp_client, populate_so_db, email: str):
    client = otp_client(get_user(populate_so_db, email))
    session = client.session
    session["company_in_use"] = populate_so_db["sas"][0].submitter_company_id
    session.save()
    return client


def add_version(populate_so_db, create_standard_answer, status: str) -> StandardAnswer:
    first = populate_so_db["sas"][0]
    return create_standard_answer(
        standard=first.standard,
        submitter_user=first.submitter_user,
        submitter_company=first.submitter_company,
        creator_name=first.creator_name,
        creator_company_name=first.creator_company_name,
        group=first.group,
        status=status,
    )


def delete(client, declaration: StandardAnswer):
    return client.post(reverse("delete_so_declaration", args=[declaration.public_id]))


def message_texts(response) -> list[str]:
    return [str(message) for message in get_messages(response.wsgi_request)]


def access_log_actions(client, declaration: StandardAnswer) -> list[str]:
    response = client.get(reverse("so_access_log", args=[declaration.public_id]))
    return [entry.action for entry in response.context["log"]]


@pytest.fixture
def two_versions(populate_so_db, create_standard_answer):
    """A submitted v1, and a submitted v2 that the regulator lists."""
    return populate_so_db["sas"][0], add_version(populate_so_db, create_standard_answer, "DELIV")


@pytest.fixture
def regulator_user_with_sectors(populate_so_db):
    """A RegulatorUser who reaches the declaration through its sectors, as the old rule allowed."""
    user = get_user(populate_so_db, "reguser@reg1.lu")
    RegulatorUser.objects.get(user=user).sectors.set(populate_so_db["sas"][0].submitter_company.sectors.all())
    return user


@pytest.mark.django_db
def test_a_regulator_user_cannot_delete_a_declaration(otp_client, populate_so_db, two_versions, regulator_user_with_sectors):
    _, latest = two_versions

    delete(otp_client(regulator_user_with_sectors), latest)

    assert StandardAnswer.objects.filter(pk=latest.pk).exists()


@pytest.mark.django_db
def test_a_regulator_admin_deletes_the_latest_version_and_the_previous_one_is_listed_again(otp_client, populate_so_db, two_versions):
    previous, latest = two_versions
    client = login(otp_client, populate_so_db, "regadmin@reg1.lu")

    response = delete(client, latest)

    assert not StandardAnswer.objects.filter(pk=latest.pk).exists()
    assert "The previous version is current again" in message_texts(response)[0]
    listed = client.get(reverse("securityobjectives")).context["standard_answers"]
    assert [declaration.pk for declaration in listed] == [previous.pk]


@pytest.mark.django_db
def test_a_regulator_admin_cannot_delete_a_draft(otp_client, populate_so_db):
    draft = populate_so_db["sas"][0]
    StandardAnswer.objects.filter(pk=draft.pk).update(status="UNDE")

    delete(login(otp_client, populate_so_db, "regadmin@reg1.lu"), draft)

    assert StandardAnswer.objects.filter(pk=draft.pk).exists()


@pytest.mark.django_db
def test_an_older_version_cannot_be_deleted(otp_client, populate_so_db, two_versions):
    previous, _ = two_versions

    response = delete(login(otp_client, populate_so_db, "regadmin@reg1.lu"), previous)

    assert StandardAnswer.objects.filter(pk=previous.pk).exists()
    assert message_texts(response) == ["Only the latest version of a declaration can be deleted."]


@pytest.mark.django_db
def test_a_regulator_admin_deletes_the_version_under_the_operator_update_and_keeps_the_update(
    otp_client, populate_so_db, two_versions, create_standard_answer
):
    previous, latest = two_versions
    draft = add_version(populate_so_db, create_standard_answer, "UNDE")
    client = login(otp_client, populate_so_db, "regadmin@reg1.lu")

    response = delete(client, latest)

    assert list(StandardAnswer.objects.filter(group=previous.group).order_by("creation_date")) == [previous, draft]
    assert "The operator's update in progress has been kept" in message_texts(response)[-1]
    listed = client.get(reverse("securityobjectives")).context["standard_answers"]
    assert [declaration.pk for declaration in listed] == [previous.pk]


@pytest.mark.django_db
def test_deleting_the_only_submitted_version_keeps_the_operator_update(otp_client, populate_so_db, create_standard_answer):
    submitted = populate_so_db["sas"][0]
    draft = add_version(populate_so_db, create_standard_answer, "UNDE")

    response = delete(login(otp_client, populate_so_db, "regadmin@reg1.lu"), submitted)

    assert list(StandardAnswer.objects.filter(group=submitted.group)) == [draft]
    assert "listed again once the operator submits their update" in message_texts(response)[0]
    assert "DELETE" in LogStandardAnswer.objects.filter(group=submitted.group).values_list("action", flat=True)


@pytest.mark.django_db
def test_the_dashboard_tells_the_confirmation_about_the_operator_update(otp_client, populate_so_db, create_standard_answer):
    add_version(populate_so_db, create_standard_answer, "UNDE")

    response = login(otp_client, populate_so_db, "regadmin@reg1.lu").get(reverse("securityobjectives"))

    assert response.context["standard_answers"][0].has_operator_draft
    assert 'data-has-operator-draft="true"' in response.content.decode()


@pytest.mark.django_db
def test_the_operator_still_deletes_an_unsubmitted_update(otp_client, populate_so_db, create_standard_answer):
    submitted = populate_so_db["sas"][0]
    draft = add_version(populate_so_db, create_standard_answer, "UNDE")

    delete(login(otp_client, populate_so_db, "opadmin@com1.lu"), draft)

    assert not StandardAnswer.objects.filter(pk=draft.pk).exists()
    assert StandardAnswer.objects.filter(pk=submitted.pk).exists()


@pytest.mark.django_db
def test_the_operator_cannot_delete_a_submitted_declaration(otp_client, populate_so_db):
    submitted = populate_so_db["sas"][0]

    delete(login(otp_client, populate_so_db, "opadmin@com1.lu"), submitted)

    assert StandardAnswer.objects.filter(pk=submitted.pk).exists()


@pytest.mark.django_db
def test_the_access_log_keeps_the_deleted_version_and_records_the_deletion(otp_client, populate_so_db, two_versions):
    previous, latest = two_versions
    create_entry_log(get_user(populate_so_db, "opadmin@com1.lu"), latest, "SUBMIT")
    client = login(otp_client, populate_so_db, "regadmin@reg1.lu")

    delete(client, latest)

    actions = access_log_actions(client, previous)
    assert actions[0] == "DELETE"
    assert "SUBMIT" in actions


@pytest.mark.django_db
def test_the_operator_does_not_see_the_regulator_deletion_in_the_access_log(otp_client, populate_so_db, two_versions):
    previous, latest = two_versions
    delete(login(otp_client, populate_so_db, "regadmin@reg1.lu"), latest)

    actions = access_log_actions(login(otp_client, populate_so_db, "opadmin@com1.lu"), previous)

    assert "DELETE" not in actions


@pytest.mark.django_db
def test_deleting_the_only_version_removes_the_declaration_and_its_log(otp_client, populate_so_db):
    only_version = populate_so_db["sas"][0]
    group = only_version.group
    create_entry_log(get_user(populate_so_db, "opadmin@com1.lu"), only_version, "SUBMIT")

    response = delete(login(otp_client, populate_so_db, "regadmin@reg1.lu"), only_version)

    assert message_texts(response) == ["The security objectives declaration has been deleted."]
    assert not StandardAnswerGroup.objects.filter(pk=group.pk).exists()
    assert not LogStandardAnswer.objects.filter(group_id=group.pk).exists()


@pytest.mark.django_db
def test_the_regulator_user_dashboard_offers_no_delete(otp_client, populate_so_db, regulator_user_with_sectors):
    declaration = populate_so_db["sas"][0]

    content = otp_client(regulator_user_with_sectors).get(reverse("securityobjectives")).content.decode()

    assert str(declaration.public_id) in content
    assert reverse("delete_so_declaration", args=[declaration.public_id]) not in content


@pytest.mark.django_db
def test_the_regulator_admin_dashboard_offers_delete(otp_client, populate_so_db):
    declaration = populate_so_db["sas"][0]

    content = login(otp_client, populate_so_db, "regadmin@reg1.lu").get(reverse("securityobjectives")).content.decode()

    assert reverse("delete_so_declaration", args=[declaration.public_id]) in content


@pytest.mark.django_db
def test_the_dashboard_tells_the_confirmation_whether_a_previous_version_exists(otp_client, populate_so_db, two_versions):
    _, latest = two_versions

    response = login(otp_client, populate_so_db, "regadmin@reg1.lu").get(reverse("securityobjectives"))

    listed = response.context["standard_answers"][0]
    assert listed.pk == latest.pk
    assert listed.has_previous_version
    assert not listed.has_operator_draft


@pytest.mark.django_db
def test_the_retention_script_purges_the_log_of_expired_versions(populate_so_db, two_versions):
    previous, latest = two_versions
    operator = get_user(populate_so_db, "opadmin@com1.lu")
    expired_long_ago = timezone.now() - timedelta(days=so_declarations_cleaning.SECURITY_OBJECTIVE_RETENTION_TIME_IN_DAY + 1)
    StandardAnswer.objects.filter(pk=previous.pk).update(creation_date=expired_long_ago)
    create_entry_log(operator, previous, "SUBMIT")
    orphan = LogStandardAnswer(user=operator, group=previous.group, action="DELETE", role="", entity_name="")
    orphan.save()
    LogStandardAnswer.objects.filter(pk=orphan.pk).update(timestamp=expired_long_ago)
    create_entry_log(operator, latest, "SUBMIT")

    so_declarations_cleaning.run()

    assert list(LogStandardAnswer.objects.values_list("standard_answer_id", flat=True)) == [latest.pk]


@pytest.mark.django_db(transaction=True)
def test_the_migration_links_each_existing_log_entry_to_its_declaration():
    before = ("securityobjectives", "0051_alter_public_id_unique")
    after = ("securityobjectives", "0052_logstandardanswer_group")

    executor = MigrationExecutor(connection)
    executor.migrate([before])
    apps = executor.loader.project_state([before]).apps
    historical_group = apps.get_model("securityobjectives", "StandardAnswerGroup")
    historical_answer = apps.get_model("securityobjectives", "StandardAnswer")
    historical_log = apps.get_model("securityobjectives", "LogStandardAnswer")
    groups = [historical_group.objects.create(group_id=f"LEGACY_{n}") for n in range(2)]
    for group in groups:
        answer = historical_answer.objects.create(group=group, year_of_submission=2026)
        historical_log.objects.create(standard_answer=answer, action="READ")

    try:
        executor = MigrationExecutor(connection)
        executor.migrate([after])
        apps = executor.loader.project_state([after]).apps

        logs = apps.get_model("securityobjectives", "LogStandardAnswer").objects.all()
        assert sorted((log.group_id, log.standard_answer.group_id) for log in logs) == sorted((g.pk, g.pk) for g in groups)
    finally:
        # Going back to `before` also unapplied every later migration; the teardown flush
        # needs the schema the current models describe.
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
