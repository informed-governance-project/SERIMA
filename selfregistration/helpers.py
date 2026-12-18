"""Plain functions behind the self-registration views: the homepage dialog, procedure creation and drafts, and file exports."""

import io
from typing import TYPE_CHECKING, TypedDict

from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.utils.text import slugify

from governanceplatform.helpers import get_active_company_from_session, is_user_operator, write_export_csv, write_tables_xlsx

from .access_control import SUBMISSION_ORDER
from .forms import ConfirmCompanyForm, ProcedurePageForm
from .globals import CONFIRM_COMPANY_PARAMETER
from .models import (
    LogProcedureAnswer,
    ProcedureQuestionResponse,
    ProcedureTemplate,
    ProcedureTemplateAnswer,
    ProcedureTemplateQuestionPlacement,
)

if TYPE_CHECKING:
    from governanceplatform.models import Company, User

    from .models import PageInTemplate


XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ProcedureDraft(TypedDict):
    step: int
    furthest_step: int
    answers: dict[str, dict[str, list[str]]]
    counts: dict[str, dict[str, int]]
    occurrences: dict[str, dict[str, list[str]]]


def company_confirmation(request: HttpRequest) -> dict[str, object]:
    """Context for the homepage dialog in which an operator confirms the company before entering the module."""
    user = request.user
    # The homepage is outside the module's URLs, so the module check is not done for us here.
    if not is_user_operator(user) or "selfregistration" not in user.get_module_permissions():
        return {}
    company = get_active_company_from_session(request)
    if company is None:
        return {}
    return {
        "sr_confirm_form": ConfirmCompanyForm(),
        "sr_active_company": company,
        "sr_confirm_open": CONFIRM_COMPANY_PARAMETER in request.GET,
    }


def procedure_regulations(company: Company | None) -> list[tuple[str, list[ProcedureTemplate]]]:
    templates = ProcedureTemplate.objects.filter(active=True, state=ProcedureTemplate.State.PUBLISHED)
    # A template with no sector restriction is available to every operator. Without a linked company the
    # sectors are unknown, so every procedure is offered.
    if company is not None:
        templates = templates.filter(Q(sectors__isnull=True) | Q(sectors__in=company.sectors.all()))
    templates = (
        templates.select_related("regulation", "regulator")
        .prefetch_related("translations", "regulation__translations", "regulator__translations")
        .distinct()
    )
    grouped: dict[int, tuple[str, list[ProcedureTemplate]]] = {}
    for candidate in templates:
        if candidate.regulation_id not in grouped:
            grouped[candidate.regulation_id] = (str(candidate.regulation), [])
        grouped[candidate.regulation_id][1].append(candidate)
    return sorted(grouped.values(), key=lambda entry: entry[0].casefold())


def creation_salt(request: HttpRequest, company: Company | None) -> str:
    return f"selfregistration.create.{company.pk if company else 'none'}.{request.session.session_key}"


def page_responses(answer: ProcedureTemplateAnswer, page_id: int) -> list[ProcedureQuestionResponse]:
    return list(
        answer.question_responses.filter(placement__in=ProcedureTemplateQuestionPlacement.on_pages("id", page_id))
        .select_related("placement__parent_group__placement__parent_group__placement")
        .order_by("placement__position", "pk")
    )


def initial_procedure_draft(answer: ProcedureTemplateAnswer, pages: list[PageInTemplate]) -> ProcedureDraft:
    draft: ProcedureDraft = {"step": 0, "furthest_step": 0, "answers": {}, "counts": {}, "occurrences": {}}
    if answer.public_id == answer.reference_group:
        return draft
    previous = (
        ProcedureTemplateAnswer.objects.filter(company_id=answer.company_id, reference_group=answer.reference_group)
        .exclude(status=ProcedureTemplateAnswer.Status.UNSUBMITTED)
        .order_by(*SUBMISSION_ORDER)
        .first()
    )
    if previous is not None:
        for index, page in enumerate(pages, start=1):
            page_form = ProcedurePageForm(page, responses=page_responses(previous, page.pk))
            key = str(index)
            draft["answers"][key] = page_form.draft_answers()
            draft["counts"][key] = page_form.counts
            draft["occurrences"][key] = page_form.occurrence_ids
    return draft


def export_response(prefix: str, title: str, table: list[list[str]], file_format: str) -> HttpResponse:
    """The table as a downloaded CSV file, or Excel workbook whose sheet is named after `title`."""
    filename = f"{prefix}_{slugify(title)}_{timezone.localtime().strftime('%Y%m%d-%H%M')}.{file_format}"
    if file_format == "csv":
        response = HttpResponse(write_export_csv(table), content_type="text/csv; charset=utf-8")
    else:
        workbook = io.BytesIO()
        write_tables_xlsx(workbook, [(title, table)])
        response = HttpResponse(workbook.getvalue(), content_type=XLSX_CONTENT_TYPE)
    response["Content-Disposition"] = content_disposition_header(as_attachment=True, filename=filename)
    return response


def create_entry_log(user: User, answer: ProcedureTemplateAnswer, action: str) -> None:
    regulator = answer.procedure_template.regulator if user.is_regulator() else None
    company = None if regulator else answer.company
    roles = ("RegulatorAdmin", "RegulatorUser") if regulator else ("OperatorAdmin", "OperatorUser", "IncidentUser")
    role = next(name for name in roles if user.in_group(name))
    history = action == "DOWNLOAD HISTORY"
    LogProcedureAnswer.objects.create(
        user=user,
        user_full_name=(user.get_full_name() or user.email)[:250],
        role=role,
        entity_name=str(regulator or company or ""),
        company=company,
        regulator=regulator,
        procedure_answer=None if history else answer,
        reference_group=answer.reference_group,
        version_submitted_at=None if history else answer.submission_date,
        action=action,
    )
