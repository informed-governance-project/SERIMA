import datetime as dt

from celery import shared_task
from django.db import transaction
from django.db.models import Max, OuterRef, Prefetch, Q, Subquery
from django.utils import timezone, translation

from governanceplatform.email import is_valid_email, send_html_email
from governanceplatform.models import CompanyUser, Functionality, RegulatorUser, User
from governanceplatform.tasks import store_async_pdf

from .access_control import SUBMISSION_ORDER
from .email import ReminderContext, render_reminder
from .models import ProcedureReminder, ProcedureTemplate, ProcedureTemplateAnswer, ReminderDelivery
from .pdf_generation import get_pdf_report

MAX_REMINDER_ATTEMPTS = 3


@shared_task(bind=True)
def generate_selfregistration_pdf_task(self, answer_ids: list[int], version: int | None, language: str) -> None:
    with translation.override(language):
        report = get_pdf_report(answer_ids, version)
    store_async_pdf(self.request.id, report)


def _reminder_recipients(answer: ProcedureTemplateAnswer, reminder: ProcedureReminder, roles: set[str]) -> list[User]:
    recipients = []
    # Prefetching excludes ineligible accounts. The admin flag is specific to each organisation.
    for link in answer.procedure_template.regulator.regulatoruser_set.all():
        if link.is_regulator_administrator:
            if reminder.notify_regulator_admin and "RegulatorAdmin" in roles:
                recipients.append(link.user)
        elif reminder.notify_regulator_user and "RegulatorUser" in roles:
            recipients.append(link.user)

    if answer.company:
        for member in answer.company.companyuser_set.all():
            if member.is_company_administrator:
                if reminder.notify_operator_admin and "OperatorAdmin" in roles:
                    recipients.append(member.user)
            elif reminder.notify_operator_user and "OperatorUser" in roles:
                recipients.append(member.user)
    elif (creator := answer.created_by) and creator.is_active:
        # Individual applications have no company membership. Only their author can see them.
        if reminder.notify_operator_admin and "OperatorAdmin" in roles and creator.in_group("OperatorAdmin"):
            recipients.append(creator)
        elif reminder.notify_operator_user and any(creator.in_group(role) for role in roles & {"IncidentUser", "OperatorUser"}):
            recipients.append(creator)
    return recipients


@shared_task
def process_procedure_reminders() -> None:
    today = timezone.localdate()
    roles = set(Functionality.objects.filter(type="selfregistration", is_active=True).values_list("roles__name", flat=True))
    roles.discard(None)
    if not roles:
        return
    operators = (
        CompanyUser.objects.filter(approved=True, user__is_active=True, user__groups__name__in=roles & {"OperatorAdmin", "OperatorUser"})
        .select_related("user")
        .distinct()
    )
    regulators = (
        RegulatorUser.objects.filter(user__is_active=True, user__groups__name__in=roles & {"RegulatorAdmin", "RegulatorUser"})
        .select_related("user")
        .distinct()
    )
    completed = ReminderDelivery.objects.filter(Q(status=ReminderDelivery.Status.SENT) | Q(attempts__gte=MAX_REMINDER_ATTEMPTS))
    status = ProcedureTemplateAnswer.Status
    # A newer submission cancels reminders, while a draft keeps them active.
    submitted = ProcedureTemplateAnswer.objects.exclude(status=status.UNSUBMITTED)
    latest = submitted.filter(reference_group=OuterRef("reference_group")).order_by(*SUBMISSION_ORDER).values("pk")[:1]
    reminders = (
        ProcedureReminder.objects.filter(active=True)
        .select_related("email")
        .prefetch_related("email__translations")
        .order_by("days_before")
    )
    for event, decision, field in (
        (ProcedureReminder.Event.PERIODIC_UPDATE, status.PASSED, "next_update_deadline"),
        (ProcedureReminder.Event.REVISION, status.REVISION_REQUIRED, "revision_deadline"),
    ):
        rules = reminders.filter(trigger_event=event)
        maximum = rules.aggregate(days=Max("days_before"))["days"]
        if maximum is None:
            continue
        # Bound the scan by the largest lead time across templates. Each edition applies its own offsets below.
        horizon = today + dt.timedelta(days=min(maximum, (dt.date.max - today).days))
        answers = (
            submitted.filter(
                pk=Subquery(latest),
                status=decision,
                procedure_template__regulator__functionalities__type="selfregistration",
                procedure_template_id__in=rules.values("procedure_template_id"),
                **{f"{field}__range": (today, horizon)},
            )
            # Archived editions can still have registrations awaiting an update or a correction.
            .exclude(procedure_template__state=ProcedureTemplate.State.DRAFT)
            .select_related("company", "created_by", "procedure_template__regulator", "procedure_template__regulation")
            .prefetch_related(
                "created_by__groups",
                Prefetch("company__companyuser_set", queryset=operators),
                Prefetch("procedure_template__regulator__regulatoruser_set", queryset=regulators),
                Prefetch("reminderdelivery_set", queryset=completed, to_attr="completed_deliveries"),
                Prefetch("procedure_template__reminders", queryset=rules, to_attr="active_rules"),
                "procedure_template__translations",
                "procedure_template__regulator__translations",
                "procedure_template__regulation__translations",
            )
        )
        for answer in answers.iterator(chunk_size=100):
            deadline = getattr(answer, field)
            remaining = (deadline - today).days
            completed_pairs = {(item.reminder_id, item.recipient_id) for item in answer.completed_deliveries if item.deadline == deadline}
            handled = set()
            for rule in answer.procedure_template.active_rules:
                # Catch up on missed runs only if the threshold fell on or after the last schedule change.
                if rule.days_before < remaining or rule.days_before > (deadline - timezone.localdate(rule.configured_at)).days:
                    continue
                if rule.email.regulator_id != answer.procedure_template.regulator_id:
                    continue
                # Most recent threshold first: after downtime catch up once per recipient.
                message = None
                for user in _reminder_recipients(answer, rule, roles):
                    if user.pk in handled or not is_valid_email(user.email):
                        continue
                    # Even a completed delivery must suppress older reminders for this recipient during catch-up.
                    handled.add(user.pk)
                    if (rule.pk, user.pk) in completed_pairs:
                        continue
                    with transaction.atomic():
                        # A new submission or a schedule edit may have invalidated the prefetched data since the batch started.
                        if not answers.filter(
                            pk=answer.pk,
                            procedure_template__reminders=rule,
                            procedure_template__reminders__configured_at=rule.configured_at,
                            **{field: deadline},
                        ).exists():
                            break
                        # Uniqueness handles concurrent creation. Lock the row through the send so a second worker sees the result.
                        delivery, _ = ReminderDelivery.objects.select_for_update().get_or_create(
                            reminder=rule,
                            procedure_answer=answer,
                            recipient=user,
                            deadline=deadline,
                        )
                        if delivery.status == ReminderDelivery.Status.SENT or delivery.attempts >= MAX_REMINDER_ATTEMPTS:
                            continue
                        if message is None:
                            message = render_reminder(rule.email, ReminderContext(answer, deadline, remaining))
                        sent = send_html_email(*message, [user.email])
                        delivery.attempts += 1
                        delivery.status = ReminderDelivery.Status.SENT if sent else ReminderDelivery.Status.FAILED
                        delivery.sent_at = timezone.now() if sent else None
                        delivery.save(update_fields=["attempts", "status", "sent_at"])
