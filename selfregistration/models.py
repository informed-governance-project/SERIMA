"""Configuration and response models for self-registration forms."""

import uuid
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import IntegrityError, models, transaction
from django.utils import formats, timezone
from django.utils.translation import gettext_lazy as _
from parler.models import TranslatableModel, TranslatedFields

from governanceplatform.helpers import build_crockford_token
from selfregistration.globals import REFERENCE_PREFIX


class ProcedureTemplate(TranslatableModel):
    """Defines a dated procedure edition and its regulatory and submission settings."""

    class State(models.TextChoices):
        """Distinguishes draft, live, and archived editions of a form."""

        DRAFT = "draft", _("Draft")
        PUBLISHED = "published", _("Published")
        ARCHIVED = "archived", _("Archived")

    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    regulator = models.ForeignKey("governanceplatform.Regulator", on_delete=models.PROTECT)
    regulation = models.ForeignKey("governanceplatform.Regulation", on_delete=models.PROTECT)
    sectors = models.ManyToManyField("governanceplatform.Sector", blank=True)
    active = models.BooleanField(default=True)
    public_registry_enabled = models.BooleanField(default=False)
    create_operator_account = models.BooleanField(default=True)
    state = models.CharField(max_length=12, choices=State, default=State.DRAFT)
    published_at = models.DateTimeField(null=True, blank=True)
    periodic_update = models.DurationField(null=True, blank=True, validators=[MinValueValidator(timedelta())])
    delay = models.PositiveIntegerField(default=0, verbose_name=_("Delay (days)"))
    creation_date = models.DateTimeField(auto_now_add=True)
    last_update = models.DateTimeField(auto_now=True)
    signature_required = models.BooleanField(default=True)
    translations = TranslatedFields(
        name=models.CharField(max_length=255),
        description=models.TextField(blank=True),
    )

    def __str__(self) -> str:
        name = self.safe_translation_getter("name", any_language=True)
        scope = " - ".join(str(item) for item in (getattr(self, "regulator", None), getattr(self, "regulation", None)) if item)
        edition = formats.date_format(timezone.localtime(self.last_update), "Y-m-d H:i:s") if self.last_update else ""
        return " — ".join(filter(None, (name, scope, edition))) or str(self.reference)

    def clean(self) -> None:
        super().clean()
        if self.pk:
            previous = type(self).objects.filter(pk=self.pk).values_list("regulator_id", "regulation_id").first()
            if previous is not None and previous != (self.regulator_id, self.regulation_id):
                raise ValidationError(_("The regulator and regulation cannot be changed after creation."))

    class Meta:
        verbose_name = _("template")
        verbose_name_plural = _("templates")
        ordering = ["-last_update", "-pk"]
        indexes = [models.Index(fields=["regulator", "regulation", "active"])]
        constraints = [
            models.UniqueConstraint(
                fields=["regulator", "regulation"], condition=models.Q(state="published"), name="sr_template_one_published"
            ),
        ]


class ProcedureTemplateAnswer(models.Model):
    """One version of an operator's procedure, pinned to its questionnaire edition."""

    class Status(models.TextChoices):
        UNSUBMITTED = "UNSUBMITTED", _("Unsubmitted")
        UNDER_REVIEW = "UNDER_REVIEW", _("Under review")
        LATE_SUBMISSION = "LATE_SUBMISSION", _("Late submission")
        DEREGISTRATION_REQUESTED = "DEREGISTRATION_REQUESTED", _("Deregistration requested")
        PASSED = "PASSED", _("Passed")
        DEREGISTERED = "DEREGISTERED", _("Deregistered")
        SUBMISSION_OVERDUE = "SUBMISSION_OVERDUE", _("Submission overdue")
        REFUSED = "REFUSED", _("Refused")
        REVISION_REQUIRED = "REVISION_REQUIRED", _("Revision required")
        REVISION_OVERDUE = "REVISION_OVERDUE", _("Revision overdue")
        DEREGISTERED_REFUSED = "DEREGISTERED_REFUSED", _("Deregistration refused")
        UPDATE_OVERDUE = "UPDATE_OVERDUE", _("Update overdue")
        UPDATE_REQUIRED = "UPDATE_REQUIRED", _("Update required")

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    reference_group = models.UUIDField(editable=False)
    reference = models.CharField(max_length=64, editable=False, db_index=True)
    procedure_template = models.ForeignKey(ProcedureTemplate, on_delete=models.PROTECT, related_name="procedure_answers")
    company = models.ForeignKey("governanceplatform.Company", on_delete=models.SET_NULL, null=True, related_name="procedure_answers")
    status = models.CharField(max_length=24, choices=Status, default=Status.UNSUBMITTED)
    creation_date = models.DateTimeField(auto_now_add=True)
    submission_date = models.DateTimeField(null=True, blank=True, db_index=True, verbose_name=_("Submission date"))
    # Freeze the deadline at approval so later edits to the submission cannot extend its validity.
    next_update_deadline = models.DateField(null=True, blank=True, db_index=True, verbose_name=_("Next update deadline"))
    revision_deadline = models.DateField(null=True, blank=True, db_index=True, verbose_name=_("Revision deadline"))
    review_comment = models.TextField(blank=True, verbose_name=_("Review comment"))
    last_update = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey("governanceplatform.User", on_delete=models.SET_NULL, null=True)
    creator_name = models.CharField(max_length=255)
    company_name = models.CharField(max_length=64)

    def __str__(self) -> str:
        return self.reference

    @property
    def dashboard_label(self) -> str:
        return str(self.Status(getattr(self, "dashboard_status", self.status)).label)

    def lock_group(self) -> None:
        type(self).objects.select_for_update().get(public_id=self.reference_group)

    def save(self, *args, **kwargs) -> None:
        if not self._state.adding:
            super().save(*args, **kwargs)
            return

        with transaction.atomic():
            if self.reference_group is not None and self.reference_group != self.public_id:
                first = type(self).objects.select_for_update().get(public_id=self.reference_group, reference_group=self.reference_group)
                if self.company_id != first.company_id or self.procedure_template_id != first.procedure_template_id:
                    raise ValidationError(_("Versions must belong to the same operator and procedure template."))
                self.reference = first.reference
                super().save(*args, **kwargs)
                return

            # The first version anchors the shared reference and serializes changes to its group.
            self.reference_group = self.public_id
            while True:
                self.reference = f"{REFERENCE_PREFIX}{build_crockford_token()}"
                try:
                    with transaction.atomic():
                        super().save(*args, **kwargs)
                except IntegrityError:
                    if not type(self).objects.filter(reference_group=models.F("public_id"), reference=self.reference).exists():
                        raise
                else:
                    return

    class Meta:
        verbose_name = _("procedure answer")
        verbose_name_plural = _("procedure answers")
        ordering = ["-last_update", "-pk"]
        indexes = [models.Index(fields=["company", "reference_group", "-creation_date", "-id"], name="sr_answer_latest_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=["reference"],
                condition=models.Q(reference_group=models.F("public_id")),
                name="sr_answer_initial_reference_unique",
            ),
            models.UniqueConstraint(fields=["reference_group"], condition=models.Q(status="UNSUBMITTED"), name="sr_answer_one_draft"),
        ]


class ProcedureTemplatePage(TranslatableModel):
    """Provides a reusable page title and description for a regulator's forms."""

    owner = models.ForeignKey("governanceplatform.Regulator", on_delete=models.PROTECT)
    translations = TranslatedFields(
        title=models.CharField(max_length=255),
        description=models.TextField(blank=True),
    )

    def __str__(self) -> str:
        return self.safe_translation_getter("title", any_language=True) or str(_("Template page"))

    class Meta:
        verbose_name = _("template page")
        verbose_name_plural = _("template pages")


class PageInTemplate(models.Model):
    """Places a reusable page category and its questions in one form edition."""

    template_version = models.ForeignKey(ProcedureTemplate, on_delete=models.CASCADE, related_name="pages", verbose_name=_("Procedure"))
    category = models.ForeignKey(ProcedureTemplatePage, on_delete=models.CASCADE, related_name="pages")
    position = models.PositiveIntegerField()

    def clean(self) -> None:
        super().clean()
        if self.template_version_id and self.category_id and self.template_version.regulator_id != self.category.owner_id:
            raise ValidationError({"category": _("Select a page category owned by the form's regulator.")})

    def __str__(self) -> str:
        return str(self.category) if self.category_id else _("Page %(position)s") % {"position": self.position}

    class Meta:
        verbose_name = _("page in template")
        verbose_name_plural = _("pages in template")
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["template_version", "position"], name="sr_page_position", deferrable=models.Deferrable.DEFERRED
            ),
        ]


class ProcedureTemplateQuestion(TranslatableModel):
    """Defines a reusable, regulator-owned question independently of where it appears."""

    class Kind(models.TextChoices):
        """Answer types used to select a question's input and validation rules."""

        TEXT = "text", _("Free text")
        INTEGER = "integer", _("Integer")
        EMAIL = "email", _("Email address")
        PHONE = "phone", _("Phone number")
        DATE = "date", _("Date")
        SINGLE_CHOICE = "single_choice", _("Single choice")
        MULTIPLE_CHOICE = "multiple_choice", _("Multiple choice")
        SINGLE_WITH_COMMENT = "single_comment", _("Single choice with comment")
        MULTIPLE_WITH_COMMENT = "multi_comment", _("Multiple choice with comment")
        COUNTRY = "country", _("Country")
        REGION = "region", _("Region")

    CHOICE_TYPES = (Kind.SINGLE_CHOICE, Kind.MULTIPLE_CHOICE, Kind.SINGLE_WITH_COMMENT, Kind.MULTIPLE_WITH_COMMENT)

    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    owner = models.ForeignKey("governanceplatform.Regulator", on_delete=models.PROTECT)
    question_type = models.CharField(max_length=20, choices=Kind, default=Kind.TEXT)
    translations = TranslatedFields(
        label=models.TextField(),
        help_text=models.TextField(blank=True),
    )

    def __str__(self) -> str:
        return self.safe_translation_getter("label", any_language=True) or str(self.reference)

    def clean(self) -> None:
        super().clean()
        if (
            self.pk
            and self.question_type not in self.CHOICE_TYPES
            and ProcedureTemplateConditionalQuestion.objects.filter(trigger_question__question=self).exists()
        ):
            raise ValidationError({"question_type": _("Remove the conditional rules using this question before changing its type.")})

    class Meta:
        verbose_name = _("question")
        verbose_name_plural = _("questions")


class ProcedureTemplateChoice(TranslatableModel):
    """Provides a stable identifier and translated label for a selectable answer."""

    question = models.ForeignKey(ProcedureTemplateQuestion, on_delete=models.CASCADE, related_name="choices")
    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    position = models.PositiveIntegerField()
    translations = TranslatedFields(label=models.TextField())

    def __str__(self) -> str:
        return self.safe_translation_getter("label", any_language=True) or str(self.reference)

    class Meta:
        verbose_name = _("answer choice")
        verbose_name_plural = _("answer choices")
        ordering = ["position", "pk"]


class ProcedureTemplateQuestionGroup(TranslatableModel):
    """Defines an ordered set of questions that can repeat within one form edition."""

    owner = models.ForeignKey("governanceplatform.Regulator", on_delete=models.PROTECT)
    min_occurrences = models.PositiveIntegerField(default=1)
    max_occurrences = models.PositiveIntegerField(default=5, validators=[MinValueValidator(1)])
    translations = TranslatedFields(title=models.CharField(max_length=255))

    def __str__(self) -> str:
        return self.safe_translation_getter("title", any_language=True) or str(_("Question group"))

    class Meta:
        verbose_name = _("question group")
        verbose_name_plural = _("question groups")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(max_occurrences__gte=1) & models.Q(max_occurrences__gte=models.F("min_occurrences")),
                name="sr_group_occurrence_bounds",
            ),
        ]


class ProcedureTemplateQuestionPlacement(models.Model):
    """Orders questions and repeatable groups within a page or group."""

    page = models.ForeignKey(PageInTemplate, on_delete=models.CASCADE, related_name="placements", null=True, blank=True)
    parent_group = models.ForeignKey(
        ProcedureTemplateQuestionGroup, on_delete=models.CASCADE, related_name="questions", null=True, blank=True
    )
    question = models.ForeignKey(ProcedureTemplateQuestion, on_delete=models.CASCADE, null=True, blank=True)
    question_group = models.OneToOneField(
        ProcedureTemplateQuestionGroup, on_delete=models.CASCADE, related_name="placement", null=True, blank=True
    )
    position = models.PositiveIntegerField()
    mandatory = models.BooleanField(default=True)
    autofill_allowed = models.BooleanField(default=True)
    visible_to_observers = models.BooleanField(default=True)
    visible_to_public = models.BooleanField(default=False)
    is_conditional = models.BooleanField(default=False, verbose_name=_("Conditional display"))

    @property
    def group_placement(self) -> ProcedureTemplateQuestionPlacement | None:
        return getattr(self.parent_group, "placement", None)

    @property
    def root_group_placement(self) -> ProcedureTemplateQuestionPlacement | None:
        group_placement = self.group_placement
        if group_placement is None or group_placement.parent_group_id is None:
            return group_placement
        return group_placement.group_placement

    @property
    def containing_page(self) -> PageInTemplate | None:
        root = self.root_group_placement
        return root.page if root else self.page

    @classmethod
    def on_pages(cls, lookup: str, value: object) -> models.QuerySet[ProcedureTemplateQuestionPlacement]:
        return cls.objects.filter(
            models.Q(**{f"page__{lookup}": value})
            | models.Q(**{f"parent_group__placement__page__{lookup}": value})
            | models.Q(**{f"parent_group__placement__parent_group__placement__page__{lookup}": value})
        )

    def clean(self) -> None:
        super().clean()
        if bool(self.question_id) == bool(self.question_group_id):
            raise ValidationError({"question": _("Select a question or a question group.")})
        if self.parent_group_id and (group := self.question_group):
            if self.question_group_id == self.parent_group_id:
                raise ValidationError({"question_group": _("A group cannot contain itself.")})
            parent_is_nested = type(self).objects.filter(question_group_id=self.parent_group_id, parent_group__isnull=False).exists()
            if parent_is_nested or group.questions.filter(question_group__isnull=False).exists():
                raise ValidationError({"question_group": _("Repeatable groups can be nested up to two levels.")})

        if self.parent_group is not None:
            regulator_id = self.parent_group.owner_id
        elif self.page is not None:
            regulator_id = self.page.template_version.regulator_id
        else:
            return

        for field in ("question", "question_group"):
            if getattr(self, f"{field}_id") and getattr(self, field).owner_id != regulator_id:
                raise ValidationError({field: _("Select an item owned by the same regulator.")})

        if not self.pk:
            return
        previous = type(self).objects.get(pk=self.pk)
        question_changed = (self.question_id, self.page_id, self.parent_group_id) != (
            previous.question_id,
            previous.page_id,
            previous.parent_group_id,
        )
        group_changed = self.question_group_id != previous.question_group_id
        conditional_changed = self.is_conditional != previous.is_conditional
        if (question_changed or conditional_changed) and self.conditional_triggers.exists():
            raise ValidationError(
                _("Remove the rules using this question as a trigger before changing its question or conditional status.")
            )
        if (question_changed or group_changed or conditional_changed) and self.conditional_targets.exists():
            raise ValidationError(_("Remove the rules targeting this item before changing its question, group or conditional status."))
        if (group_changed or question_changed) and (self.group_conditional_rules.exists() or self.root_group_conditional_rules.exists()):
            raise ValidationError(_("Remove the group's conditional rules before moving or replacing the group."))

    def __str__(self) -> str:
        return str(self.question_group or self.question or _("Page item"))

    class Meta:
        verbose_name = _("question order")
        verbose_name_plural = _("question orders")
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["page", "position"], name="sr_placement_position", deferrable=models.Deferrable.DEFERRED),
            models.UniqueConstraint(
                fields=["parent_group", "position"], name="sr_group_question_position", deferrable=models.Deferrable.DEFERRED
            ),
            models.CheckConstraint(
                condition=(
                    (models.Q(page__isnull=False, parent_group__isnull=True) | models.Q(page__isnull=True, parent_group__isnull=False))
                    & (
                        models.Q(question__isnull=False, question_group__isnull=True)
                        | models.Q(question__isnull=True, question_group__isnull=False)
                    )
                ),
                name="sr_questionnaire_placement_shape",
            ),
            models.CheckConstraint(
                condition=models.Q(visible_to_public=False) | models.Q(visible_to_observers=True),
                name="sr_public_field_observer_visible",
            ),
        ]


class ProcedureQuestionResponse(models.Model):
    """Stores one question placement's responses in a version of a procedure."""

    procedure_answer = models.ForeignKey(
        ProcedureTemplateAnswer,
        to_field="public_id",
        db_column="procedure_answer_public_id",
        on_delete=models.CASCADE,
        related_name="question_responses",
    )
    placement = models.ForeignKey(ProcedureTemplateQuestionPlacement, on_delete=models.PROTECT, related_name="responses")
    payload = models.JSONField(default=dict)
    creation_date = models.DateTimeField(auto_now_add=True)
    last_update = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        "governanceplatform.User",
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_procedure_question_responses",
    )
    creator_name = models.CharField(max_length=255)
    company_name = models.CharField(max_length=64)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["procedure_answer", "placement"], name="sr_unique_response_per_placement"),
        ]


class Deregistration(models.Model):
    """A withdrawal from the register, made on the passed version it withdraws: requested by the operator or decided by the regulator."""

    class Initiator(models.TextChoices):
        OPERATOR = "OPERATOR", _("Operator")
        REGULATOR = "REGULATOR", _("Regulator")

    procedure_answer = models.ForeignKey(ProcedureTemplateAnswer, on_delete=models.PROTECT, related_name="deregistrations")
    initiated_by = models.CharField(max_length=9, choices=Initiator)
    reason = models.CharField(max_length=255, verbose_name=_("Reason"))
    effective_date = models.DateField(verbose_name=_("Effective date"))
    justification = models.TextField(verbose_name=_("Justification"))
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey("governanceplatform.User", on_delete=models.SET_NULL, null=True, related_name="+")
    creator_name = models.CharField(max_length=255)

    class Meta:
        verbose_name = _("deregistration")
        verbose_name_plural = _("deregistrations")
        ordering = ["-created_at", "-pk"]


class ProcedureTemplateConditionalQuestion(models.Model):
    """Shows a specific questionnaire placement when a selected choice is answered."""

    template_version = models.ForeignKey(
        ProcedureTemplate, on_delete=models.CASCADE, related_name="conditional_questions", verbose_name=_("Procedure")
    )
    trigger_question = models.ForeignKey(
        ProcedureTemplateQuestionPlacement,
        on_delete=models.CASCADE,
        related_name="conditional_triggers",
        verbose_name=_("Trigger question"),
    )
    trigger_choice = models.ForeignKey(ProcedureTemplateChoice, on_delete=models.CASCADE, verbose_name=_("Selected answer"))
    target = models.ForeignKey(
        ProcedureTemplateQuestionPlacement, on_delete=models.CASCADE, related_name="conditional_targets", verbose_name=_("Conditional item")
    )
    # Detaching either ancestor removes rules for questions in a nested group.
    group_placement = models.ForeignKey(
        ProcedureTemplateQuestionPlacement, on_delete=models.CASCADE, related_name="group_conditional_rules", null=True, editable=False
    )
    root_group_placement = models.ForeignKey(
        ProcedureTemplateQuestionPlacement, on_delete=models.CASCADE, related_name="root_group_conditional_rules", null=True, editable=False
    )

    def clean(self) -> None:
        super().clean()
        source = getattr(self, "trigger_question", None)
        target = getattr(self, "target", None)
        choice = getattr(self, "trigger_choice", None)
        if not source or not target or not self.template_version_id:
            return

        if not source.question or source.question.question_type not in ProcedureTemplateQuestion.CHOICE_TYPES or source.is_conditional:
            raise ValidationError({"trigger_question": _("Select an unconditional question with predefined answer choices.")})
        if choice and choice.question_id != source.question_id:
            raise ValidationError({"trigger_choice": _("The selected answer must belong to the trigger question.")})
        if not target.is_conditional:
            raise ValidationError({"target": _("Mark this item as conditional in the template version first.")})

        source_page, target_page = source.containing_page, target.containing_page
        if not source_page or source_page.template_version_id != self.template_version_id:
            raise ValidationError({"trigger_question": _("The trigger question must be placed in the selected template version.")})
        if not target_page or target_page.pk != source_page.pk:
            raise ValidationError({"target": _("The conditional item must be on the same page as the trigger question.")})
        if source.parent_group_id and source.parent_group_id != target.parent_group_id:
            raise ValidationError({"target": _("A trigger inside a repeatable group must target an item in that same group.")})
        self.group_placement = target.group_placement
        root = target.root_group_placement
        self.root_group_placement = root if root != self.group_placement else None

    def save(self, *args, **kwargs) -> None:
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.trigger_question} → [{self.trigger_choice}] → {self.target}"

    class Meta:
        verbose_name = _("conditional question")
        verbose_name_plural = _("conditional questions")
        constraints = [
            models.UniqueConstraint(fields=["trigger_question", "trigger_choice"], name="sr_one_conditional_target_per_answer"),
            models.CheckConstraint(condition=~models.Q(trigger_question=models.F("target")), name="sr_conditional_distinct_placements"),
        ]


class RegisterConfiguration(ProcedureTemplate):
    """Exposes a template's register columns in the admin, editable whatever the template's state."""

    class Meta:
        proxy = True
        verbose_name = _("register configuration")
        verbose_name_plural = _("register configurations")


class RegisterColumn(TranslatableModel):
    """A column of a template's register, filled from the answer to one question of that template."""

    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    procedure_template = models.ForeignKey(
        ProcedureTemplate, on_delete=models.CASCADE, related_name="register_columns", verbose_name=_("Procedure")
    )
    placement = models.ForeignKey(
        ProcedureTemplateQuestionPlacement, on_delete=models.CASCADE, related_name="+", verbose_name=_("Question")
    )
    position = models.PositiveIntegerField()
    translations = TranslatedFields(
        label=models.CharField(max_length=255, blank=True, help_text=_("Leave empty to use the question's label.")),
    )

    def __str__(self) -> str:
        return self.safe_translation_getter("label", any_language=True) or str(self.placement)

    def clean(self) -> None:
        super().clean()
        placement = getattr(self, "placement", None)
        if placement is None or not self.procedure_template_id:
            return
        if not placement.question_id or placement.parent_group_id:
            raise ValidationError({"placement": _("Select a question placed directly on a page, not a group or a question in a group.")})
        if placement.page.template_version_id != self.procedure_template_id:
            raise ValidationError({"placement": _("Select a question of this procedure.")})

    class Meta:
        verbose_name = _("register column")
        verbose_name_plural = _("register columns")
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["procedure_template", "position"], name="sr_register_column_position", deferrable=models.Deferrable.DEFERRED
            ),
            models.UniqueConstraint(fields=["procedure_template", "placement"], name="sr_register_column_placement"),
        ]


class RegisterEntry(models.Model):
    """An entity in the register: the procedure version a regulator saved to it."""

    reference_group = models.UUIDField(unique=True, editable=False)
    answer = models.ForeignKey(ProcedureTemplateAnswer, on_delete=models.PROTECT, related_name="register_entries")
    first_registered_at = models.DateTimeField(verbose_name=_("Creation date"))
    registered_at = models.DateTimeField(verbose_name=_("Last update"))
    registered_by = models.ForeignKey("governanceplatform.User", on_delete=models.SET_NULL, null=True, related_name="+")
    registered_by_name = models.CharField(max_length=255)

    class Meta:
        verbose_name = _("register entry")
        verbose_name_plural = _("register entries")


class RegisterValue(models.Model):
    """One register field of an entity, as submitted and as the regulator saved it."""

    entry = models.ForeignKey(RegisterEntry, on_delete=models.CASCADE, related_name="values")
    column = models.ForeignKey(RegisterColumn, on_delete=models.CASCADE, related_name="values")
    submitted_value = models.TextField(blank=True)
    value = models.TextField(blank=True)
    # Set only while the saved value differs from the submitted one.
    edited_by = models.ForeignKey("governanceplatform.User", on_delete=models.SET_NULL, null=True, related_name="+")
    edited_by_name = models.CharField(max_length=255, blank=True)
    edited_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["entry", "column"], name="sr_register_value_per_column")]


class LogProcedureAnswer(models.Model):
    """Keep the actor and submission date as they were when the action took place."""

    user = models.ForeignKey("governanceplatform.User", on_delete=models.SET_NULL, null=True, verbose_name=_("User"))
    timestamp = models.DateTimeField(default=timezone.now, verbose_name=_("Timestamp"))
    user_full_name = models.CharField(max_length=250, verbose_name=_("Full username"))
    role = models.CharField(max_length=250, verbose_name=_("Role"))
    entity_name = models.CharField(max_length=250, verbose_name=_("Entity name"))
    procedure_answer = models.ForeignKey(
        ProcedureTemplateAnswer, on_delete=models.SET_NULL, related_name="logs", null=True, verbose_name=_("Procedure answer")
    )
    reference_group = models.UUIDField(editable=False, verbose_name=_("Reference group"))
    version_submitted_at = models.DateTimeField(null=True, blank=True, verbose_name=_("Version submitted at"))
    action = models.CharField(max_length=250, verbose_name=_("Action performed"))
    company = models.ForeignKey("governanceplatform.Company", on_delete=models.SET_NULL, null=True, blank=True, verbose_name=_("Company"))
    regulator = models.ForeignKey(
        "governanceplatform.Regulator", on_delete=models.SET_NULL, null=True, blank=True, verbose_name=_("Regulator")
    )

    class Meta:
        verbose_name = _("Procedure access log")
        verbose_name_plural = _("Procedure access logs")
        ordering = ["-timestamp", "-pk"]
        indexes = [models.Index(fields=["reference_group", "-timestamp"], name="sr_log_group_timestamp_idx")]


class SelfRegistrationEmail(TranslatableModel):
    regulator = models.ForeignKey("governanceplatform.Regulator", on_delete=models.PROTECT)
    name = models.CharField(max_length=255, verbose_name=_("Name"))
    translations = TranslatedFields(
        subject=models.CharField(max_length=255, verbose_name=_("Subject")),
        content=models.TextField(verbose_name=_("Content")),
    )

    class Meta:
        verbose_name = _("Email")
        verbose_name_plural = _("Emails")

    def __str__(self) -> str:
        return self.name


class ProcedureReminder(models.Model):
    class Event(models.TextChoices):
        PERIODIC_UPDATE = "PERIODIC_UPDATE", _("Periodic update")
        REVISION = "REVISION", _("Revision")

    procedure_template = models.ForeignKey(ProcedureTemplate, related_name="reminders", on_delete=models.CASCADE)
    trigger_event = models.CharField(max_length=20, choices=Event, default=Event.PERIODIC_UPDATE, verbose_name=_("Deadline"))
    days_before = models.PositiveIntegerField(verbose_name=_("Days before"))
    email = models.ForeignKey(SelfRegistrationEmail, on_delete=models.PROTECT, verbose_name=_("Email"))
    notify_operator_admin = models.BooleanField(default=True, verbose_name=_("Operator admins"))
    notify_operator_user = models.BooleanField(default=True, verbose_name=_("Operator users"))
    notify_regulator_admin = models.BooleanField(default=True, verbose_name=_("Regulator admins"))
    notify_regulator_user = models.BooleanField(default=True, verbose_name=_("Regulator users"))
    active = models.BooleanField(default=True, verbose_name=_("Active"))
    # A newly configured threshold must not trigger a backlog of historical emails.
    configured_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Reminder")
        verbose_name_plural = _("Reminders")
        ordering = ["trigger_event", "-days_before"]
        constraints = [
            models.UniqueConstraint(fields=["procedure_template", "trigger_event", "days_before"], name="sr_unique_reminder_threshold"),
        ]

    def __str__(self) -> str:
        return f"{self.get_trigger_event_display()} (-{self.days_before})"

    def clean(self) -> None:
        super().clean()
        if not any((self.notify_operator_admin, self.notify_operator_user, self.notify_regulator_admin, self.notify_regulator_user)):
            raise ValidationError(_("Select at least one recipient role."))
        if self.procedure_template_id:
            if self.email_id and self.email.regulator_id != self.procedure_template.regulator_id:
                raise ValidationError({"email": _("Select an email from the procedure's regulator.")})
            if self.active and self.trigger_event == self.Event.PERIODIC_UPDATE and not self.procedure_template.periodic_update:
                raise ValidationError(_("Set a positive update period before enabling periodic reminders."))


class ReminderDelivery(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", _("Pending")
        SENT = "sent", _("Sent")
        FAILED = "failed", _("Failed")

    # Keep the delivery history when an administrator removes a reminder.
    reminder = models.ForeignKey(ProcedureReminder, on_delete=models.SET_NULL, null=True)
    procedure_answer = models.ForeignKey(ProcedureTemplateAnswer, on_delete=models.CASCADE)
    recipient = models.ForeignKey("governanceplatform.User", on_delete=models.SET_NULL, null=True)
    deadline = models.DateField()
    status = models.CharField(max_length=10, choices=Status, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True)
    attempts = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            # A changed deadline starts a new delivery cycle. Concurrent workers share one row for the same cycle.
            models.UniqueConstraint(fields=["reminder", "procedure_answer", "recipient", "deadline"], name="sr_unique_reminder_delivery"),
        ]
