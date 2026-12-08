from django.utils.translation import gettext_lazy as _

from .models import ProcedureTemplateAnswer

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
        _("Reviewed OK, regulator asks for updated data"),
        ((Status.UPDATE_REQUIRED, "ico-update-required", _("The regulator requests an update of a submitted registration.")),),
    ),
)

STATUS_APPEARANCES: dict[str, tuple[str, str]] = {
    status: (tone, icon) for tone, _, _, entries in STATUS_LEGEND for status, icon, _ in entries
}

# The keys are the dashboard's sortable columns; last_update is the default order and has no column.
ALLOWED_SORT_FIELDS: dict[str, dict[str, str]] = {
    "last_update": {"field": "last_update", "type": "datetime"},
    "status": {"field": "status", "type": "string"},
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
