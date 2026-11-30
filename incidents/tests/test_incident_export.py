import csv
import datetime as dt
import io
import zipfile
from unittest.mock import patch

import openpyxl
import pytest
from django.contrib.admin.models import LogEntry
from django.core import mail
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.translation import gettext as _
from kombu.exceptions import OperationalError

from governanceplatform.globals import EXPORT
from governanceplatform.helpers import get_export_table_names
from governanceplatform.models import ObserverUser, RegulatorUser
from incidents.forms import ExportIncidentsForm
from incidents.models import (
    Answer,
    Incident,
    IncidentExport,
    IncidentWorkflow,
    PredefinedAnswer,
    QuestionOptions,
    SectorRegulation,
    SectorRegulationWorkflow,
)
from incidents.tasks import cleanup_incident_export_file, generate_incident_export_task

# Reports 1 ("Reg 1 preli") and 2 ("Reg 1 final") belong, in that order, to sector
# regulation 1 ("asectorial workflow"), which both seeded incidents follow.
REPORT_PRELIMINARY = 1
REPORT_FINAL = 2
# Seeded as a Multiple Choice + Free Text question of report 1, whose option 3 is "Yes".
MT_QUESTION = 2
MT_QUESTION_LABEL = "Notification to other regulator in the context of other regulation?"
MT_OPTION_YES = 3
# Seeded as a Single Option Choice question placed before it in report 1, whose option 1 is "Yes".
SO_QUESTION = 1
SO_QUESTION_LABEL = "Is it a recurrent issue?"
SO_OPTION_YES = 1
# One table per workflow and report; Excel cuts sheet names to 31 characters.
PRELI_SHEET = "asectorial workflow - Reg 1 pre"
FINAL_SHEET = "asectorial workflow - Reg 1 fin"


def get_user(populate_incident_db, email):
    return next(u for u in populate_incident_db["users"] if u.email == email)


@pytest.fixture
def regulator_admin(populate_incident_db):
    user = get_user(populate_incident_db, "regadmin@reg1.lu")
    RegulatorUser.objects.filter(user=user, regulator=user.regulators.first()).update(
        is_regulator_administrator=True,
        can_export_incidents=True,
    )
    return user


@pytest.fixture
def incident(populate_incident_db):
    return next(i for i in populate_incident_db["incidents"] if i.incident_id == "XXXX-SSS-SSS-0001-2005")


def submit_report(incident, report_id, timestamp=None):
    return IncidentWorkflow.objects.create(
        incident=incident,
        workflow_id=report_id,
        timestamp=timestamp or timezone.now(),
    )


def answer(incident_workflow, question_id, text="", option_ids=()):
    question_options = QuestionOptions.objects.get(report=incident_workflow.workflow, question_id=question_id)
    created = Answer.objects.create(incident_workflow=incident_workflow, question_options=question_options, answer=text)
    created.predefined_answers.set(PredefinedAnswer.objects.filter(id__in=option_ids))
    return created


def build_filters(**overrides):
    today = timezone.localdate()
    filters: dict[str, object] = {
        "mode": "detailed",
        "regulation": None,
        "sectorregulations": [],
        "workflows": [],
        "from_date": (today - dt.timedelta(days=1)).isoformat(),
        "to_date": today.isoformat(),
        "file_format": "xlsx",
    }
    filters.update(overrides)
    return filters


def run_export(user, filters, settings, tmp_path, language="en"):
    """Run the task in-process, as CI has no broker to hand it to."""
    settings.PRIVATE_FILES_ROOT = str(tmp_path)
    export = IncidentExport.objects.create(user=user, filename="NI_export.xlsx")
    with patch("incidents.tasks.cleanup_incident_export_file.apply_async"):
        generate_incident_export_task(export.id, user.id, filters, language)
    export.refresh_from_db()
    return export


def load_workbook(export):
    """The stored file is an opaque uuid with no extension, so openpyxl gets a handle."""
    with open(export.get_file_path(), "rb") as export_file:
        return openpyxl.load_workbook(export_file)


def sheet_as_dicts(worksheet):
    rows = list(worksheet.iter_rows(values_only=True))
    return [dict(zip(rows[0], row, strict=True)) for row in rows[1:]]


def post_export(client, **data):
    today = timezone.localdate().isoformat()
    payload = {"mode": "detailed", "from_date": today, "to_date": today, "file_format": "xlsx"}
    payload.update(data)
    return client.post(reverse("export_incidents"), payload)


def test_table_names_are_cut_to_the_length_asked():
    assert get_export_table_names(["x" * 40], max_length=31) == ["x" * 31]


def test_table_names_keep_their_length_without_a_limit():
    assert get_export_table_names(["x" * 40]) == ["x" * 40]


def test_table_names_replace_the_characters_excel_refuses():
    assert get_export_table_names(["a/b:c*d?[e]\\f"]) == ["a-b-c-d--e--f"]


def test_table_names_tell_apart_titles_that_collide_once_cut():
    names = get_export_table_names(["x" * 40, "x" * 35, "X" * 31], max_length=31)

    assert names == ["x" * 31, "x" * 27 + " (2)", "X" * 27 + " (3)"]


@pytest.mark.django_db
def test_modal_maps_each_regulation_to_its_workflows_and_each_workflow_to_its_reports(otp_client, regulator_admin):
    response = otp_client(regulator_admin).get(reverse("export_incidents"))

    assert response.status_code == 200
    assert response.context["sectorregulations_by_regulation"] == {"2": [1]}
    assert sorted(response.context["reports_by_sectorregulation"]["1"]) == [REPORT_PRELIMINARY, REPORT_FINAL]


@pytest.mark.django_db
def test_export_is_forbidden_without_the_right(otp_client, populate_incident_db):
    user = get_user(populate_incident_db, "regadmin@reg1.lu")

    response = post_export(otp_client(user))

    assert response.status_code == 403


@pytest.mark.django_db
def test_operator_cannot_reach_the_export_status(otp_client, populate_incident_db):
    user = get_user(populate_incident_db, "opadmin@com1.lu")
    export = IncidentExport.objects.create(user=user, filename="NI_export.xlsx")

    response = otp_client(user).get(reverse("incident_export_status", args=[export.file_uuid]))

    assert response.status_code == 404


@pytest.mark.django_db
def test_export_dispatches_the_task_with_every_filter_left_open(otp_client, regulator_admin, incident):
    submit_report(incident, REPORT_PRELIMINARY)

    with patch("incidents.views.generate_incident_export_task.delay") as delay:
        delay.return_value.id = "task-id"
        response = post_export(otp_client(regulator_admin))

    assert response.status_code == 200
    export = IncidentExport.objects.get(file_uuid=response.json()["export_uuid"])
    assert export.task_id == "task-id"
    assert export.filename.startswith("NI_export_")
    filters = delay.call_args.args[2]
    assert (filters["regulation"], filters["sectorregulations"], filters["workflows"]) == (None, [], [])


@pytest.mark.django_db
def test_export_accepts_a_period_longer_than_two_years(otp_client, regulator_admin, incident):
    submit_report(incident, REPORT_PRELIMINARY)
    from_date = (timezone.localdate() - dt.timedelta(days=5 * 365)).isoformat()

    with patch("incidents.views.generate_incident_export_task.delay") as delay:
        delay.return_value.id = "task-id"
        response = post_export(otp_client(regulator_admin), from_date=from_date)

    assert response.status_code == 200


@pytest.mark.django_db
def test_export_refuses_a_period_ending_before_it_starts(otp_client, regulator_admin):
    today = timezone.localdate()

    response = post_export(
        otp_client(regulator_admin),
        from_date=today.isoformat(),
        to_date=(today - dt.timedelta(days=1)).isoformat(),
    )

    assert response.status_code == 400
    assert not IncidentExport.objects.exists()


@pytest.mark.django_db
def test_detailed_export_without_any_matching_report_queues_nothing(otp_client, regulator_admin, incident):
    with patch("incidents.views.generate_incident_export_task.delay") as delay:
        response = post_export(otp_client(regulator_admin))

    assert response.status_code == 400
    delay.assert_not_called()


@pytest.mark.django_db
def test_export_reports_a_dead_broker_and_keeps_no_job(otp_client, regulator_admin, incident):
    submit_report(incident, REPORT_PRELIMINARY)

    with patch("incidents.views.generate_incident_export_task.delay", side_effect=OperationalError):
        response = post_export(otp_client(regulator_admin))

    assert response.status_code == 400
    assert not IncidentExport.objects.exists()


@pytest.mark.django_db
def test_multiple_choice_free_text_details_get_their_own_column(regulator_admin, incident, settings, tmp_path):
    report = submit_report(incident, REPORT_PRELIMINARY)
    answer(report, MT_QUESTION, text="Notified to the DPA", option_ids=[MT_OPTION_YES])

    export = run_export(regulator_admin, build_filters(), settings, tmp_path)

    row = sheet_as_dicts(load_workbook(export)[PRELI_SHEET])[0]
    assert row[f"{MT_QUESTION_LABEL} 1"] == "Yes"
    assert row[f"{MT_QUESTION_LABEL} - Details"] == "Notified to the DPA"


@pytest.fixture
def older_incident(populate_incident_db, incident):
    """The other seeded incident, notified a day before, so its row comes second."""
    older = next(i for i in populate_incident_db["incidents"] if i != incident)
    Incident.objects.filter(pk=older.pk).update(incident_notification_date=timezone.now() - dt.timedelta(days=1))
    return older


@pytest.mark.django_db
def test_details_column_follows_its_options_even_when_only_a_later_row_fills_it(
    regulator_admin, populate_incident_db, incident, older_incident, settings, tmp_path
):
    newer_report = submit_report(incident, REPORT_PRELIMINARY)
    answer(newer_report, MT_QUESTION, option_ids=[MT_OPTION_YES])
    # Impact columns come after the answers, so a Details column placed by first appearance
    # would land after them.
    newer_report.impacts.add(populate_incident_db["incidents_impacts"][0])
    answer(submit_report(older_incident, REPORT_PRELIMINARY), MT_QUESTION, text="details", option_ids=[MT_OPTION_YES])

    export = run_export(regulator_admin, build_filters(), settings, tmp_path)

    headers = next(load_workbook(export)[PRELI_SHEET].iter_rows(values_only=True))
    assert headers.index(f"{MT_QUESTION_LABEL} - Details") == headers.index(f"{MT_QUESTION_LABEL} 1") + 1


@pytest.mark.django_db
def test_answer_columns_follow_the_questionnaire_order(regulator_admin, incident, older_incident, settings, tmp_path):
    answer(submit_report(incident, REPORT_PRELIMINARY), MT_QUESTION, option_ids=[MT_OPTION_YES])
    answer(submit_report(older_incident, REPORT_PRELIMINARY), SO_QUESTION, option_ids=[SO_OPTION_YES])

    export = run_export(regulator_admin, build_filters(), settings, tmp_path)

    headers = next(load_workbook(export)[PRELI_SHEET].iter_rows(values_only=True))
    assert headers.index(SO_QUESTION_LABEL) < headers.index(f"{MT_QUESTION_LABEL} 1")


@pytest.mark.django_db
def test_no_details_column_when_no_details_were_given(regulator_admin, incident, settings, tmp_path):
    report = submit_report(incident, REPORT_PRELIMINARY)
    answer(report, MT_QUESTION, option_ids=[MT_OPTION_YES])

    export = run_export(regulator_admin, build_filters(), settings, tmp_path)

    headers = next(load_workbook(export)[PRELI_SHEET].iter_rows(values_only=True))
    assert not any(header.endswith(" - Details") for header in headers)


@pytest.mark.django_db
def test_headers_follow_the_language_of_the_export(regulator_admin, incident, settings, tmp_path):
    submit_report(incident, REPORT_PRELIMINARY)
    with translation.override("de"):
        expected = [_("Operator Name"), _("Reference"), _("Report status")]
    assert expected != ["Operator Name", "Reference", "Report status"]

    export = run_export(regulator_admin, build_filters(), settings, tmp_path, language="de")

    headers = next(load_workbook(export).worksheets[0].iter_rows(values_only=True))
    assert [headers[0], headers[1], headers[13]] == expected


@pytest.mark.django_db
def test_detailed_export_has_one_sheet_per_report_in_workflow_order(regulator_admin, incident, settings, tmp_path):
    submit_report(incident, REPORT_FINAL)
    submit_report(incident, REPORT_PRELIMINARY)

    export = run_export(regulator_admin, build_filters(), settings, tmp_path)

    assert load_workbook(export).sheetnames == [PRELI_SHEET, FINAL_SHEET, "Metadata"]


@pytest.mark.django_db
def test_a_report_shared_by_two_workflows_gets_a_sheet_in_each(regulator_admin, populate_incident_db, incident, settings, tmp_path):
    first_workflow = incident.sector_regulation
    # Fixtures insert explicit primary keys, so the id sequence cannot be relied on here
    second_workflow = SectorRegulation.objects.create(id=100, regulation=first_workflow.regulation, regulator=first_workflow.regulator)
    second_workflow.set_current_language("en")
    second_workflow.name = "second workflow"
    second_workflow.save()
    SectorRegulationWorkflow.objects.create(sector_regulation=second_workflow, workflow_id=REPORT_PRELIMINARY, position=1)
    other_incident = next(i for i in populate_incident_db["incidents"] if i != incident)
    Incident.objects.filter(pk=other_incident.pk).update(sector_regulation=second_workflow)
    submit_report(incident, REPORT_PRELIMINARY)
    submit_report(other_incident, REPORT_PRELIMINARY)

    export = run_export(regulator_admin, build_filters(), settings, tmp_path)

    workbook = load_workbook(export)
    assert workbook.sheetnames == [PRELI_SHEET, "second workflow - Reg 1 preli", "Metadata"]
    assert [row["Reference"] for row in sheet_as_dicts(workbook["second workflow - Reg 1 preli"])] == [other_incident.incident_id]


@pytest.mark.django_db
def test_detailed_export_keeps_only_the_latest_version_of_a_report(regulator_admin, incident, settings, tmp_path):
    submit_report(incident, REPORT_PRELIMINARY, timestamp=timezone.now() - dt.timedelta(hours=2))
    latest = submit_report(incident, REPORT_PRELIMINARY)
    answer(latest, MT_QUESTION, text="latest", option_ids=[MT_OPTION_YES])

    export = run_export(regulator_admin, build_filters(), settings, tmp_path)

    rows = sheet_as_dicts(load_workbook(export)[PRELI_SHEET])
    assert len(rows) == 1
    assert rows[0][f"{MT_QUESTION_LABEL} - Details"] == "latest"


@pytest.mark.django_db
def test_report_filter_limits_the_sheets(regulator_admin, incident, settings, tmp_path):
    submit_report(incident, REPORT_PRELIMINARY)
    submit_report(incident, REPORT_FINAL)

    export = run_export(regulator_admin, build_filters(workflows=[REPORT_FINAL]), settings, tmp_path)

    assert load_workbook(export).sheetnames == [FINAL_SHEET, "Metadata"]


@pytest.mark.django_db
def test_csv_export_is_a_zip_with_one_file_per_report_under_its_full_name(regulator_admin, incident, settings, tmp_path):
    submit_report(incident, REPORT_PRELIMINARY)
    submit_report(incident, REPORT_FINAL)

    export = run_export(regulator_admin, build_filters(file_format="csv"), settings, tmp_path)

    with zipfile.ZipFile(export.get_file_path()) as archive:
        assert archive.namelist() == [
            "asectorial workflow - Reg 1 preli.csv",
            "asectorial workflow - Reg 1 final.csv",
            "Metadata.csv",
        ]
        rows = list(csv.reader(io.StringIO(archive.read("asectorial workflow - Reg 1 preli.csv").decode("utf-8-sig"))))
    assert rows[1][1] == incident.incident_id


@pytest.mark.django_db
def test_summary_export_has_one_row_per_incident(regulator_admin, populate_incident_db, incident, settings, tmp_path):
    export = run_export(regulator_admin, build_filters(mode="summary"), settings, tmp_path)

    workbook = load_workbook(export)
    assert workbook.sheetnames == ["Incidents", "Metadata"]
    references = [row["Reference"] for row in sheet_as_dicts(workbook["Incidents"])]
    assert sorted(references) == sorted(i.incident_id for i in populate_incident_db["incidents"])


@pytest.mark.django_db
def test_summary_export_lists_every_report_of_the_workflow_with_its_status(regulator_admin, incident, settings, tmp_path):
    report = submit_report(incident, REPORT_PRELIMINARY)
    IncidentWorkflow.objects.filter(pk=report.pk).update(review_status="DELIV")

    export = run_export(regulator_admin, build_filters(mode="summary"), settings, tmp_path)

    rows = {row["Reference"]: row for row in sheet_as_dicts(load_workbook(export)["Incidents"])}
    assert rows[incident.incident_id]["Reports"] == "Reg 1 preli: Under review; Reg 1 final: Unsubmitted"


@pytest.mark.django_db
def test_summary_export_lists_the_reports_of_an_incident_without_any_submitted(regulator_admin, incident, settings, tmp_path):
    export = run_export(regulator_admin, build_filters(mode="summary"), settings, tmp_path)

    rows = {row["Reference"]: row for row in sheet_as_dicts(load_workbook(export)["Incidents"])}
    assert rows[incident.incident_id]["Reports"] == "Reg 1 preli: Unsubmitted; Reg 1 final: Unsubmitted"


@pytest.mark.django_db
def test_export_leaves_out_incidents_of_another_regulator(populate_incident_db, incident, settings, tmp_path):
    user = get_user(populate_incident_db, "regadmin@reg2.lu")
    RegulatorUser.objects.filter(user=user).update(is_regulator_administrator=True, can_export_incidents=True)
    submit_report(incident, REPORT_PRELIMINARY)

    export = run_export(user, build_filters(mode="summary"), settings, tmp_path)

    assert sheet_as_dicts(load_workbook(export)["Incidents"]) == []


@pytest.mark.django_db
def test_observer_exports_the_incidents_of_its_regulations(populate_incident_db, incident, settings, tmp_path):
    user = get_user(populate_incident_db, "obsadm@cert1.lu")
    ObserverUser.objects.filter(user=user).update(can_export_incidents=True)
    submit_report(incident, REPORT_PRELIMINARY)

    export = run_export(user, build_filters(), settings, tmp_path)

    assert [row["Reference"] for row in sheet_as_dicts(load_workbook(export)[PRELI_SHEET])] == [incident.incident_id]


@pytest.mark.django_db
def test_export_logs_each_exported_incident_and_warns_the_platform_admins(regulator_admin, incident, settings, tmp_path):
    submit_report(incident, REPORT_PRELIMINARY)

    run_export(regulator_admin, build_filters(), settings, tmp_path)

    entries = LogEntry.objects.filter(action_flag=EXPORT)
    assert [entry.object_id for entry in entries] == [str(incident.id)]
    assert len(mail.outbox) == 1
    assert "pa@pa.lu" in mail.outbox[0].bcc


@pytest.mark.django_db
def test_a_failed_export_is_marked_failed_logs_nothing_and_is_cleaned_up(regulator_admin, incident, settings, tmp_path):
    submit_report(incident, REPORT_PRELIMINARY)
    settings.PRIVATE_FILES_ROOT = str(tmp_path)
    export = IncidentExport.objects.create(user=regulator_admin, filename="NI_export.xlsx")

    with (
        patch("incidents.tasks.write_tables_xlsx", side_effect=OSError),
        patch("incidents.tasks.cleanup_incident_export_file.apply_async") as cleanup,
        pytest.raises(OSError),
    ):
        generate_incident_export_task(export.id, regulator_admin.id, build_filters(), "en")

    assert IncidentExport.objects.get().task_status == "FAIL"
    assert not LogEntry.objects.filter(action_flag=EXPORT).exists()
    assert not mail.outbox
    cleanup.assert_called_once_with(kwargs={"export_id": export.id}, countdown=3600)


@pytest.mark.django_db
def test_an_unfinished_export_cannot_be_downloaded(otp_client, regulator_admin):
    export = IncidentExport.objects.create(user=regulator_admin, filename="NI_export.xlsx")

    response = otp_client(regulator_admin).get(reverse("download_incident_export", args=[export.file_uuid]))

    assert response.status_code == 404


@pytest.mark.django_db
def test_versions_of_a_deleted_report_are_left_out(regulator_admin, incident, settings, tmp_path):
    submit_report(incident, REPORT_PRELIMINARY)
    orphan = submit_report(incident, REPORT_FINAL)
    IncidentWorkflow.objects.filter(pk=orphan.pk).update(workflow=None)

    export = run_export(regulator_admin, build_filters(), settings, tmp_path)

    assert load_workbook(export).sheetnames == [PRELI_SHEET, "Metadata"]


@pytest.mark.django_db
def test_an_answer_longer_than_an_excel_cell_is_cut_and_marked(regulator_admin, incident, settings, tmp_path):
    report = submit_report(incident, REPORT_PRELIMINARY)
    answer(report, MT_QUESTION, text="x" * 40000, option_ids=[MT_OPTION_YES])

    export = run_export(regulator_admin, build_filters(), settings, tmp_path)

    details = sheet_as_dicts(load_workbook(export)[PRELI_SHEET])[0][f"{MT_QUESTION_LABEL} - Details"]
    assert len(details) == 32767
    assert details.endswith("…")


@pytest.mark.django_db
def test_a_csv_export_keeps_an_answer_longer_than_an_excel_cell(regulator_admin, incident, settings, tmp_path):
    report = submit_report(incident, REPORT_PRELIMINARY)
    answer(report, MT_QUESTION, text="x" * 40000, option_ids=[MT_OPTION_YES])

    export = run_export(regulator_admin, build_filters(file_format="csv"), settings, tmp_path)

    with zipfile.ZipFile(export.get_file_path()) as archive:
        content = archive.read("asectorial workflow - Reg 1 preli.csv").decode("utf-8-sig")
    assert "x" * 40000 in content


def test_the_multiselect_label_points_to_the_select():
    field = ExportIncidentsForm()["sectorregulations"]

    select_tag = str(field).split(">")[0]

    assert field.id_for_label == "sectorregulations"
    assert select_tag.count(" id=") == 1
    assert 'id="sectorregulations"' in select_tag


@pytest.mark.django_db
def test_download_is_refused_to_another_user(otp_client, regulator_admin, incident, populate_incident_db, settings, tmp_path):
    submit_report(incident, REPORT_PRELIMINARY)
    export = run_export(regulator_admin, build_filters(), settings, tmp_path)
    other = get_user(populate_incident_db, "obsadm@cert1.lu")
    ObserverUser.objects.filter(user=other).update(can_export_incidents=True)

    response = otp_client(other).get(reverse("download_incident_export", args=[export.file_uuid]))

    assert response.status_code == 404


@pytest.mark.django_db
def test_owner_downloads_the_export_once_done(otp_client, regulator_admin, incident, settings, tmp_path):
    submit_report(incident, REPORT_PRELIMINARY)
    export = run_export(regulator_admin, build_filters(), settings, tmp_path)
    client = otp_client(regulator_admin)

    status = client.get(reverse("incident_export_status", args=[export.file_uuid])).json()
    response = client.get(reverse("download_incident_export", args=[export.file_uuid]))

    assert status["status"] == "DONE"
    assert response.status_code == 200
    assert export.filename in response["Content-Disposition"]


@pytest.mark.django_db
def test_cleanup_removes_the_file_and_the_job(regulator_admin, incident, settings, tmp_path):
    submit_report(incident, REPORT_PRELIMINARY)
    export = run_export(regulator_admin, build_filters(), settings, tmp_path)

    cleanup_incident_export_file(export.id)

    assert not IncidentExport.objects.exists()
    assert not (tmp_path / "incident_exports" / str(export.file_uuid)).exists()
