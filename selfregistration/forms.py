from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, cast
from uuid import uuid4

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Prefetch, Q
from django.http import QueryDict
from django.utils import formats
from django.utils.translation import gettext_lazy as _
from django_countries import countries
from phonenumber_field.formfields import PhoneNumberField

from governanceplatform.forms import FreeTextField
from governanceplatform.helpers import sanitize_html
from incidents.forms import DropdownCheckboxSelectMultiple
from incidents.globals import REGIONAL_AREA

from .models import (
    PageInTemplate,
    ProcedureQuestionResponse,
    ProcedureTemplateAnswer,
    ProcedureTemplateQuestion,
    ProcedureTemplateQuestionPlacement,
)

if TYPE_CHECKING:
    from .register import PopulationRow

if TYPE_CHECKING:
    from datetime import datetime


class ConfirmCompanyForm(forms.Form):
    CURRENT = "current"
    OTHER = "other"

    company_choice = forms.ChoiceField(
        choices=[(CURRENT, _("Yes, continue for this company")), (OTHER, _("No, I want to access the module for another company"))],
        widget=forms.RadioSelect,
        initial=CURRENT,
    )


class ProcedureReviewForm(forms.Form):
    review_status = forms.ChoiceField(
        label=_("Review status"),
        choices=[
            ("", _("Select a status")),
            (ProcedureTemplateAnswer.Status.PASSED, ProcedureTemplateAnswer.Status.PASSED.label),
            (ProcedureTemplateAnswer.Status.REVISION_REQUIRED, ProcedureTemplateAnswer.Status.REVISION_REQUIRED.label),
        ],
        widget=forms.Select(attrs={"id": "sr-review-status"}),
    )
    revision_deadline = forms.DateField(
        label=_("Revision deadline"),
        widget=forms.DateInput(attrs={"type": "date", "id": "sr-revision-deadline"}, format="%Y-%m-%d"),
        input_formats=["%Y-%m-%d"],
        required=False,
    )
    review_comment = FreeTextField(
        label=_("Review comment"),
        widget=forms.Textarea(attrs={"class": "summernote", "id": "sr-review-comment", "rows": 8}),
        max_length=10000,
        required=False,
    )

    def __init__(self, data: QueryDict | None = None):
        super().__init__(data)
        self.needs_revision = data is not None and data.get("review_status") == ProcedureTemplateAnswer.Status.REVISION_REQUIRED
        self.fields["revision_deadline"].required = self.needs_revision
        self.fields["revision_deadline"].disabled = not self.needs_revision

    def clean_review_comment(self) -> str:
        return sanitize_html(self.cleaned_data["review_comment"])


EXPORT_FORMATS = [("xlsx", "Excel (.xlsx)"), ("csv", "CSV (.csv)")]


# Regulators never see a procedure the operator has not submitted.
EXPORT_STATUSES = [choice for choice in ProcedureTemplateAnswer.Status.choices if choice[0] != ProcedureTemplateAnswer.Status.UNSUBMITTED]


class DashboardExportForm(forms.Form):
    regulation = forms.ChoiceField(label=_("Regulation"))
    statuses = forms.MultipleChoiceField(
        choices=EXPORT_STATUSES,
        initial=[status for status, _label in EXPORT_STATUSES],
        widget=DropdownCheckboxSelectMultiple(),
        label=_("Status"),
    )
    file_format = forms.ChoiceField(choices=EXPORT_FORMATS, initial="xlsx", label=_("File format"))

    def __init__(self, *args: Any, regulations: list[tuple[str, str]], **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        cast("forms.ChoiceField", self.fields["regulation"]).choices = regulations


class RegisterExportForm(forms.Form):
    register = forms.ChoiceField(label=_("Register"))
    version = forms.ChoiceField(label=_("Form version"))
    file_format = forms.ChoiceField(choices=EXPORT_FORMATS, initial="xlsx", label=_("File format"))

    def __init__(self, *args: Any, registers: list[tuple[str, str, list[tuple[str, str]]]], **kwargs: Any) -> None:
        """`registers` holds each register's key and label, and its versions' references and labels."""
        super().__init__(*args, **kwargs)
        self.versions = {key: versions for key, _label, versions in registers}
        cast("forms.ChoiceField", self.fields["register"]).choices = [(key, label) for key, label, _versions in registers]
        selected = self.data.get("register") or self.initial.get("register") or next(iter(self.versions), "")
        # Only the chosen register's versions are valid, so a version of another register is refused.
        cast("forms.ChoiceField", self.fields["version"]).choices = self.versions.get(selected, [])


class RegisterPopulationForm(forms.Form):
    """The values a regulator saves to the register, one per register column, prefilled from the submission."""

    def __init__(self, rows: list[PopulationRow], data: QueryDict | None = None):
        super().__init__(data)
        for row in rows:
            self.fields[row.name] = forms.CharField(label=str(row.column), initial=row.value, required=False, max_length=4000)


@dataclass
class QuestionInput:
    placement_id: int
    question_type: str
    fields: list[forms.BoundField]
    visible: bool
    conditions: str = ""
    mandatory: bool = False
    autofill_question_id: int | None = None
    suggestions: list[AutofillSuggestion] = field(default_factory=list)
    taken_from: AutofillSuggestion | None = None


@dataclass
class AutofillSuggestion:
    reference: str
    regulation: str
    submitted_at: datetime | None
    label: str
    inputs: str


def stored_value_inputs(value: Any) -> tuple[list[str], str]:
    if isinstance(value, dict):
        if "choice_references" in value:
            return value["choice_references"], value.get("comment", "")
        return [value.get("choice_reference") or ""], value.get("comment", "")
    return ([str(value)] if value is not None else []), ""


@dataclass
class PageSection:
    rows: list[list[QuestionInput]] = field(default_factory=list)
    key: str = ""
    title: str = ""
    minimum: int = 0
    maximum: int = 0
    visible: bool = True
    conditions: str = ""


class ProcedurePageForm(forms.Form):
    def __init__(
        self,
        page: PageInTemplate,
        data: QueryDict | None = None,
        counts: dict[str, int] | None = None,
        responses: list[ProcedureQuestionResponse] | None = None,
        *,
        occurrence_ids: dict[str, list[str]] | None = None,
    ):
        self.occurrence_ids = occurrence_ids if occurrence_ids is not None else {}
        if responses is not None:
            data = QueryDict(mutable=True)
            counts = {}
            for response in responses:
                placement = response.placement
                group = placement.parent_group
                if group is None:
                    continue
                group_key = f"group-{group.placement.position}"
                group_occurrences = self.occurrence_ids.setdefault(group_key, [])
                for occurrence in response.payload.get("occurrences", []):
                    occurrence_id = occurrence["occurrence_id"]
                    position = occurrence.get("position")
                    if position is not None:
                        group_occurrences.extend([""] * (position - len(group_occurrences)))
                        group_occurrences[position - 1] = occurrence_id
                    elif occurrence_id not in group_occurrences:
                        group_occurrences.append(occurrence_id)
                counts[group_key] = len(group_occurrences)

            for response in responses:
                placement = response.placement
                group = placement.parent_group
                payload_items = response.payload.get("occurrences")
                if group is None:
                    field_names = [(f"question-{placement.position}", response.payload.get("value"))]
                else:
                    group_position = group.placement.position
                    group_key = f"group-{group_position}"
                    indexes = {occurrence_id: index for index, occurrence_id in enumerate(self.occurrence_ids[group_key], start=1)}
                    field_names = [
                        (f"{group_key}-{indexes[item['occurrence_id']]}-question-{placement.position}", item.get("value"))
                        for item in payload_items or []
                    ]

                for field_name, value in field_names:
                    values, comment = stored_value_inputs(value)
                    if values or isinstance(value, dict):
                        data.setlist(field_name, values)
                    if comment:
                        data[f"{field_name}-comment"] = comment

        self.answers = data.copy() if data is not None else QueryDict()
        super().__init__(data=self.answers if data is not None else None, use_required_attribute=False)
        self.sections: list[PageSection] = []
        self.counts: dict[str, int] = {}
        self.active_fields: list[str] = []
        self.group_members: dict[str, tuple[str, int]] = {}

        child_placements = ProcedureTemplateQuestionPlacement.objects.select_related("question").prefetch_related(
            "question__translations", "question__choices__translations"
        )
        placements = page.placements.select_related("question", "question_group").prefetch_related(
            "question__translations",
            "question__choices__translations",
            "question_group__translations",
            Prefetch("question_group__questions", queryset=child_placements),
        )
        rules: dict[int, list[tuple[str, str, bool]]] = {}
        for target, position, in_group, choice in page.template_version.conditional_questions.filter(
            Q(trigger_question__page=page) | Q(trigger_question__parent_group__placement__page=page)
        ).values_list("target_id", "trigger_question__position", "trigger_question__parent_group_id", "trigger_choice__reference"):
            rules.setdefault(target, []).append((f"question-{position}", str(choice), in_group is not None))

        def display(placement, prefix=""):
            if not placement.is_conditional:
                return True, ""
            triggers = [(f"{prefix if in_group else ''}{name}", choice) for name, choice, in_group in rules.get(placement.pk, ())]
            visible = data is not None and any(choice in data.getlist(name) for name, choice in triggers)
            return visible, json.dumps(triggers)

        for placement in placements:
            visible, conditions = display(placement)
            group = placement.question_group
            if group is None:
                self.sections.append(PageSection(rows=[[self._add_question(placement, "", visible, conditions)]]))
                continue

            key = f"group-{placement.position}"
            count = max(group.min_occurrences, min(group.max_occurrences, (counts or {}).get(key, group.min_occurrences)))
            self.counts[key] = count
            section = PageSection(
                key=key,
                title=str(group),
                minimum=group.min_occurrences,
                maximum=group.max_occurrences,
                visible=visible,
                conditions=conditions,
            )
            questions = list(group.questions.all())
            for index in range(count):
                row = []
                prefix = f"{key}-{index + 1}-"
                for child in questions:
                    child_visible, child_conditions = display(child, prefix)
                    item = self._add_question(
                        child, prefix, visible and child_visible, child_conditions, allow_autofill=placement.autofill_allowed
                    )
                    for bound_field in item.fields:
                        self.group_members[bound_field.name] = (section.title, index + 1)
                    row.append(item)
                section.rows.append(row)
            self.sections.append(section)

    def _add_question(self, placement, prefix, visible, conditions, *, allow_autofill=True):
        question = placement.question
        kind = ProcedureTemplateQuestion.Kind
        field_types = {
            kind.TEXT: forms.CharField,
            kind.INTEGER: forms.IntegerField,
            kind.EMAIL: forms.EmailField,
            kind.PHONE: PhoneNumberField,
            kind.DATE: forms.DateField,
            kind.COUNTRY: forms.ChoiceField,
            kind.REGION: forms.ChoiceField,
            kind.SINGLE_CHOICE: forms.ChoiceField,
            kind.SINGLE_WITH_COMMENT: forms.ChoiceField,
            kind.MULTIPLE_CHOICE: forms.MultipleChoiceField,
            kind.MULTIPLE_WITH_COMMENT: forms.MultipleChoiceField,
        }
        name = f"{prefix}question-{placement.position}"
        options = {
            "label": question.safe_translation_getter("label", any_language=True),
            "help_text": question.safe_translation_getter("help_text", default=""),
            "required": visible and placement.mandatory,
        }
        if question.question_type in question.CHOICE_TYPES:
            choices = [(str(choice.reference), str(choice)) for choice in question.choices.all()]
            options["choices"] = (
                choices
                if question.question_type in (kind.MULTIPLE_CHOICE, kind.MULTIPLE_WITH_COMMENT)
                else [("", _("Select an answer")), *choices]
            )
        elif question.question_type in (kind.COUNTRY, kind.REGION):
            options["choices"] = [("", _("Select an answer")), *(countries if question.question_type == kind.COUNTRY else REGIONAL_AREA)]
        elif question.question_type == kind.DATE:
            options.update(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"), input_formats=["%Y-%m-%d"])
        elif question.question_type == kind.TEXT:
            options.update(widget=forms.Textarea(attrs={"rows": 3}), max_length=4000)

        self.fields[name] = field_types[question.question_type](**options)
        if placement.mandatory:
            self.fields[name].widget.attrs["aria-required"] = "true"
        names = [name]
        if question.question_type in (kind.SINGLE_WITH_COMMENT, kind.MULTIPLE_WITH_COMMENT):
            comment = f"{name}-comment"
            self.fields[comment] = forms.CharField(
                label=_("Comment on %(question)s") % {"question": options["label"]},
                required=False,
                max_length=4000,
                widget=forms.Textarea(attrs={"rows": 2}),
            )
            names.append(comment)
        if visible:
            self.active_fields.extend(names)
        elif self.is_bound:
            for field_name in names:
                self.answers.pop(field_name, None)

        return QuestionInput(
            placement_id=placement.pk,
            question_type=question.question_type,
            fields=[self[field_name] for field_name in names],
            visible=visible,
            conditions=conditions,
            mandatory=placement.mandatory,
            autofill_question_id=placement.question_id if allow_autofill and placement.autofill_allowed else None,
        )

    def draft_answers(self) -> dict[str, list[str]]:
        answers = {name: self.answers.getlist(name) for name in self.active_fields if name in self.answers}
        for section in self.sections:
            for row in section.rows:
                for item in row:
                    name = f"{item.fields[0].name}-source"
                    source = self.answers.get(name, "")
                    if item.visible and item.autofill_question_id and 0 < len(source) <= 64:
                        answers[name] = [source]
        return answers

    def add_autofill_suggestions(self, answer: ProcedureTemplateAnswer) -> None:
        items = [item for section in self.sections for row in section.rows for item in row if item.autofill_question_id]
        if not items or answer.company_id is None or answer.public_id != answer.reference_group:
            return
        responses = (
            ProcedureQuestionResponse.objects.filter(
                procedure_answer__company_id=answer.company_id,
                procedure_answer__submission_date__isnull=False,
                placement__autofill_allowed=True,
                placement__question_id__in={item.autofill_question_id for item in items},
            )
            .filter(Q(placement__parent_group__isnull=True) | Q(placement__parent_group__placement__autofill_allowed=True))
            .exclude(procedure_answer__status=ProcedureTemplateAnswer.Status.UNSUBMITTED)
            .exclude(procedure_answer__reference_group=answer.reference_group)
            .select_related("placement", "procedure_answer__procedure_template__regulation")
            .prefetch_related("procedure_answer__procedure_template__regulation__translations")
            .order_by("-procedure_answer__submission_date", "-pk")
        )
        by_question: dict[int | None, list[tuple[ProcedureTemplateAnswer, Any]]] = {}
        for response in responses:
            entries = response.payload.get("occurrences", [response.payload])
            by_question.setdefault(response.placement.question_id, []).extend(
                (response.procedure_answer, entry.get("value")) for entry in entries
            )

        for item in items:
            primary, *comments = item.fields
            multiple = isinstance(primary.field, forms.MultipleChoiceField)
            choices = dict(cast("list[tuple[str, str]]", primary.field.choices)) if isinstance(primary.field, forms.ChoiceField) else {}
            seen = set()
            for source, value in by_question.get(item.autofill_question_id, ()):
                values, comment = stored_value_inputs(value)
                if not any(values) or (not multiple and len(values) != 1):
                    continue
                try:
                    primary.field.clean(values if multiple else values[0])
                    if comments:
                        comments[0].field.clean(comment)
                except ValidationError:
                    continue
                inputs = {primary.name: values}
                if comments:
                    inputs[comments[0].name] = [comment]
                label = ", ".join(str(choices.get(value, value)) for value in values)
                if comments and comment:
                    label = f"{label} — {comment}"
                suggestion = AutofillSuggestion(
                    source.reference, str(source.procedure_template.regulation), source.submission_date, label, json.dumps(inputs)
                )
                if (
                    item.taken_from is None
                    and self.answers.get(f"{primary.name}-source") == source.reference
                    and all(sorted(self.answers.getlist(name) or [""]) == sorted(values) for name, values in inputs.items())
                ):
                    item.taken_from = suggestion
                key = (tuple(sorted(values)), comment)
                if key in seen:
                    continue
                seen.add(key)
                item.suggestions.append(suggestion)

    def response_payloads(self) -> dict[int, dict[str, Any]]:
        payloads: dict[int, dict[str, Any]] = {}
        for section in self.sections:
            previous = self.occurrence_ids.get(section.key, [])
            for position, row in enumerate(section.rows, start=1):
                occurrence_id = None
                if section.key:
                    occurrence_id = (previous[position - 1] if position <= len(previous) else "") or str(uuid4())
                for item in row:
                    if not item.visible:
                        continue
                    answer, *comments = item.fields
                    value = self.cleaned_data[answer.name]
                    comment = self.cleaned_data[comments[0].name] if comments else ""
                    if (value is None or value == "" or value == []) and not comment:
                        continue

                    if isinstance(answer.field, forms.MultipleChoiceField):
                        value = {"choice_references": sorted(set(value))}
                    elif item.question_type in ProcedureTemplateQuestion.CHOICE_TYPES:
                        value = {"choice_reference": value or None}
                    elif isinstance(answer.field, forms.DateField):
                        value = value.isoformat()
                    elif isinstance(answer.field, PhoneNumberField):
                        value = value.as_rfc3966 if value.extension else value.as_e164
                    if comments:
                        value["comment"] = comment

                    if occurrence_id is None:
                        payloads[item.placement_id] = {"value": value}
                    else:
                        payloads.setdefault(item.placement_id, {"occurrences": []})["occurrences"].append(
                            {"occurrence_id": occurrence_id, "position": position, "value": value}
                        )
        return payloads

    def summary(self) -> list[tuple[str, str]]:
        rows = []
        for name in self.active_fields:
            value = self.cleaned_data[name]
            form_field = self.fields[name]
            if value is None or value == "" or value == []:
                value = ""
            elif isinstance(form_field, forms.ChoiceField):
                choices = dict(cast("list[tuple[str, str]]", form_field.choices))
                value = "\n".join(str(choices[item]) for item in value) if isinstance(value, list) else str(choices[value])
            label = str(form_field.label)
            if name in self.group_members:
                group, number = self.group_members[name]
                label = _("%(group)s %(number)s — %(label)s") % {"group": group, "number": number, "label": label}
            rows.append((label, str(formats.localize(value))))
        return rows
