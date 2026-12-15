"""The register: its columns, the values regulators save to it, and the table built from them."""

import datetime as dt
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from django.db.models import F
from django.utils import formats, timezone
from django.utils.translation import gettext as _
from django_countries import countries

from governanceplatform.helpers import format_export_datetime
from incidents.globals import REGIONAL_AREA

from .access_control import register_templates
from .helpers import export_response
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
    from django.http import HttpResponse

    from governanceplatform.models import User


# The register's own columns, shown before the configured ones; they are also its sort keys.
DATE_COLUMNS = ("registered_at", "first_registered_at")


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
    kind = ProcedureTemplateQuestion.Kind
    if question.question_type in (kind.COUNTRY, kind.REGION):
        codes = value["choice_references"] if isinstance(value, dict) else [value]
        if question.question_type == kind.COUNTRY:
            return ", ".join(str(countries.name(code) or code) for code in codes)
        regions = dict(REGIONAL_AREA)
        return ", ".join(str(regions.get(code, code)) for code in codes)
    if isinstance(value, dict):
        labels = {str(choice.reference): str(choice) for choice in question.choices.all()}
        references = value.get("choice_references") or ([value["choice_reference"]] if value.get("choice_reference") else [])
        selected = ", ".join(labels.get(reference, reference) for reference in references)
        return " — ".join(filter(None, (selected, value.get("comment", ""))))
    if question.question_type == kind.DATE:
        return formats.date_format(dt.date.fromisoformat(value), "d/m/y")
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


def register_versions(user: User) -> tuple[list[tuple[str, list[ProcedureTemplate]]], ProcedureTemplate | None]:
    """The registers the regulator user may read, labelled and sorted by label, each with its form versions newest first,
    and the register opened by default: the published version of the most recently published one."""
    templates = list(
        register_templates(user)
        .select_related("regulation", "regulator")
        .prefetch_related("translations", "regulation__translations", "regulator__translations")
        .order_by(F("published_at").desc(nulls_last=True), "-pk")
    )
    # Each regulator and regulation has its own register, split by template edition.
    versions: dict[tuple[int, int], list[ProcedureTemplate]] = {}
    for candidate in templates:
        versions.setdefault(register_scope(candidate), []).append(candidate)
    several_regulators = len({regulator for regulator, _regulation in versions}) > 1
    groups = sorted(
        (
            (f"{editions[0].regulation} — {editions[0].regulator}" if several_regulators else str(editions[0].regulation), editions)
            for editions in versions.values()
        ),
        key=lambda group: group[0].casefold(),
    )
    first = next(iter(versions.values()), [])
    default = next((item for item in first if item.state == ProcedureTemplate.State.PUBLISHED), next(iter(first), None))
    return groups, default


def register_scope(template: ProcedureTemplate) -> tuple[int, int]:
    return template.regulator_id, template.regulation_id


def edition_label(template: ProcedureTemplate) -> str:
    published = formats.date_format(timezone.localtime(template.published_at), "SHORT_DATE_FORMAT") if template.published_at else ""
    if template.state == ProcedureTemplate.State.PUBLISHED:
        return _("Current version (%(date)s)") % {"date": published}
    return _("Archived version (%(date)s)") % {"date": published}


def register_export_file(template: ProcedureTemplate, file_format: str) -> HttpResponse:
    columns = template_columns(template)
    table: list[list[str]] = [
        [_("Last update"), _("Creation date"), *(str(column) for column in columns)],
        *(
            [format_export_datetime(row.entry.registered_at), format_export_datetime(row.entry.first_registered_at), *row.cells]
            for row in register_rows(list(register_entries(template)), columns)
        ),
    ]
    return export_response("SR_register", str(template.regulation), table, file_format)
