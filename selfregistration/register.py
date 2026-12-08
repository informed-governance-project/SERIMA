"""The register: its columns, the values regulators save to it, and the table built from them."""

import datetime as dt
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from django.utils import formats, timezone
from django_countries import countries

from governanceplatform.models import RegulatorUser, User
from incidents.globals import REGIONAL_AREA

from .models import (
    ProcedureTemplate,
    ProcedureTemplateAnswer,
    ProcedureTemplateQuestion,
    RegisterColumn,
    RegisterEntry,
    RegisterValue,
)

if TYPE_CHECKING:
    from django.db.models import QuerySet


# The register's own columns, shown before the configured ones; they are also its sort keys.
DATE_COLUMNS = ("registered_at", "first_registered_at")


def register_templates(user: User) -> QuerySet[ProcedureTemplate]:
    """The template editions whose register the user may read: those of their regulators with the module enabled."""
    regulators = RegulatorUser.objects.filter(user=user, regulator__functionalities__type="selfregistration").values("regulator_id")
    return ProcedureTemplate.objects.filter(regulator__in=regulators).exclude(state=ProcedureTemplate.State.DRAFT)


def register_column_keys(user: User) -> tuple[str, ...]:
    """The keys of every register column the user can show or hide, in any form version they can read."""
    references = RegisterColumn.objects.filter(procedure_template__in=register_templates(user)).values_list("reference", flat=True)
    return (*DATE_COLUMNS, *(str(reference) for reference in references))


def template_columns(template: ProcedureTemplate) -> list[RegisterColumn]:
    return list(
        template.register_columns.select_related("placement__question").prefetch_related(
            "translations", "placement__question__translations", "placement__question__choices__translations"
        )
    )


def format_payload(question: ProcedureTemplateQuestion, payload: dict[str, Any]) -> str:
    """The text of a stored response, in the active language."""
    value = payload.get("value")
    if value is None:
        return ""
    if isinstance(value, dict):
        labels = {str(choice.reference): str(choice) for choice in question.choices.all()}
        references = value.get("choice_references") or ([value["choice_reference"]] if value.get("choice_reference") else [])
        selected = ", ".join(labels.get(reference, reference) for reference in references)
        return " — ".join(filter(None, (selected, value.get("comment", ""))))
    kind = ProcedureTemplateQuestion.Kind
    if question.question_type == kind.DATE:
        return formats.date_format(dt.date.fromisoformat(value), "d/m/y")
    if question.question_type == kind.COUNTRY:
        return countries.name(value) or value
    if question.question_type == kind.REGION:
        return str(dict(REGIONAL_AREA).get(value, value))
    return str(value)


@dataclass
class PopulationRow:
    column: RegisterColumn
    submitted: str
    value: str
    previous: RegisterValue | None = None

    @property
    def name(self) -> str:
        return f"column-{self.column.pk}"

    @property
    def edit(self) -> RegisterValue | None:
        """The earlier correction this row's value comes from, if any."""
        return self.previous if self.previous and self.previous.edited_at and self.previous.value == self.value else None


def population_rows(answer: ProcedureTemplateAnswer, entry: RegisterEntry | None) -> list[PopulationRow]:
    """One row per register column, prefilled with what saving this version would store.

    A correction saved for an earlier version is kept while the operator's answer to that field is unchanged."""
    columns = template_columns(answer.procedure_template)
    payloads = dict(
        answer.question_responses.filter(placement__in=[column.placement_id for column in columns]).values_list("placement_id", "payload")
    )
    saved = {value.column_id: value for value in entry.values.all()} if entry else {}
    already_saved = entry is not None and entry.answer_id == answer.pk
    rows = []
    for column in columns:
        submitted = format_payload(column.placement.question, payloads.get(column.placement_id, {}))
        row = PopulationRow(column, submitted, submitted, saved.get(column.pk))
        if row.previous and (already_saved or (row.previous.edited_at and row.previous.submitted_value == submitted)):
            row.value = row.previous.value
        rows.append(row)
    return rows


def save_to_register(answer: ProcedureTemplateAnswer, rows: list[PopulationRow], values: dict[str, str], user: User) -> RegisterEntry:
    """Point the entity's register entry at this version and store its values. Call it with the version's group locked."""
    now = timezone.now()
    name = (user.get_full_name() or user.email)[:255]
    entry, created = RegisterEntry.objects.get_or_create(
        reference_group=answer.reference_group,
        defaults={"answer": answer, "first_registered_at": now, "registered_at": now, "registered_by": user, "registered_by_name": name},
    )
    if not created:
        entry.answer, entry.registered_at, entry.registered_by, entry.registered_by_name = answer, now, user, name
        entry.save()
    for row in rows:
        value = values[row.name]
        row.value = value
        if value == row.submitted:
            edit: dict[str, Any] = {"edited_by": None, "edited_by_name": "", "edited_at": None}
        elif kept := row.edit:
            edit = {"edited_by_id": kept.edited_by_id, "edited_by_name": kept.edited_by_name, "edited_at": kept.edited_at}
        else:
            edit = {"edited_by": user, "edited_by_name": name, "edited_at": now}
        RegisterValue.objects.update_or_create(
            entry=entry, column=row.column, defaults={"submitted_value": row.submitted, "value": value, **edit}
        )
    return entry


@dataclass
class RegisterRow:
    entry: RegisterEntry
    cells: list[str]


def register_entries(template: ProcedureTemplate) -> QuerySet[RegisterEntry]:
    return RegisterEntry.objects.filter(answer__procedure_template=template).select_related("answer").order_by("-registered_at", "-pk")


def register_rows(entries: list[RegisterEntry], columns: list[RegisterColumn]) -> list[RegisterRow]:
    """The table rows of a page of entries: one cell per register column, in column order."""
    values = {
        (entry_id, column_id): value
        for entry_id, column_id, value in RegisterValue.objects.filter(entry__in=entries, column__in=columns).values_list(
            "entry_id", "column_id", "value"
        )
    }
    return [RegisterRow(entry=entry, cells=[values.get((entry.pk, column.pk), "") for column in columns]) for entry in entries]
