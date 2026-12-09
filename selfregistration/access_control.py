"""Who may fill, review and read self-registration records: every view and export takes its scope from here."""

from typing import TYPE_CHECKING, TypeGuard

from django.db.models import F
from django.http import Http404, HttpRequest

from governanceplatform.helpers import get_active_company_from_session
from governanceplatform.models import Company, RegulatorUser, User

from .globals import COMPANY_CHOICE_SESSION_KEY
from .models import ProcedureTemplate, ProcedureTemplateAnswer

if TYPE_CHECKING:
    from django.db.models import QuerySet

SUBMISSION_ORDER = (F("submission_date").desc(nulls_last=True), "-creation_date", "-pk")


def is_sr_reviewer(user: object) -> TypeGuard[User]:
    """Regulator administrators review procedures and save them to the register."""
    return isinstance(user, User) and user.in_group("RegulatorAdmin") and "selfregistration" in user.get_module_permissions()


def is_sr_regulator(user: object) -> TypeGuard[User]:
    """Every regulator user with the module reads the register."""
    return isinstance(user, User) and user.is_regulator() and "selfregistration" in user.get_module_permissions()


def regulator_submissions(user: User) -> QuerySet[ProcedureTemplateAnswer]:
    regulators = RegulatorUser.objects.filter(
        user=user, is_regulator_administrator=True, regulator__functionalities__type="selfregistration"
    ).values("regulator_id")
    return ProcedureTemplateAnswer.objects.filter(procedure_template__regulator__in=regulators).exclude(
        status=ProcedureTemplateAnswer.Status.UNSUBMITTED
    )


def register_templates(user: User) -> QuerySet[ProcedureTemplate]:
    """The template editions whose register the user may read: those of their regulators with the module enabled."""
    regulators = RegulatorUser.objects.filter(user=user, regulator__functionalities__type="selfregistration").values("regulator_id")
    return ProcedureTemplate.objects.filter(regulator__in=regulators).exclude(state=ProcedureTemplate.State.DRAFT)


def applicant_user(request: HttpRequest) -> User:
    user = request.user
    if (
        not isinstance(user, User)
        or not (user.is_operator() or user.in_group("IncidentUser"))
        or "selfregistration" not in user.get_module_permissions()
    ):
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
    if is_sr_reviewer(user):
        return regulator_submissions(user)
    return applicant_answers(*applicant(request))


def registrable_version(user: User, answer: ProcedureTemplateAnswer) -> bool:
    """Only the latest version of a procedure, once passed, can be saved to the register."""
    if answer.status != ProcedureTemplateAnswer.Status.PASSED:
        return False
    latest = regulator_submissions(user).filter(reference_group=answer.reference_group).order_by(*SUBMISSION_ORDER).first()
    return latest is not None and latest.pk == answer.pk
