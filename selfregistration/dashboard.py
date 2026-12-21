from django.db.models import Case, CharField, DateField, ExpressionWrapper, F, OuterRef, QuerySet, Subquery, Value, When
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .access_control import SUBMISSION_ORDER
from .models import ProcedureReminder, ProcedureTemplateAnswer

Status = ProcedureTemplateAnswer.Status

STATUS_LEGEND = (
    (
        "draft",
        _("Blue · Draft"),
        _("Operator only, not yet submitted"),
        ((Status.UNSUBMITTED, "ico-unsubmitted", _("Latest version not submitted, deadline not passed. Operator view only.")),),
    ),
    (
        "review",
        _("Grey · Regulator to act"),
        _("Submitted, awaiting review"),
        (
            (Status.UNDER_REVIEW, "ico-under_review", _("Submitted on time, not yet reviewed.")),
            (Status.LATE_SUBMISSION, "ico-late_under_review", _("Submitted after the deadline, not yet reviewed.")),
            (Status.DEREGISTRATION_REQUESTED, "ico-deregistration", _("Deregistration request awaiting review.")),
        ),
    ),
    (
        "passed",
        _("Green · Up to date"),
        _("Reviewed OK"),
        (
            (Status.PASSED, "ico-passed", _("Submitted and reviewed OK.")),
            (Status.DEREGISTERED, "ico-deregistration", _("Deregistration reviewed OK. Kept read-only for traceability.")),
        ),
    ),
    (
        "action",
        _("Red · Operator to act or refused"),
        _("Reviewed NOK, overdue or refused"),
        (
            (
                Status.SUBMISSION_OVERDUE,
                "ico-submission_overdue",
                _("Latest version not submitted and deadline passed. Operator view only."),
            ),
            (Status.REFUSED, "ico-failed", _("Data correct, but the entity does not have to register.")),
            (Status.REVISION_REQUIRED, "ico-revision-required", _("Reviewed NOK, corrections requested.")),
            (Status.REVISION_OVERDUE, "ico-revision-overdue", _("Corrections not submitted by the regulator’s deadline.")),
            (Status.DEREGISTERED_REFUSED, "ico-deregistration-refused", _("Deregistration request refused by the regulator.")),
            (Status.UPDATE_OVERDUE, "ico-update-overdue", _("Requested update not submitted by the deadline.")),
        ),
    ),
    (
        "update",
        _("Orange · Update requested"),
        _("Reviewed OK, updated data required"),
        ((Status.UPDATE_REQUIRED, "ico-update-required", _("The registration is due for an update.")),),
    ),
)

STATUS_APPEARANCES: dict[str, tuple[str, str]] = {
    status: (tone, icon) for tone, _, _, entries in STATUS_LEGEND for status, icon, _ in entries
}

# The keys are the dashboard's sortable columns; last_update is the default order and has no column.
ALLOWED_SORT_FIELDS: dict[str, dict[str, str]] = {
    "last_update": {"field": "last_update", "type": "datetime"},
    "status": {"field": "dashboard_status", "type": "string"},
    "creation_date": {"field": "creation_date", "type": "datetime"},
    "operator": {"field": "company_name", "type": "string"},
    "procedure": {"field": "procedure_template__translations__name", "type": "string"},
    "regulator": {"field": "procedure_template__regulator__translations__name", "type": "string"},
    "regulation": {"field": "procedure_template__regulation__translations__label", "type": "string"},
    "reference": {"field": "reference", "type": "string"},
}

# The regulator's status groups, keyed by the tone of STATUS_APPEARANCES; "" shows every status.
STATUS_GROUPS = (
    ("", _("All")),
    ("review", _("To review")),
    ("action", _("Operator side")),
    ("update", _("Update")),
    ("passed", _("Up to date")),
)


def with_dashboard_status(answers: QuerySet, scope: QuerySet | None = None) -> QuerySet:
    """Keep the review decision intact, even when the next update is due."""
    today = timezone.localdate()
    # The largest lead time triggers the first alert, even if the email worker has not run yet.
    thresholds = ProcedureReminder.objects.filter(
        procedure_template_id=OuterRef("procedure_template_id"), active=True, trigger_event=ProcedureReminder.Event.PERIODIC_UPDATE
    ).order_by("-days_before")
    # PostgreSQL date - integer is a date, including across daylight saving changes.
    first_alert = ExpressionWrapper(F("next_update_deadline") - Subquery(thresholds.values("days_before")[:1]), output_field=DateField())
    # An overdue deadline takes precedence over any reminder and still applies when all reminders are disabled.
    alert = Case(
        When(status=Status.PASSED, next_update_deadline__lt=today, then=Value(Status.UPDATE_OVERDUE)),
        When(status=Status.PASSED, first_alert__lte=today, then=Value(Status.UPDATE_REQUIRED)),
        When(status=Status.REVISION_REQUIRED, revision_deadline__lt=today, then=Value(Status.REVISION_OVERDUE)),
        When(status=Status.REVISION_REQUIRED, then=F("status")),
        output_field=CharField(),
    )
    deadline = Case(
        When(status=Status.PASSED, then=F("next_update_deadline")),
        When(status=Status.REVISION_REQUIRED, then=F("revision_deadline")),
    )
    if scope is not None:
        # A newer draft is visible only to the applicant and does not discharge the previous obligation.
        latest = (
            scope.filter(reference_group=OuterRef("reference_group"))
            .exclude(status=Status.UNSUBMITTED)
            .order_by(*SUBMISSION_ORDER)
            .alias(first_alert=first_alert)
            .annotate(alert=alert, deadline=deadline)
        )
        alert = Case(When(status=Status.UNSUBMITTED, then=Subquery(latest.values("alert")[:1])), default=alert)
        deadline = Case(When(status=Status.UNSUBMITTED, then=Subquery(latest.values("deadline")[:1])), default=deadline)
    # Only the displayed status changes. Register and deregistration actions still rely on the stored review decision.
    return answers.alias(first_alert=first_alert).annotate(dashboard_status=Coalesce(alert, "status"), deadline=deadline)
