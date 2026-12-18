"""Who may fill, review and read self-registration records: every view and export takes its scope from here.

Access to the module itself is checked earlier, by CheckFunctionalityAccessMiddleware, so the checks here only choose the records.
"""

from typing import TYPE_CHECKING

from django.db.models import F, OuterRef, Subquery
from django.db.models.functions import Coalesce
from django.http import Http404, HttpRequest

from governanceplatform.helpers import get_active_company_from_session, is_user_operator, is_user_regulator, user_in_group
from governanceplatform.models import Company, RegulatorUser, User

from .globals import COMPANY_CHOICE_SESSION_KEY
from .models import LogProcedureAnswer, ProcedureTemplate, ProcedureTemplateAnswer

if TYPE_CHECKING:
    from django.db.models import QuerySet

SUBMISSION_ORDER = (F("submission_date").desc(nulls_last=True), "-creation_date", "-pk")
# An applicant's latest version includes their unsubmitted draft, which has no submission date yet.
APPLICANT_ORDER = (Coalesce("submission_date", "creation_date").desc(), "-creation_date", "-pk")


def regulator_submissions(user: User) -> QuerySet[ProcedureTemplateAnswer]:
    regulators = RegulatorUser.objects.filter(user=user, regulator__functionalities__type="selfregistration").values("regulator_id")
    return ProcedureTemplateAnswer.objects.filter(procedure_template__regulator__in=regulators).exclude(
        status=ProcedureTemplateAnswer.Status.UNSUBMITTED
    )


def register_templates(user: User) -> QuerySet[ProcedureTemplate]:
    """The template editions whose register the user may read: those of their regulators with the module enabled."""
    regulators = RegulatorUser.objects.filter(user=user, regulator__functionalities__type="selfregistration").values("regulator_id")
    return ProcedureTemplate.objects.filter(regulator__in=regulators).exclude(state=ProcedureTemplate.State.DRAFT)


def applicant_user(request: HttpRequest) -> User:
    user = request.user
    if not (is_user_operator(user) or user_in_group(user, "IncidentUser")):
        raise Http404
    return user


def chosen_company(request: HttpRequest, user: User) -> tuple[bool, Company | None]:
    """Return whether the applicant has confirmed who they act for, and the company if it is a linked one."""
    if not user.is_operator():
        return True, None
    if COMPANY_CHOICE_SESSION_KEY not in request.session:
        return False, None
    chosen = request.session[COMPANY_CHOICE_SESSION_KEY]
    if chosen is None:
        return True, None
    company = get_active_company_from_session(request)
    # Switching the active company invalidates the earlier confirmation.
    return company is not None and company.pk == chosen, company


def applicant(request: HttpRequest) -> tuple[User, Company | None]:
    user = applicant_user(request)
    confirmed, company = chosen_company(request, user)
    if not confirmed:
        raise Http404
    return user, company


def applicant_answers(user: User, company: Company | None) -> QuerySet[ProcedureTemplateAnswer]:
    if company is not None:
        return ProcedureTemplateAnswer.objects.filter(company=company)
    return ProcedureTemplateAnswer.objects.filter(company__isnull=True, created_by=user)


def visible_procedure_versions(request: HttpRequest) -> QuerySet[ProcedureTemplateAnswer]:
    user = request.user
    if is_user_regulator(user):
        return regulator_submissions(user)
    return applicant_answers(*applicant(request))


def registrable_version(user: User, answer: ProcedureTemplateAnswer) -> bool:
    """Only the latest version of a procedure, once passed, can be saved to the register."""
    if answer.status != ProcedureTemplateAnswer.Status.PASSED:
        return False
    latest = regulator_submissions(user).filter(reference_group=answer.reference_group).order_by(*SUBMISSION_ORDER).first()
    return latest is not None and latest.pk == answer.pk


def registrable_versions(user: User, answer_ids: list[int]) -> set[int]:
    """The answers among these that registrable_version accepts, found in one query for a page of the register."""
    submissions = regulator_submissions(user)
    latest = submissions.filter(reference_group=OuterRef("reference_group")).order_by(*SUBMISSION_ORDER).values("pk")[:1]
    return set(
        submissions.filter(pk__in=answer_ids, status=ProcedureTemplateAnswer.Status.PASSED)
        .filter(pk=Subquery(latest))
        .values_list("pk", flat=True)
    )


def deregistrable_version(scope: QuerySet[ProcedureTemplateAnswer], answer: ProcedureTemplateAnswer) -> bool:
    """Only the latest version of a procedure, once passed, can be withdrawn from the register."""
    if answer.status != ProcedureTemplateAnswer.Status.PASSED:
        return False
    latest = scope.filter(reference_group=answer.reference_group).order_by(*APPLICANT_ORDER).first()
    return latest is not None and latest.pk == answer.pk


def visible_procedure_logs(user: User, answer: ProcedureTemplateAnswer) -> QuerySet[LogProcedureAnswer]:
    """Restrict an already authorised procedure to the actor's side at the time of each event."""
    logs = LogProcedureAnswer.objects.filter(reference_group=answer.reference_group)
    if is_user_regulator(user):
        return logs.filter(regulator_id=answer.procedure_template.regulator_id)
    logs = logs.filter(regulator__isnull=True, role__in=["OperatorAdmin", "OperatorUser", "IncidentUser"])
    if answer.company_id is None:
        return logs.filter(company__isnull=True, user=user)
    return logs.filter(company_id=answer.company_id)
