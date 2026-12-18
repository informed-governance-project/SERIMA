import pytest
from django.urls import reverse

from selfregistration.models import LogProcedureAnswer, ProcedureTemplateAnswer
from selfregistration.tests.test_access_control import world as world


@pytest.mark.parametrize(
    ("actor", "record"),
    [
        ("other_operator", "submitted"),
        ("other_independent", "independent"),
        ("other_reviewer", "submitted"),
        ("reviewer", "draft"),
        ("operator", "submitted"),
    ],
)
def test_log_rejects_foreign_or_unconfirmed_access(world, otp_client, actor, record):
    client = otp_client(world["users"][actor])
    if actor == "other_operator":
        client.post(reverse("selfregistration_confirm_company"), {"company_choice": "current"})
    url = reverse("selfregistration_access_log", args=[world["records"][record].public_id])
    assert client.get(url).status_code == 404


def test_log_separates_applicant_and_regulator_even_after_reviewer_deletion(world, otp_client):
    answer = world["records"]["submitted"]
    log_url = reverse("selfregistration_access_log", args=[answer.public_id])
    snapshot = reverse("selfregistration_snapshot", args=[answer.public_id])
    applicant = otp_client(world["users"]["operator"])
    applicant.post(reverse("selfregistration_confirm_company"), {"company_choice": "current"})
    assert log_url.encode() in applicant.get(reverse("selfregistration")).content
    assert b"No entries" in applicant.get(log_url).content
    assert applicant.get(snapshot).status_code == 200
    assert applicant.get(snapshot, {"step": "confirmation"}).status_code == 200
    assert answer.logs.count() == 1

    reviewer = world["users"]["reviewer"]
    client = otp_client(reviewer)
    url = reverse("selfregistration_procedure", args=[answer.public_id])
    assert client.post(url, {"review_status": "REVISION_REQUIRED"}).status_code == 400
    assert client.post(url, {"review_status": "PASSED", "review_comment": "Private text"}).status_code == 302
    reviewer.delete()
    response = otp_client(world["users"]["reader"]).get(log_url)
    assert [row.action for row in response.context["log"]] == ["COMMENT", "REVIEW STATUS: PASSED"]
    assert b"reviewer@example.test" in response.content
    assert b"Private text" not in response.content
    assert b"operator@example.test" not in response.content

    applicant = otp_client(world["users"]["operator"])
    applicant.post(reverse("selfregistration_confirm_company"), {"company_choice": "current"})
    response = applicant.get(log_url)
    assert b"Version submitted at" in response.content
    assert b"reviewer@example.test" not in response.content
    assert [(row.action, row.version_submitted_at) for row in response.context["log"]] == [("READ", answer.submission_date)]
    assert answer.logs.count() == 3


def test_log_groups_versions_and_keeps_deleted_draft_events(world, otp_client):
    answer = world["records"]["independent"]
    client = otp_client(world["users"]["independent"])
    assert client.get(reverse("selfregistration_snapshot", args=[answer.public_id])).status_code == 200
    new = reverse("selfregistration_new_version", args=[answer.public_id])
    client.post(new)
    client.post(new)
    draft = ProcedureTemplateAnswer.objects.get(reference_group=answer.reference_group, status="UNSUBMITTED")
    assert client.post(reverse("selfregistration_delete_procedure", args=[draft.public_id])).status_code == 302
    response = client.get(reverse("selfregistration_access_log", args=[answer.public_id]))
    assert [(row.action, row.version_submitted_at) for row in response.context["log"]] == [
        ("DELETE", None),
        ("CREATE", None),
        ("READ", answer.submission_date),
    ]
    assert LogProcedureAnswer.objects.filter(procedure_answer=None).count() == 2
