import os
import uuid

from colorfield.fields import ColorField
from django.conf import settings
from django.db import models, transaction
from django.db.models import Deferrable, QuerySet
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from parler.models import TranslatableModel, TranslatedFields

from governanceplatform.globals import EXPORT_STATUS
from governanceplatform.helpers import build_crockford_token
from governanceplatform.models import Sector

from .globals import (
    REFERENCE_PREFIX,
    SO_ACTIONS_LABEL,
    SO_DECLARATION_COLUMNS,
    SO_EXPORT_DIRECTORY,
    SO_SCORE_DISPLAY,
    STANDARD_ANSWER_REVIEW_STATUS,
)


# Maturity level : define a matury (e.g. sophisticated)
class MaturityLevel(TranslatableModel):
    translations = TranslatedFields(
        label=models.CharField(verbose_name=_("Label"), max_length=255),
    )
    level = models.IntegerField(verbose_name=_("Level"), default=0)
    standard = models.ForeignKey(
        "Standard",
        on_delete=models.CASCADE,
    )
    color = ColorField(
        default="#FFFFFF",
        verbose_name=_("Color"),
        help_text=_("Color used in reporting module (hexadecimal format)"),
    )
    # name of the regulator who create the object
    creator_name = models.CharField(
        verbose_name=_("Creator name"),
        max_length=255,
        blank=True,
        default=None,
        null=True,
    )
    creator = models.ForeignKey(
        "governanceplatform.regulator",
        verbose_name=_("Creator"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        default=None,
    )

    def is_in_use(self) -> bool:
        """Maturity levels stay editable; they are referenced by label, not consumed."""
        return False

    def __str__(self):
        return self.label if self.label is not None else ""

    class Meta:
        verbose_name_plural = _("Maturity levels")
        verbose_name = _("Maturity level")
        constraints = [
            models.UniqueConstraint(
                fields=["level", "standard"],
                name="level_standard",
                deferrable=Deferrable.DEFERRED,
            ),
        ]


# Domain : To categorize the security objectives
class Domain(TranslatableModel):
    translations = TranslatedFields(
        label=models.CharField(verbose_name=_("Label"), max_length=255),
    )
    position = models.IntegerField(verbose_name=_("Position"), default=0)
    standard = models.ForeignKey(
        "Standard",
        verbose_name=_("Standard"),
        on_delete=models.CASCADE,
    )
    # name of the regulator who create the object
    creator_name = models.CharField(
        verbose_name=_("Creator name"),
        max_length=255,
        blank=True,
        default=None,
        null=True,
    )
    creator = models.ForeignKey(
        "governanceplatform.regulator",
        verbose_name=_("Creator"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        default=None,
    )

    def is_in_use(self) -> bool:
        return SecurityMeasureAnswer.objects.filter(security_measure__security_objective__domain=self).exists()

    def __str__(self):
        return self.label if self.label is not None else ""

    # override save, when we change the standard all the SOs under the domain
    # must be unlinked from the previous standard
    def save(self, *args, **kwargs):
        if not self.pk:
            super().save(*args, **kwargs)
            return

        old_standard_id = Domain.objects.values_list("standard_id", flat=True).get(pk=self.pk)

        super().save(*args, **kwargs)
        if (self.standard is not None and old_standard_id != self.standard.id) or (self.standard is None and old_standard_id is not None):
            SecurityObjectivesInStandard.objects.filter(security_objective__domain=self).delete()

    class Meta:
        verbose_name_plural = _("Domains")
        verbose_name = _("Domain")
        ordering = ["position"]


# SecurityObjective (SO)
class SecurityObjective(TranslatableModel, models.Model):
    translations = TranslatedFields(
        objective=models.CharField(
            verbose_name=_("Objective"),
            max_length=255,
        ),
        description=models.TextField(verbose_name=_("Description")),
    )
    unique_code = models.CharField(
        verbose_name=_("Unique code"),
        max_length=255,
    )
    # when we want to delete a SO we need to check if it has been answered if yes, archived instead of delete
    is_archived = models.BooleanField(default=False, verbose_name=_("is archived"))
    domain = models.ForeignKey(
        Domain,
        verbose_name=_("Domain"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        default=None,
        related_name="securityobjective",
    )
    # name of the regulator who create the object
    creator_name = models.CharField(
        verbose_name=_("Creator name"),
        max_length=255,
        blank=True,
        default=None,
        null=True,
    )
    creator = models.ForeignKey(
        "governanceplatform.regulator",
        verbose_name=_("Creator"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        default=None,
    )

    # override save, when we change the standard all the SOs under the domain
    # must be unlinked from the previous standard
    def save(self, *args, **kwargs):
        if not self.pk:
            super().save(*args, **kwargs)
            return

        old_domain_id = SecurityObjective.objects.values_list("domain_id", flat=True).get(pk=self.pk)

        super().save(*args, **kwargs)
        if (self.domain is not None and old_domain_id != self.domain.id) or (self.domain is None and old_domain_id is not None):
            old_domain = None
            if old_domain_id:
                old_domain = Domain.objects.get(pk=old_domain_id)
            if old_domain and self.domain and (old_domain.standard.id == self.domain.standard.id):
                return
            SecurityObjectivesInStandard.objects.filter(security_objective=self).delete()

    class Meta:
        verbose_name_plural = _("Security Objectives")
        verbose_name = _("Security Objective")
        constraints = [
            models.UniqueConstraint(
                fields=["unique_code", "creator"],
                name="Unique_unique_code",
                deferrable=Deferrable.DEFERRED,
            ),
        ]

    def is_in_use(self) -> bool:
        return SecurityMeasureAnswer.objects.filter(security_measure__security_objective=self).exists()

    def __str__(self):
        objective_translation = self.safe_translation_getter("objective", any_language=True)
        return f"{self.unique_code}:{objective_translation}" or ""


# Email sent from regulator to operator
class SecurityObjectiveEmail(TranslatableModel, models.Model):
    translations = TranslatedFields(
        subject=models.CharField(
            verbose_name=_("Subject"),
            max_length=255,
        ),
        content=models.TextField(
            verbose_name=_("Content"),
        ),
    )
    name = models.CharField(verbose_name=_("Name"), max_length=255)
    # name of the regulator who create the object
    creator_name = models.CharField(
        verbose_name=_("Creator name"),
        max_length=255,
        blank=True,
        default=None,
        null=True,
    )
    creator = models.ForeignKey(
        "governanceplatform.regulator",
        verbose_name=_("Creator"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        default=None,
    )

    def is_in_use(self) -> bool:
        """Email templates stay editable; the admin revises the wording in place."""
        return False

    def __str__(self):
        return self.name or ""

    class Meta:
        verbose_name_plural = _("Email templates")
        verbose_name = _("Email template")


# Standard : A group of security objectives
class Standard(TranslatableModel):
    translations = TranslatedFields(
        label=models.CharField(verbose_name=_("Label"), max_length=255),
        description=models.TextField(verbose_name=_("Description"), blank=True, default=None, null=True),
        maturity_level_label=models.CharField(verbose_name=_("Maturity Level label"), max_length=255, blank=True, default=""),
        security_measure_label=models.CharField(verbose_name=_("Security Measure label"), max_length=255, blank=True, default=""),
        evidence_label=models.CharField(verbose_name=_("Evidence label"), max_length=255, blank=True, default=""),
        is_implemented_label=models.CharField(verbose_name=_("Measure Implemented? label"), max_length=255, blank=True, default=""),
        justification_label=models.CharField(verbose_name=_("Justification label"), max_length=255, blank=True, default=""),
        review_comment_label=models.CharField(verbose_name=_("Review Comment label"), max_length=255, blank=True, default=""),
        actions_label=models.CharField(verbose_name=_("Planned Measures label"), max_length=255, blank=True, default=""),
    )
    active = models.BooleanField(
        verbose_name=_("Active"),
        default=True,
    )
    show_maturity_level_column = models.BooleanField(verbose_name=_("Show"), default=True)
    show_evidence_column = models.BooleanField(verbose_name=_("Show"), default=True)
    show_review_comment_column = models.BooleanField(verbose_name=_("Show"), default=True)
    show_justification_column = models.BooleanField(verbose_name=_("Show"), default=True)
    show_actions = models.BooleanField(verbose_name=_("Show"), default=True)
    justification_mandatory = models.BooleanField(verbose_name=_("Mandatory"), default=True)
    actions_mandatory = models.BooleanField(verbose_name=_("Mandatory"), default=True)
    score_display = models.CharField(
        verbose_name=_("Score"),
        max_length=5,
        choices=SO_SCORE_DISPLAY,
        default=SO_SCORE_DISPLAY[0][0],
    )
    regulator = models.ForeignKey(
        "governanceplatform.regulator",
        verbose_name=_("Regulator"),
        on_delete=models.CASCADE,
    )
    regulation = models.ForeignKey(
        "governanceplatform.regulation",
        verbose_name=_("Regulation"),
        on_delete=models.CASCADE,
    )
    security_objectives = models.ManyToManyField(
        SecurityObjective,
        verbose_name=_("Security objectives"),
        through="SecurityObjectivesInStandard",
    )
    # email
    submission_email = models.ForeignKey(
        SecurityObjectiveEmail,
        verbose_name=_("Submission e-mail"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        default=None,
        related_name="security_objective_submission_email",
    )
    security_objective_status_changed_email = models.ForeignKey(
        SecurityObjectiveEmail,
        verbose_name=_("Email for status change"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        default=None,
        related_name="security_objective_status_changed_email",
    )
    security_objective_closure_email = models.ForeignKey(
        SecurityObjectiveEmail,
        verbose_name=_("Email for closure"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        default=None,
        related_name="security_objective_closure_email",
    )

    def get_column_config(self) -> dict[str, dict[str, str | bool]]:
        """Labels and visibility of the declaration table columns for this standard.

        Only the active language is consulted, so a label filled in for one
        language does not leak into another; an empty one falls back to the
        translated default instead.
        """
        config = {}
        for key, column in SO_DECLARATION_COLUMNS.items():
            custom_label = self.safe_translation_getter(f"{key}_label", any_language=False)
            visible = getattr(self, f"show_{key}_column") if column.get("toggleable") else True
            config[key] = {"label": custom_label or column["label"], "visible": visible}
        return config

    def get_actions_config(self) -> dict[str, str | bool]:
        """Label and obligation of the planned measures row."""
        custom_label = self.safe_translation_getter("actions_label", any_language=False)
        return {
            "label": custom_label or SO_ACTIONS_LABEL,
            "visible": self.show_actions,
            # A row nobody can fill cannot be one they must fill.
            "mandatory": self.actions_mandatory and self.show_actions,
        }

    def get_score_display_config(self) -> dict[str, bool]:
        """Whether the security objective score is shown, and whether its maximum is."""
        return {
            "visible": self.score_display != "NONE",
            "with_maximum": self.score_display == "FULL",
        }

    def delete(self, *args, **kwargs):
        with transaction.atomic():
            # fetch SOs before deletion
            security_objectives = SecurityObjective.objects.filter(standard_link__standard=self)
            security_objectives.delete()
            super().delete(*args, **kwargs)

    def is_in_use(self) -> bool:
        return StandardAnswer.objects.filter(standard=self).exists()

    def __str__(self):
        label_translation = self.safe_translation_getter("label", any_language=True)
        if label_translation:
            return label_translation

        fallback_languages = self.get_fallback_languages() or []

        if fallback_languages:
            label_translation = self.get_translation(fallback_languages[0]).label
        return label_translation or ""

    class Meta:
        verbose_name_plural = _("Standards")
        verbose_name = _("Standard")


class SecurityObjectivesInStandard(models.Model):
    security_objective = models.OneToOneField(
        SecurityObjective,
        verbose_name=_("Security Objective"),
        on_delete=models.CASCADE,
        related_name="standard_link",
    )
    standard = models.ForeignKey(
        Standard,
        on_delete=models.CASCADE,
        related_name="security_objectives_set",
    )
    position = models.IntegerField(verbose_name=_("Position"), default=0)
    priority = models.IntegerField(verbose_name=_("Priority"), default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["security_objective", "standard"],
                name="unique_security_objective_per_standard",
            ),
        ]
        ordering = ["position"]

    def __str__(self):
        return str(self.security_objective)


# link between security measure, SO and maturity
class SecurityMeasure(TranslatableModel):
    security_objective = models.ForeignKey(
        SecurityObjective,
        verbose_name=_("Security Objective"),
        on_delete=models.CASCADE,
    )
    maturity_level = models.ForeignKey(MaturityLevel, verbose_name=_("Level"), on_delete=models.SET_NULL, null=True)
    translations = TranslatedFields(
        description=models.TextField(verbose_name=_("Description")),
        evidence=models.TextField(verbose_name=_("Evidence")),
    )
    position = models.IntegerField(verbose_name=_("Position"), default=0)
    # when we want to delete a Security Measure we need to check if it has been answered if yes, archived instead of delete
    is_archived = models.BooleanField(default=False, verbose_name=_("is archived"))

    # name of the regulator who create the object
    creator_name = models.CharField(
        verbose_name=_("Creator name"),
        max_length=255,
        blank=True,
        default=None,
        null=True,
    )
    creator = models.ForeignKey(
        "governanceplatform.regulator",
        verbose_name=_("Creator"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        default=None,
    )

    def is_in_use(self) -> bool:
        return SecurityMeasureAnswer.objects.filter(security_measure=self).exists()

    def __str__(self):
        return self.description if self.description is not None else ""

    class Meta:
        verbose_name_plural = _("Security Measures")
        verbose_name = _("Security Measure")


# A group of StandardAnswer to have the versionning functionnality
def generate_standard_answer_group_id() -> str:
    while True:
        group_id = f"{REFERENCE_PREFIX}{build_crockford_token()}"
        if not StandardAnswerGroup.objects.filter(group_id=group_id).exists():
            return group_id


class StandardAnswerGroup(models.Model):
    notification_date = models.DateTimeField(verbose_name=_("Notification date"), default=timezone.now)
    # we save the company
    company = models.ForeignKey(
        "governanceplatform.Company",
        verbose_name=_("Company"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        default=None,
    )
    # Group ids issued before the switch to opaque tokens spell out an operator, a
    # framework and its sectors, a number and a year, which is why the column is not
    # narrowed to the 8 characters a token needs.
    group_id = models.CharField(
        max_length=39,
        unique=True,
        default=generate_standard_answer_group_id,
        verbose_name=_("Group ID"),
    )
    # Identifies the object in URLs and to other systems; the sequential primary key
    # would disclose how many objects the platform holds.
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name=_("Public ID"))


# The answers of the operator
class StandardAnswer(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name=_("Public ID"))
    standard = models.ForeignKey(
        Standard,
        verbose_name=_("Standard"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        default=None,
        related_name="standardanswer",
    )
    creation_date = models.DateTimeField(auto_now_add=True, verbose_name=_("Creation date"))

    last_update = models.DateTimeField(auto_now=True, verbose_name=_("Last update"))
    submit_date = models.DateTimeField(blank=True, default=None, null=True, verbose_name=_("Submission date"))
    status = models.CharField(
        max_length=5,
        choices=STANDARD_ANSWER_REVIEW_STATUS,
        blank=False,
        default=STANDARD_ANSWER_REVIEW_STATUS[0][0],
        verbose_name=_("Status"),
    )
    submitter_user = models.ForeignKey(
        "governanceplatform.user",
        on_delete=models.SET_NULL,
        null=True,
        verbose_name=_("Submitter"),
    )
    submitter_company = models.ForeignKey(
        "governanceplatform.company",
        on_delete=models.SET_NULL,
        null=True,
        verbose_name=_("Submitter"),
    )
    # to display in case we delete the user or the company
    creator_name = models.CharField(
        verbose_name=_("Creator name"),
        max_length=255,
        blank=True,
        default=None,
        null=True,
    )
    creator_company_name = models.CharField(
        verbose_name=_("Company of creator"),
        max_length=255,
        blank=True,
        default=None,
        null=True,
    )
    # the year for the one
    year_of_submission = models.PositiveIntegerField(verbose_name=_("Year of submission"))
    review_comment = models.TextField(blank=True, default=None, null=True, verbose_name=_("Review comment"))
    group = models.ForeignKey(StandardAnswerGroup, on_delete=models.CASCADE, verbose_name=_("Group"))

    @property
    def is_review_sent(self) -> bool:
        return self.status in ("PASSM", "FAILM")

    @property
    def is_review_in_progress(self) -> bool:
        return self.status in ("DELIV", "PASS", "FAIL")

    def get_newer_versions(self) -> QuerySet[StandardAnswer]:
        """The versions of the declaration created after this one.

        Creation order, not last_update, decides which version is newer: a regulator
        reviewing an older version updates that one.
        """
        return StandardAnswer.objects.filter(group=self.group, creation_date__gt=self.creation_date)

    def get_previous_versions(self) -> QuerySet[StandardAnswer]:
        return StandardAnswer.objects.filter(group=self.group, creation_date__lt=self.creation_date)

    def can_be_reviewed(self) -> bool:
        """Whether the regulator may still change the review of this version.

        The operator cannot update a declaration under review (#932), but versions replaced
        before that rule may still be under review: only the latest version is reviewed.
        """
        return self.is_review_in_progress and not self.get_newer_versions().exists()

    def lock_versions(self) -> None:
        """Hold the declaration's versions until the current transaction ends.

        A version is submitted, updated or has its review sent only after checking the other
        versions, so two of these requests on one declaration must not interleave (#931).
        """
        StandardAnswerGroup.objects.select_for_update().get(pk=self.group_id)

    # The sectors are those the regulator assigned to the company, read live, so a change in
    # the backend reaches every declaration of the company (#911).
    def get_sectors(self) -> QuerySet[Sector]:
        if self.submitter_company is None:
            return Sector.objects.none()
        return self.submitter_company.sectors.all()

    def get_root_sectors(self):
        return list({sector.parent for sector in self.get_sectors()})

    def get_no_childrens_sectors(self):
        return list(self.get_sectors().filter(parent__isnull=True))

    def __str__(self):
        return str(self.group.group_id) if self.group else str(self.id)


# the answer of the operator by SM
class SecurityMeasureAnswer(models.Model):
    security_measure_notification_date = models.DateTimeField(verbose_name=_("Notification date"), default=timezone.now)
    standard_answer = models.ForeignKey(
        StandardAnswer,
        verbose_name=_("Standard Answer"),
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        default=None,
        related_name="securitymeasureanswers",
    )
    security_measure = models.ForeignKey(
        SecurityMeasure,
        verbose_name=_("Security Measure"),
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        default=None,
        related_name="securitymeasureanswers",
    )
    justification = models.TextField(verbose_name=_("Justification"))
    is_implemented = models.BooleanField(default=False, verbose_name=_("Implemented"))
    review_comment = models.TextField(verbose_name=_("Review comment"))

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["standard_answer", "security_measure"],
                name="uniq_measure_answer_per_declaration",
            ),
        ]


# SO Status set by regulator
class SecurityObjectiveStatus(models.Model):
    standard_answer = models.ForeignKey(
        StandardAnswer,
        verbose_name=_("Security objectives statement"),
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        default=None,
    )
    security_objective = models.ForeignKey(
        SecurityObjective,
        verbose_name=_("Security Objective"),
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        default=None,
    )
    status = models.CharField(
        choices=[
            ("NOT_REVIEWED", _("Not reviewed")),
            ("PASS", _("Passed")),
            ("FAIL", _("Revision required")),
        ],
        blank=False,
        default="NOT_REVIEWED",
        verbose_name=_("Status"),
    )

    score = models.DecimalField(
        verbose_name=_("Score"),
        default=0,
        max_digits=4,
        decimal_places=2,
    )

    actions = models.TextField(
        blank=True,
        default=None,
        null=True,
        verbose_name=_("Planned Measures"),
    )

    is_completely_filled_out = models.BooleanField(default=False, verbose_name=_("It is completely filled out"))

    def __str__(self):
        return str(self.security_objective)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["standard_answer", "security_objective"],
                name="uniq_objective_status_per_declaration",
            ),
        ]


class LogStandardAnswer(models.Model):
    user = models.ForeignKey(
        "governanceplatform.User",
        on_delete=models.SET_NULL,
        verbose_name=_("User"),
        null=True,
    )
    timestamp = models.DateTimeField(verbose_name=_("Timestamp"), default=timezone.now)
    # save full name in case of the user is deleted to keep the name
    user_full_name = models.CharField(max_length=250, verbose_name=_("User full name"))
    role = models.CharField(max_length=250, verbose_name=_("Role"))
    entity_name = models.CharField(max_length=250, verbose_name=_("Entity name"))
    # SET_NULL keeps a deleted version's entries, and the DELETE entry itself, in the
    # declaration's access log, which is read through the group (#952).
    standard_answer = models.ForeignKey(
        StandardAnswer,
        on_delete=models.SET_NULL,
        null=True,
        default=None,
    )
    group = models.ForeignKey(
        StandardAnswerGroup,
        on_delete=models.CASCADE,
        null=True,
        default=None,
        related_name="logs",
    )
    action = models.CharField(max_length=250, verbose_name=_("Action performed"))

    def save(self, *args, **kwargs):
        self.user_full_name = self.user.get_full_name()
        if self.group_id is None and self.standard_answer is not None:
            self.group_id = self.standard_answer.group_id
        super().save(*args, **kwargs)


class SecurityObjectiveExport(models.Model):
    user = models.ForeignKey(
        "governanceplatform.User",
        on_delete=models.SET_NULL,
        verbose_name=_("User"),
        null=True,
    )
    regulation = models.ForeignKey(
        "governanceplatform.regulation",
        on_delete=models.SET_NULL,
        verbose_name=_("Regulation"),
        null=True,
    )
    # The download is addressed by this rather than by the primary key, so the URL says
    # nothing about how many exports the platform has produced.
    file_uuid = models.UUIDField(default=uuid.uuid4, unique=True, verbose_name=_("uuid"))
    filename = models.CharField(max_length=255, verbose_name=_("Filename"))
    task_id = models.CharField(max_length=255, blank=True, default="", verbose_name=_("Task id"))
    task_status = models.CharField(
        max_length=10,
        choices=EXPORT_STATUS,
        default=EXPORT_STATUS[0][0],
        verbose_name=_("Status"),
    )
    timestamp = models.DateTimeField(verbose_name=_("Timestamp"), default=timezone.now)

    class Meta:
        verbose_name = _("Security objective export")
        verbose_name_plural = _("Security objective exports")

    def __str__(self):
        return self.filename

    def get_file_path(self) -> str:
        return os.path.join(settings.PRIVATE_FILES_ROOT, SO_EXPORT_DIRECTORY, str(self.file_uuid))
