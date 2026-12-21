import datetime as dt

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone

from governanceplatform.models import Company, CompanyUser, Functionality, Regulation, Regulator, RegulatorUser, User
from selfregistration.dashboard import with_dashboard_status
from selfregistration.models import ProcedureReminder, ProcedureTemplate, ProcedureTemplateAnswer, ReminderDelivery, SelfRegistrationEmail
from selfregistration.tasks import process_procedure_reminders

Status = ProcedureTemplateAnswer.Status


@pytest.fixture
def registration(db):
    regulator = Regulator.objects.create(name="Regulator")
    company = Company.objects.create(identifier="SR", name="Operator")
    for admin in (True, False):
        operator = User.objects.create(email=f"op{int(admin)}@example.test")
        CompanyUser.objects.create(user=operator, company=company, approved=True, is_company_administrator=admin)
        user = User.objects.create(
            email=f"reg{int(admin)}@example.test", email_verified=True, accepted_terms=True, accepted_terms_date=timezone.now()
        )
        RegulatorUser.objects.create(user=user, regulator=regulator, is_regulator_administrator=admin)
    functionality = Functionality.objects.create(type="selfregistration", name="Self-registration")
    functionality.roles.set(Group.objects.all())
    regulator.functionalities.add(functionality)
    template = ProcedureTemplate.objects.create(
        name="Annual registration",
        regulator=regulator,
        regulation=Regulation.objects.create(label="NIS2"),
        state=ProcedureTemplate.State.PUBLISHED,
        periodic_update=dt.timedelta(days=365),
    )
    email = SelfRegistrationEmail(regulator=regulator, name="Update")
    email.set_current_language("en")
    email.subject = "Update #REFERENCE#"
    email.content = "#PROCEDURE# #OPERATOR# #DAYS_REMAINING#"
    email.save()
    ProcedureReminder.objects.create(procedure_template=template, days_before=30, email=email)
    return ProcedureTemplateAnswer.objects.create(
        procedure_template=template,
        company=company,
        company_name="Operator",
        status=Status.PASSED,
        submission_date=timezone.now(),
        next_update_deadline=timezone.localdate() + dt.timedelta(days=30),
    )


def test_reminders_sent_once_to_four_roles(registration, mailoutbox):
    process_procedure_reminders()
    process_procedure_reminders()
    assert sorted(m.bcc[0] for m in mailoutbox) == ["op0@example.test", "op1@example.test", "reg0@example.test", "reg1@example.test"]
    assert mailoutbox[0].subject == f"Update {registration.reference}"
    assert "Annual registration Operator 30" in mailoutbox[0].body
    assert ReminderDelivery.objects.filter(status="sent", attempts=1).count() == 4


def test_disabled_and_excluded_recipients(registration, mailoutbox):
    ProcedureReminder.objects.update(notify_operator_admin=False)
    User.objects.filter(email="reg0@example.test").update(is_active=False)
    CompanyUser.objects.filter(is_company_administrator=False).update(approved=False)
    Functionality.objects.update(is_active=False)
    process_procedure_reminders()
    assert not mailoutbox
    Functionality.objects.update(is_active=True)
    process_procedure_reminders()
    assert [m.bcc for m in mailoutbox] == [["reg1@example.test"]]


def test_retry_failed_only(registration, mailoutbox, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr("selfregistration.tasks.send_html_email", lambda *args: False)
        process_procedure_reminders()
    assert ReminderDelivery.objects.filter(status="failed").count() == 4
    process_procedure_reminders()
    assert ReminderDelivery.objects.filter(status="sent", attempts=2).count() == len(mailoutbox) == 4


@pytest.mark.parametrize(
    ("days", "expected"), [(31, Status.PASSED), (30, Status.UPDATE_REQUIRED), (0, Status.UPDATE_REQUIRED), (-1, Status.UPDATE_OVERDUE)]
)
def test_dashboard_thresholds(registration, days, expected):
    registration.next_update_deadline = timezone.localdate() + dt.timedelta(days=days)
    registration.save()
    assert with_dashboard_status(ProcedureTemplateAnswer.objects.all()).get().dashboard_status == expected
    assert ProcedureTemplateAnswer.objects.get().status == Status.PASSED


def test_new_draft_preserves_alert_until_submitted(registration, mailoutbox):
    draft = ProcedureTemplateAnswer.objects.create(
        procedure_template=registration.procedure_template, reference_group=registration.reference_group, company=registration.company
    )
    scope = ProcedureTemplateAnswer.objects.all()
    assert with_dashboard_status(scope, scope).get(pk=draft.pk).dashboard_status == Status.UPDATE_REQUIRED
    process_procedure_reminders()
    assert len(mailoutbox) == 4
    draft.status = Status.UNDER_REVIEW
    draft.submission_date = timezone.now()
    draft.save()
    ProcedureReminder.objects.create(procedure_template=draft.procedure_template, days_before=31, email=SelfRegistrationEmail.objects.get())
    ProcedureReminder.objects.update(configured_at=timezone.now() - dt.timedelta(days=3))
    process_procedure_reminders()
    assert len(mailoutbox) == 4


def test_revision_reminders_and_overdue(registration, mailoutbox):
    registration.status = Status.REVISION_REQUIRED
    registration.revision_deadline = timezone.localdate()
    registration.save()
    ProcedureReminder.objects.update(trigger_event=ProcedureReminder.Event.REVISION, days_before=0)
    process_procedure_reminders()
    assert len(mailoutbox) == 4
    registration.revision_deadline -= dt.timedelta(days=1)
    registration.save()
    assert with_dashboard_status(ProcedureTemplateAnswer.objects.all()).get().dashboard_status == Status.REVISION_OVERDUE


def test_manage_published_reminders_without_editing_template(registration, otp_client):
    template = registration.procedure_template
    client = otp_client(User.objects.get(email="reg1@example.test"))
    url = reverse("admin:selfregistration_reminders", args=[template.reference])
    assert b"reminders-0-days_before" in client.get(url).content
    rule = ProcedureReminder.objects.get()
    data = {
        "name": "Invalid",
        "delay": 99,
        "reminders-TOTAL_FORMS": 1,
        "reminders-INITIAL_FORMS": 1,
        "reminders-0-id": rule.pk,
        "reminders-0-days_before": 7,
        "reminders-0-trigger_event": rule.trigger_event,
        "reminders-0-email": rule.email_id,
        "reminders-0-notify_operator_user": "on",
        "reminders-0-active": "on",
        "_save": "Save",
    }
    assert client.post(url, data).status_code == 302
    rule.refresh_from_db()
    assert rule.days_before == 7 and not rule.notify_regulator_admin
    assert ProcedureTemplate.objects.get().last_update == template.last_update
    other = ProcedureTemplate.objects.create(regulator=Regulator.objects.create(), regulation=template.regulation)
    assert client.get(reverse("admin:selfregistration_reminders", args=[other.reference])).status_code == 404


def test_regulator_dashboard_group(registration, otp_client):
    client = otp_client(User.objects.get(email="reg1@example.test"))
    response = client.get(reverse("selfregistration"), {"group": "update", "status": "UPDATE_REQUIRED"})
    assert registration.reference in response.content.decode()
    assert b"Update required" in response.content
    assert ("update", "Update", 1) in response.context["status_groups"]


def test_email_admin_scopes_regulator_and_renders_help(registration, otp_client):
    client = otp_client(User.objects.get(email="reg1@example.test"))
    url = reverse("admin:selfregistration_selfregistrationemail_add") + "?language=en"
    assert b"#DAYS_REMAINING#" in client.get(url).content
    data = {"name": "Test", "subject": "Subject", "content": "Body", "en": "", "_save": "Save"}
    assert client.post(url, dict(data, regulator=Regulator.objects.create().pk)).status_code == 200
    assert client.post(url, dict(data, regulator=registration.procedure_template.regulator_id)).status_code == 302
    assert SelfRegistrationEmail.objects.get(name="Test").content == "Body"


def test_approval_starts_new_period(registration, otp_client):
    client = otp_client(User.objects.get(email="reg1@example.test"))
    registration.status = Status.UNDER_REVIEW
    registration.next_update_deadline = None
    registration.save()
    url = reverse("selfregistration_procedure", args=[registration.public_id])
    assert client.post(url, {"review_status": "PASSED"}).status_code == 302
    registration.refresh_from_db()
    assert registration.next_update_deadline == timezone.localdate() + dt.timedelta(days=365)


def test_late_run_only_sends_latest_eligible_threshold(registration, mailoutbox):
    registration.next_update_deadline = timezone.localdate() + dt.timedelta(days=6)
    registration.save()
    process_procedure_reminders()
    assert not mailoutbox
    rule = ProcedureReminder.objects.create(
        procedure_template=registration.procedure_template,
        days_before=7,
        email=SelfRegistrationEmail.objects.get(),
        notify_operator_admin=False,
    )
    # Simulate downtime across both thresholds. The operator admin is eligible only for the earlier reminder.
    ProcedureReminder.objects.update(configured_at=timezone.now() - dt.timedelta(days=31))
    process_procedure_reminders()
    assert len(mailoutbox) == 4
    assert ReminderDelivery.objects.filter(reminder=rule).count() == 3
    assert ReminderDelivery.objects.exclude(reminder=rule).values_list("recipient__email", flat=True).get() == "op1@example.test"


def test_personal_registration_only_notifies_creator_on_operator_side(registration, mailoutbox):
    registration.company = None
    registration.created_by = User.objects.get(email="op0@example.test")
    registration.save()
    ProcedureReminder.objects.update(notify_regulator_user=False, notify_regulator_admin=False)
    process_procedure_reminders()
    assert [m.bcc for m in mailoutbox] == [["op0@example.test"]]


def test_archived_edition_keeps_active_reminders(registration, mailoutbox):
    ProcedureTemplate.objects.update(state=ProcedureTemplate.State.ARCHIVED)
    process_procedure_reminders()
    assert len(mailoutbox) == 4


def test_overdue_without_reminder(registration, mailoutbox):
    ProcedureReminder.objects.update(active=False)
    registration.next_update_deadline = timezone.localdate() - dt.timedelta(days=1)
    registration.save()
    process_procedure_reminders()
    assert not mailoutbox
    assert with_dashboard_status(ProcedureTemplateAnswer.objects.all()).get().dashboard_status == Status.UPDATE_OVERDUE


def test_approval_log_backfill(registration):
    from importlib import import_module

    from django.apps import apps

    from selfregistration.models import LogProcedureAnswer

    approved = timezone.now() - dt.timedelta(days=100)
    LogProcedureAnswer.objects.create(
        procedure_answer=registration, reference_group=registration.reference_group, timestamp=approved, action="REVIEW STATUS: PASSED"
    )
    ProcedureTemplateAnswer.objects.update(next_update_deadline=None)
    import_module("selfregistration.migrations.0011_backfill_update_deadlines").backfill(apps, None)
    registration.refresh_from_db()
    assert registration.next_update_deadline == timezone.localdate(approved) + dt.timedelta(days=365)


def test_reminder_form_rejects_foreign_email(registration, otp_client):
    template = registration.procedure_template
    client = otp_client(User.objects.get(email="reg1@example.test"))
    email = SelfRegistrationEmail.objects.create(regulator=Regulator.objects.create(), name="Foreign")
    url = reverse("admin:selfregistration_reminders", args=[template.reference])
    data = {
        "reminders-TOTAL_FORMS": 1,
        "reminders-INITIAL_FORMS": 0,
        "reminders-0-days_before": 5,
        "reminders-0-trigger_event": "REVISION",
        "reminders-0-email": email.pk,
        "reminders-0-notify_operator_user": "on",
        "reminders-0-active": "on",
        "_save": "Save",
    }
    assert client.post(url, data).status_code == 200
    assert not ProcedureReminder.objects.filter(email=email).exists()
    data["reminders-0-email"] = ProcedureReminder.objects.get().email_id
    assert client.post(url, data).status_code == 302
    assert template.reminders.count() == 2


def test_multilingual_message_escapes_operator_name(registration, mailoutbox, settings):
    settings.LANGUAGES = [("en", "English"), ("fr", "French")]
    email = SelfRegistrationEmail.objects.get()
    email.set_current_language("fr")
    email.subject = "Rappel"
    email.content = "Échéance #DEADLINE# pour #OPERATOR#"
    email.save()
    registration.company_name = "<b>Operator</b>"
    registration.save()
    process_procedure_reminders()
    body = mailoutbox[0].body
    assert "Annual registration" in body and "Échéance" in body
    assert "#DEADLINE#" not in body
    assert "&lt;b&gt;Operator&lt;/b&gt;" in body


def test_regulator_user_cannot_manage_reminders(registration, otp_client):
    client = otp_client(User.objects.get(email="reg0@example.test"))
    url = reverse("admin:selfregistration_reminders", args=[registration.procedure_template.reference])
    assert client.get(url).status_code in (302, 403, 404)


def test_removing_schedule_preserves_delivery_history(registration, mailoutbox):
    process_procedure_reminders()
    ProcedureReminder.objects.get().delete()
    process_procedure_reminders()
    assert ReminderDelivery.objects.filter(reminder=None, status="sent").count() == len(mailoutbox) == 4


def test_retry_limit(registration, monkeypatch):
    monkeypatch.setattr("selfregistration.tasks.send_html_email", lambda *args: False)
    for _ in range(4):
        process_procedure_reminders()
    assert ReminderDelivery.objects.filter(status="failed", attempts=3).count() == 4


@pytest.mark.django_db(transaction=True)
def test_concurrent_workers_send_once(registration, mailoutbox):
    from concurrent.futures import ThreadPoolExecutor

    from django.db import connections

    def run():
        try:
            process_procedure_reminders()
        finally:
            connections.close_all()

    # Separate connections exercise the delivery lock and uniqueness constraint used by overlapping Celery runs.
    with ThreadPoolExecutor(max_workers=2) as pool:
        workers = [pool.submit(run) for _ in range(2)]
        for worker in workers:
            worker.result(timeout=30)
    assert len(mailoutbox) == ReminderDelivery.objects.count() == 4


def test_periodic_reminder_requires_period_and_recipient(registration):
    from django.core.exceptions import ValidationError

    rule = ProcedureReminder.objects.get()
    rule.notify_operator_admin = rule.notify_operator_user = False
    rule.notify_regulator_admin = rule.notify_regulator_user = False
    with pytest.raises(ValidationError, match="recipient role"):
        rule.full_clean()
    rule.notify_operator_user = True
    rule.procedure_template.periodic_update = None
    with pytest.raises(ValidationError, match="positive update period"):
        rule.full_clean()


def test_template_links_to_schedule_after_publication(registration, otp_client):
    template = registration.procedure_template
    client = otp_client(User.objects.get(email="reg1@example.test"))
    form = client.get(reverse("admin:selfregistration_proceduretemplate_change", args=[template.pk]) + "?language=en")
    assert not form.context["has_change_permission"]
    assert reverse("admin:selfregistration_reminders", args=[template.reference]) in form.content.decode()
    add = client.get(reverse("admin:selfregistration_proceduretemplate_add") + "?language=en")
    assert b"365 00:00:00" in add.content


def test_new_approval_rearms_reminders(registration, mailoutbox):
    process_procedure_reminders()
    updated = ProcedureTemplateAnswer.objects.create(
        procedure_template=registration.procedure_template,
        reference_group=registration.reference_group,
        company=registration.company,
        status=Status.UNDER_REVIEW,
        submission_date=timezone.now(),
    )
    registration.reminderdelivery_set.update(status="failed")
    process_procedure_reminders()
    assert len(mailoutbox) == 4
    updated.status = Status.PASSED
    updated.next_update_deadline = registration.next_update_deadline
    updated.save()
    process_procedure_reminders()
    assert len(mailoutbox) == 8
    assert updated.reminderdelivery_set.filter(status="sent").count() == 4
