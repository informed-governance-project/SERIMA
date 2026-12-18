from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone
from weasyprint import HTML

from governanceplatform.async_pdf import get_pdf_file_path
from selfregistration.models import (
    Deregistration,
    LogProcedureAnswer,
    ProcedureTemplateAnswer,
    ProcedureTemplatePage,
    ProcedureTemplateQuestion,
    ProcedureTemplateQuestionGroup,
)
from selfregistration.tasks import generate_selfregistration_pdf_task
from selfregistration.tests.test_access_control import world as world


@pytest.fixture
def dossier(world, settings, tmp_path):
    settings.PRIVATE_FILES_ROOT = str(tmp_path)
    first = world["records"]["submitted"]
    first.review_comment = "Please revise"
    first.save()
    template = first.procedure_template
    second, draft = [
        ProcedureTemplateAnswer.objects.create(
            company=first.company,
            company_name=first.company_name,
            procedure_template=template,
            reference_group=first.reference_group,
            created_by=first.created_by,
            status=status,
            submission_date=timezone.now() if status == "PASSED" else None,
        )
        for status in ("PASSED", "UNSUBMITTED")
    ]
    second.deregistrations.create(
        initiated_by=Deregistration.Initiator.OPERATOR,
        reason="Closure",
        justification="Closed permanently",
        effective_date=timezone.localdate(),
    )
    page = template.pages.create(position=1, category=ProcedureTemplatePage.objects.create(owner=template.regulator, title="Activities"))
    question = ProcedureTemplateQuestion.objects.create(owner=template.regulator, label="Service")
    placement = page.placements.create(position=1, question=question)
    for answer, text in ((first, "Old value"), (second, "Current <value>"), (draft, "Draft value")):
        answer.question_responses.create(placement=placement, payload={"value": text})
    return first, second, draft


def queue(client, answer, route="selfregistration_pdf"):
    with patch.object(generate_selfregistration_pdf_task, "delay") as delay:
        delay.return_value.id = str(uuid4())
        response = client.post(reverse(route, args=[answer.public_id]))
    assert response.status_code == 200
    return response.json(), delay.call_args.args


def render_pdf(task, args):
    with (
        patch("governanceplatform.tasks.cleanup_async_pdf_file.apply_async"),
        patch("selfregistration.pdf_generation.HTML", wraps=HTML) as renderer,
    ):
        generate_selfregistration_pdf_task.apply(args=args, task_id=task["task_id"], throw=True)
    return renderer.call_args.kwargs["string"]


@pytest.mark.parametrize("history", [True, False])
def test_pdf_contents_and_one_time_download(dossier, world, otp_client, history):
    first, second, draft = dossier
    client = otp_client(world["users"]["operator"])
    client.post(reverse("selfregistration_confirm_company"), {"company_choice": "current"})
    if history:
        assert reverse("selfregistration_pdf", args=[draft.public_id]).encode() in client.get(reverse("selfregistration")).content
        task, args = queue(client, draft)
    else:
        dialog = client.get(reverse("selfregistration_versions", args=[draft.public_id]), {"dialog": "1"})
        assert reverse("selfregistration_version_pdf", args=[second.public_id]).encode() in dialog.content
        task, args = queue(client, second, "selfregistration_version_pdf")
    html = render_pdf(task, args)
    assert "Current &lt;value&gt;" in html and "Closed permanently" in html
    assert "Draft value" not in html and "Version 2" in html
    if history:
        assert html.index("Current &lt;value&gt;") < html.index("Old value")
        assert "Please revise" in html
    else:
        assert "Old value" not in html and "Please revise" not in html
    response = client.get(task["download_url"])
    assert response["Content-Type"] == "application/pdf"
    assert first.reference in response["Content-Disposition"]
    assert b"".join(response.streaming_content).startswith(b"%PDF")
    assert not Path(get_pdf_file_path(task["task_id"])).exists()
    assert client.get(task["download_url"]).status_code == 404
    log = LogProcedureAnswer.objects.get()
    assert log.reference_group == first.reference_group
    assert log.action == ("DOWNLOAD HISTORY" if history else "DOWNLOAD")
    assert log.version_submitted_at == (None if history else second.submission_date)


def test_regulator_pdf_status_checks_interactive_worker(dossier, world, otp_client):
    first, second, _ = dossier
    client = otp_client(world["users"]["reader"])
    task, args = queue(client, first)
    assert args[0] == [second.pk, first.pk]
    with (
        patch("governanceplatform.views.AsyncResult") as result,
        patch("governanceplatform.views.celery_health_check", return_value=True) as health,
    ):
        result.return_value.successful.return_value = result.return_value.ready.return_value = False
        assert client.get(task["status_url"]).json()["status"] == "PENDING"
        health.assert_called_once_with("interactive")


def test_pdf_rechecks_company_and_discards_file(dossier, world, otp_client):
    first, _, _ = dossier
    client = otp_client(world["users"]["operator"])
    client.post(reverse("selfregistration_confirm_company"), {"company_choice": "current"})
    task, _ = queue(client, first)
    path = Path(get_pdf_file_path(task["task_id"]))
    path.parent.mkdir()
    path.write_bytes(b"private")
    client.post(reverse("selfregistration_confirm_company"), {"company_choice": "other"})
    assert client.get(task["download_url"]).status_code == 404
    assert not path.exists()


def test_pdf_is_bound_to_the_requesting_session(dossier, world, otp_client):
    first, _, _ = dossier
    task, _ = queue(otp_client(world["users"]["reader"]), first)
    client = otp_client(world["users"]["reviewer"])
    assert client.get(task["status_url"]).status_code == 404
    assert client.get(task["download_url"]).status_code == 404


def test_pdf_preserves_nested_group_positions_and_choice_labels(dossier, world, otp_client):
    first, _, _ = dossier
    template = first.procedure_template
    parent = ProcedureTemplateQuestionGroup.objects.create(owner=template.regulator, title="Sites")
    child = ProcedureTemplateQuestionGroup.objects.create(owner=template.regulator, title="Contacts")
    template.pages.get().placements.create(position=2, question_group=parent)
    parent.questions.create(position=1, question_group=child)
    question = ProcedureTemplateQuestion.objects.create(owner=template.regulator, label="Role", question_type="multi_comment")
    choice = question.choices.create(label="Manager", position=1)
    placement = child.questions.create(position=1, question=question)
    first.question_responses.create(
        placement=placement,
        payload={
            "occurrences": [
                {"parent_position": 2, "position": 1, "value": {"choice_references": [str(choice.reference)], "comment": "On call"}}
            ]
        },
    )
    task, args = queue(otp_client(world["users"]["reader"]), first, "selfregistration_version_pdf")
    html = render_pdf(task, args)
    assert "Sites 2 — Contacts 1 — Role" in html
    assert "Manager — On call" in html
    assert "Current &lt;value&gt;" not in html
