#!/usr/bin/env python3

import datetime as dt
import os
from collections import defaultdict
from pathlib import Path

from celery import shared_task
from django.conf import settings
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Group
from django.db.models import Prefetch, QuerySet
from django.utils import timezone, translation
from django.utils.translation import gettext_lazy as _

from governanceplatform.email import send_html_email
from governanceplatform.globals import EXPORT
from governanceplatform.helpers import (
    format_export_datetime,
    render_to_string_multi_languages,
    write_tables_xlsx,
    write_tables_zip,
)
from governanceplatform.models import Regulation, User
from governanceplatform.tasks import store_async_pdf

# Celery autodiscovery imports only this module; importing the scripts here is what
# registers their scheduled tasks.
from incidents.scripts import (
    connector_delivery,
    email_reminder,
    incident_cleaning,
    log_cleaning,
    workflow_update_status,
)

from .access_control import get_exportable_incidents
from .globals import INCIDENT_EXPORT_DETAILED_COLUMNS, INCIDENT_EXPORT_MODES, INCIDENT_EXPORT_SUMMARY_COLUMNS, REPORT_STATUS_MAP
from .helpers import is_deadline_exceeded
from .models import Answer, Incident, IncidentExport, IncidentWorkflow, SectorRegulation, SectorRegulationWorkflow, Workflow
from .pdf_generation import get_pdf_report

__all__ = ["connector_delivery", "email_reminder", "incident_cleaning", "log_cleaning", "workflow_update_status"]


@shared_task(bind=True)
def generate_incident_pdf_task(self, incident_id: int, incident_workflow_id: int | None, language: str):
    incident = Incident.objects.get(pk=incident_id)
    incident_workflow = IncidentWorkflow.objects.get(pk=incident_workflow_id) if incident_workflow_id else None

    with translation.override(language):
        pdf_report = get_pdf_report(incident, incident_workflow)

    store_async_pdf(self.request.id, pdf_report)


def get_latest_reports(incidents: QuerySet[Incident], workflow_ids: list | None = None) -> QuerySet[IncidentWorkflow]:
    """The latest version of each report of the incidents, the one the dashboard links to."""
    # A deleted report leaves its versions behind with no report, and nothing to export them under.
    queryset = IncidentWorkflow.objects.filter(incident__in=incidents.values("id"), workflow__isnull=False)
    if workflow_ids:
        queryset = queryset.filter(workflow_id__in=workflow_ids)
    return queryset.order_by("incident_id", "workflow_id", "-timestamp").distinct("incident_id", "workflow_id")


def format_yes_no(value: bool) -> str:
    return str(_("Yes") if value else _("No"))


def format_contact(firstname: str, lastname: str, email: str, telephone: str) -> str:
    return ", ".join([f"{firstname} {lastname}", email, telephone])


def format_report_statuses(incident: Incident, workflows: list[Workflow], latest_by_workflow: dict[int, IncidentWorkflow]) -> str:
    """Every report of the incident's workflow with its status, as the dashboard lists them.

    A report not submitted yet is unsubmitted or overdue depending on its deadline.
    """
    statuses = []
    for workflow in workflows:
        latest = latest_by_workflow.get(workflow.id)
        status = latest.review_status if latest else is_deadline_exceeded(workflow, incident)
        statuses.append(f"{workflow}: {REPORT_STATUS_MAP.get(status, REPORT_STATUS_MAP['UNDE'])['label']}")
    return "; ".join(statuses)


def get_summary_table(incidents: QuerySet[Incident]) -> tuple[list[list], set[int]]:
    """One row per incident, with the columns of the dashboard."""
    latest_reports: dict[int, dict[int, IncidentWorkflow]] = defaultdict(dict)
    for report in get_latest_reports(incidents).select_related("report_timeline"):
        latest_reports[report.incident_id][report.workflow_id] = report

    incidents = (
        Incident.objects.filter(id__in=incidents.values("id"))
        .select_related("company", "regulator", "sector_regulation__regulation")
        .prefetch_related("affected_sectors")
        .order_by("-incident_notification_date")
    )

    workflows_by_sector_regulation: dict[int, list[Workflow]] = {}
    rows = [[str(column) for column in INCIDENT_EXPORT_SUMMARY_COLUMNS]]
    for incident in incidents:
        if incident.sector_regulation_id not in workflows_by_sector_regulation:
            workflows_by_sector_regulation[incident.sector_regulation_id] = incident.get_all_workflows()
        latest_by_workflow = latest_reports[incident.id]
        # The dates come from the latest report of any kind, as on the dashboard.
        latest = max(latest_by_workflow.values(), key=lambda report: report.timestamp, default=None)
        timeline = latest.report_timeline if latest else None
        rows.append(
            [
                incident.get_incident_status_display(),
                format_yes_no(incident.is_significative_impact),
                format_export_datetime(incident.incident_last_update),
                format_export_datetime(incident.incident_notification_date),
                format_export_datetime(incident.incident_detection_date),
                format_export_datetime(timeline.incident_starting_date if timeline else None),
                format_export_datetime(timeline.incident_resolution_date if timeline else None),
                str(incident.company_or_regulator_acronym),
                str(incident.company_or_regulator_name),
                str(incident.sector_regulation.regulation),
                str(incident.sector_regulation),
                incident.incident_id,
                ", ".join(sector.get_safe_translation() for sector in incident.affected_sectors.all()),
                format_report_statuses(incident, workflows_by_sector_regulation[incident.sector_regulation_id], latest_by_workflow),
            ]
        )
    return rows, {incident.id for incident in incidents}


# A detailed row maps each column to its place in the table and its value. The place
# comes from the questionnaire rather than from the first row holding the column, which
# would push a column only later incidents fill, such as a free text, to the end.
DetailedRow = dict[str, tuple[tuple, str]]

FIXED_COLUMNS, SECTOR_COLUMNS, ANSWER_COLUMNS, IMPACT_COLUMNS = range(4)
# After every option of its question, however many were ticked.
DETAILS_PLACE = float("inf")


def get_answer_columns(answer: Answer) -> DetailedRow:
    question_options = answer.question_options
    question = question_options.question
    question_place = (ANSWER_COLUMNS, question_options.category_option.position, question_options.position, question.id)
    label = str(question)
    text = str(answer).replace(";", ",")
    options = [str(option).replace(";", ",") for option in answer.predefined_answers.all()]
    columns: DetailedRow = {}

    if question.question_type in ("SO", "ST"):
        columns[label] = ((*question_place, 0), ", ".join(options))
    elif question.question_type in ("MULTI", "MT"):
        for idx, option in enumerate(options, start=1):
            columns[f"{label} {idx}"] = ((*question_place, idx), option)
    elif question.question_type in ("CL", "RL"):
        for idx, item in enumerate(text.split(","), start=1):
            columns[f"{label} {idx}"] = ((*question_place, idx), item.strip())
    else:
        columns[label] = ((*question_place, 0), text)

    # The free text of a choice question has a column of its own, so the options can be
    # filtered on without the text getting in the way.
    if question.question_type in ("ST", "MT") and text:
        columns[f"{label} - {_('Details')}"] = ((*question_place, DETAILS_PLACE), text)

    return columns


def get_detailed_row(report: IncidentWorkflow) -> DetailedRow:
    incident = report.incident
    timeline = report.report_timeline
    values = [
        incident.company.name if incident.company else str(incident.legal_entity_name),
        incident.incident_id,
        format_export_datetime(incident.incident_notification_date),
        format_export_datetime(timeline.incident_detection_date if timeline else None),
        format_export_datetime(timeline.incident_starting_date if timeline else None),
        format_export_datetime(timeline.incident_resolution_date if timeline else None),
        str(incident.sector_regulation.regulation),
        str(incident.sector_regulation),
        format_yes_no(incident.is_significative_impact),
        incident.get_incident_status_display(),
        format_contact(incident.contact_firstname, incident.contact_lastname, incident.contact_email, incident.contact_telephone),
        format_contact(incident.technical_firstname, incident.technical_lastname, incident.technical_email, incident.technical_telephone),
        str(report.workflow),
        report.get_review_status_display(),
        format_export_datetime(report.timestamp),
    ]
    fixed_columns = zip(INCIDENT_EXPORT_DETAILED_COLUMNS, values, strict=True)
    row: DetailedRow = {str(column): ((FIXED_COLUMNS, idx), value) for idx, (column, value) in enumerate(fixed_columns)}

    for idx, sector in enumerate(incident.affected_sectors.all(), start=1):
        row[f"{_('Impacted sectors')} {idx}"] = ((SECTOR_COLUMNS, idx), str(sector).replace(" → ", " -> "))

    for answer in report.answer_set.all():
        row.update(get_answer_columns(answer))

    impact_labels = sorted(
        ((impact.safe_translation_getter("label", any_language=True) or "", impact) for impact in report.impacts.all()),
        key=lambda labelled: labelled[0].casefold(),
    )
    for idx, (label, impact) in enumerate(impact_labels, start=1):
        for sector in impact.sectors.all():
            sector_label = sector.get_safe_translation()
            row[f"{sector_label} {_('Impact')} {idx}"] = ((IMPACT_COLUMNS, sector_label.casefold(), idx), label)

    return row


def get_detailed_tables(incidents: QuerySet[Incident], workflow_ids: list) -> tuple[list[tuple[str, list[list]]], set[int]]:
    """One table per workflow and report, since each report asks questions of its own."""
    answers = (
        Answer.objects.select_related("question_options__question", "question_options__category_option")
        .prefetch_related("predefined_answers", "question_options__question__translations")
        .order_by("question_options__category_option__position", "question_options__position")
    )
    reports = (
        get_latest_reports(incidents, workflow_ids)
        .select_related("workflow", "report_timeline", "incident__company", "incident__sector_regulation__regulation")
        .prefetch_related(
            "incident__affected_sectors",
            Prefetch("answer_set", queryset=answers),
            "impacts__sectors",
        )
    )

    rows_by_table: dict[tuple[SectorRegulation, Workflow], list[tuple[dt.datetime, DetailedRow]]] = defaultdict(list)
    for report in reports:
        table = (report.incident.sector_regulation, report.workflow)
        rows_by_table[table].append((report.incident.incident_notification_date, get_detailed_row(report)))

    # Within a workflow, the tables follow the order in which its reports are submitted.
    positions = {
        (sector_regulation_id, workflow_id): position
        for sector_regulation_id, workflow_id, position in SectorRegulationWorkflow.objects.filter(
            sector_regulation__in={sector_regulation for sector_regulation, _workflow in rows_by_table},
        ).values_list("sector_regulation_id", "workflow_id", "position")
    }

    def table_order(table: tuple[SectorRegulation, Workflow]) -> tuple:
        sector_regulation, workflow = table
        return (str(sector_regulation).casefold(), sector_regulation.id, positions.get((sector_regulation.id, workflow.id), 0), workflow.id)

    tables = []
    for table in sorted(rows_by_table, key=table_order):
        dated_rows = sorted(rows_by_table[table], key=lambda dated_row: dated_row[0], reverse=True)
        rows = [{column: value for column, (_place, value) in row.items()} for _date, row in dated_rows]
        places = {column: place for _date, row in dated_rows for column, (place, _value) in row.items()}
        columns = sorted(places, key=places.__getitem__)
        sector_regulation, workflow = table
        tables.append((f"{sector_regulation} - {workflow}", [columns, *[[row.get(column, "") for column in columns] for row in rows]]))

    return tables, {report.incident_id for report in reports}


def describe_selection(objects) -> str:
    return ", ".join(str(obj) for obj in objects) or str(_("All"))


def get_incident_export_metadata(user: User, filters: dict, row_count: int) -> list[list[str]]:
    """Record what produced the file, so it stays interpretable once it leaves the platform."""
    metadata = [
        [str(_("Author")), f"{user.get_full_name()} ({user.email})"],
        [str(_("Export date")), format_export_datetime(timezone.now())],
        [str(_("Export type")), str(dict(INCIDENT_EXPORT_MODES)[filters["mode"]])],
        [str(_("Regulation")), describe_selection(Regulation.objects.filter(id=filters["regulation"]))],
        [str(_("Workflow")), describe_selection(SectorRegulation.objects.filter(id__in=filters["sectorregulations"]))],
    ]
    if filters["mode"] == "detailed":
        metadata.append([str(_("Report")), describe_selection(Workflow.objects.filter(id__in=filters["workflows"]))])
    metadata += [
        [str(_("From")), dt.date.fromisoformat(filters["from_date"]).strftime("%d/%m/%y")],
        [str(_("To")), dt.date.fromisoformat(filters["to_date"]).strftime("%d/%m/%y")],
        [str(_("File format")), filters["file_format"]],
        [str(_("Number of rows")), str(row_count)],
    ]
    return metadata


def log_incident_export(user: User, incidents: QuerySet[Incident], filters: dict, row_count: int) -> None:
    """One entry per exported incident, each holding the parameters of the export."""
    change_message = (
        "A total of {count} rows were exported ({mode}) from regulation {regulation} "
        "[workflows: {sectorregulations} - reports: {workflows}] within date range ({from_date} - {to_date})."
    ).format(
        count=row_count,
        mode=filters["mode"],
        regulation=describe_selection(Regulation.objects.filter(id=filters["regulation"])),
        sectorregulations=describe_selection(SectorRegulation.objects.filter(id__in=filters["sectorregulations"])),
        workflows=describe_selection(Workflow.objects.filter(id__in=filters["workflows"])),
        from_date=filters["from_date"],
        to_date=filters["to_date"],
    )
    LogEntry.objects.log_actions(
        user_id=user.id,
        queryset=incidents,
        action_flag=EXPORT,
        change_message=change_message,
    )


def send_incident_export_notification(incidents: QuerySet[Incident]) -> None:
    """Warn the platform administrators that incidents left the platform."""
    email_list = User.objects.filter(groups__in=Group.objects.filter(name="PlatformAdmin")).values_list("email", flat=True)
    regulations = Regulation.objects.filter(sectorregulation__incident__in=incidents).distinct()
    html_message = render_to_string_multi_languages(
        "emails/incident_mass_export.html",
        {"regulation": ", ".join(str(regulation) for regulation in regulations), "site_name": settings.SITE_NAME},
    )
    with translation.override(settings.LANGUAGE_CODE):
        subject = _("[{site}] New incident mass export").format(site=settings.SITE_NAME)
    send_html_email(subject, html_message, list(email_list))


@shared_task
def generate_incident_export_task(export_id: int, user_id: int, filters: dict, language: str):
    """Build the export file, then log it once and warn the platform administrators once.

    No autoretry: a retry would write a second log entry and send a second e-mail for the
    same export.
    """
    export = IncidentExport.objects.get(pk=export_id)
    user = User.objects.get(pk=user_id)

    try:
        with translation.override(language):
            incidents = get_exportable_incidents(user, filters)
            if filters["mode"] == "summary":
                summary_rows, exported_ids = get_summary_table(incidents)
                tables = [(str(_("Incidents")), summary_rows)]
            else:
                tables, exported_ids = get_detailed_tables(incidents, filters["workflows"])
            row_count = sum(len(rows) - 1 for _title, rows in tables)
            tables.append((str(_("Metadata")), get_incident_export_metadata(user, filters, row_count)))

            file_path = export.get_file_path()
            os.makedirs(os.path.dirname(file_path), exist_ok=True)

            if filters["file_format"] == "xlsx":
                write_tables_xlsx(file_path, tables)
            else:
                write_tables_zip(file_path, tables)
    except Exception:
        export.task_status = "FAIL"
        export.save()
        # A failed export can leave a partial file, which must not outlive a successful one.
        cleanup_incident_export_file.apply_async(kwargs={"export_id": export.id}, countdown=3600)
        raise

    export.task_status = "DONE"
    export.save()

    exported_incidents = Incident.objects.filter(id__in=exported_ids)
    log_incident_export(user, exported_incidents, filters, row_count)
    send_incident_export_notification(exported_incidents)

    cleanup_incident_export_file.apply_async(kwargs={"export_id": export.id}, countdown=3600)


@shared_task
def cleanup_incident_export_file(export_id: int):
    try:
        export = IncidentExport.objects.get(pk=export_id)
    except IncidentExport.DoesNotExist:
        return

    Path(export.get_file_path()).unlink(missing_ok=True)
    export.delete()
