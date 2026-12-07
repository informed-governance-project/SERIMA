from collections import Counter
from typing import TYPE_CHECKING, TypedDict
from uuid import UUID, uuid4

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.db import transaction
from django.db.models import Count, Exists, F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseBadRequest, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from governanceplatform.decorators import check_user_is_correct
from governanceplatform.helpers import get_active_company_from_session
from governanceplatform.models import Company, RegulatorUser, Sector, User

from .dashboard import STATUS_APPEARANCES, STATUS_LEGEND
from .forms import ConfirmCompanyForm, ProcedurePageForm, ProcedureReviewForm
from .models import ProcedureQuestionResponse, ProcedureTemplate, ProcedureTemplateAnswer

if TYPE_CHECKING:
    from django.db.models import QuerySet

    from .models import PageInTemplate


SUBMISSION_ORDER = (F("submission_date").desc(nulls_last=True), "-creation_date", "-pk")
# Operators confirm from the homepage whether they act for their active company (its id) or for one not linked to them (None).
COMPANY_CHOICE_SESSION_KEY = "selfregistration_company"
# Opens the homepage dialog, for an operator who reached the module without confirming the company.
CONFIRM_COMPANY_PARAMETER = "confirm-selfregistration"


class ProcedureDraft(TypedDict):
    step: int
    furthest_step: int
    answers: dict[str, dict[str, list[str]]]
    counts: dict[str, dict[str, int]]
    occurrences: dict[str, dict[str, list[str]]]


def regulator_submissions(user: User) -> QuerySet[ProcedureTemplateAnswer]:
    regulators = RegulatorUser.objects.filter(
        user=user, is_regulator_administrator=True, regulator__functionalities__type="selfregistration"
    ).values("regulator_id")
    return ProcedureTemplateAnswer.objects.filter(procedure_template__regulator__in=regulators).exclude(
        status=ProcedureTemplateAnswer.Status.UNSUBMITTED
    )


@login_required
@check_user_is_correct
@require_safe
@never_cache
def index(request: HttpRequest) -> HttpResponse:
    user = request.user
    if isinstance(user, User) and user.in_group("RegulatorAdmin") and "selfregistration" in user.get_module_permissions():
        return redirect("selfregistration_regulator_dashboard")
    user = applicant_user(request)
    confirmed, company = chosen_company(request, user)
    if not confirmed:
        return redirect(f"{reverse('index')}?{CONFIRM_COMPANY_PARAMETER}")
    return render_dashboard(
        request, applicant_answers(user, company), "selfregistration/operator_dashboard.html", applicant=True, company=company
    )


@login_required
@check_user_is_correct
@require_POST
def confirm_company(request: HttpRequest) -> HttpResponse:
    user = applicant_user(request)
    active_company = get_active_company_from_session(request)
    if not user.is_operator() or active_company is None:
        raise Http404
    form = ConfirmCompanyForm(request.POST)
    # One option is always preselected, so an invalid choice only comes from a forged request.
    if not form.is_valid():
        return HttpResponseBadRequest()
    request.session[COMPANY_CHOICE_SESSION_KEY] = active_company.pk if form.cleaned_data["company_choice"] == form.CURRENT else None
    return redirect("selfregistration")


def company_confirmation(request: HttpRequest) -> dict[str, object]:
    """Context for the homepage dialog in which an operator confirms the company before entering the module."""
    user = request.user
    if not isinstance(user, User) or not user.is_operator() or "selfregistration" not in user.get_module_permissions():
        return {}
    company = get_active_company_from_session(request)
    if company is None:
        return {}
    return {
        "sr_confirm_form": ConfirmCompanyForm(),
        "sr_active_company": company,
        "sr_confirm_open": CONFIRM_COMPANY_PARAMETER in request.GET,
    }


@login_required
@check_user_is_correct
@require_safe
def regulator_dashboard(request: HttpRequest) -> HttpResponse:
    user = request.user
    if not isinstance(user, User) or not user.in_group("RegulatorAdmin") or "selfregistration" not in user.get_module_permissions():
        raise Http404
    # Pick the latest version visible to the regulator, even if an operator is working on a newer draft.
    return render_dashboard(request, regulator_submissions(user), "selfregistration/regulator_dashboard.html")


@login_required
@check_user_is_correct
@require_safe
def register_data(request: HttpRequest) -> HttpResponse:
    user = request.user
    if not isinstance(user, User) or not user.in_group("RegulatorAdmin") or "selfregistration" not in user.get_module_permissions():
        raise Http404
    return render(request, "selfregistration/register_data.html")


def render_dashboard(
    request: HttpRequest,
    scoped_answers: QuerySet[ProcedureTemplateAnswer],
    template_name: str,
    *,
    applicant: bool = False,
    company: Company | None = None,
) -> HttpResponse:
    search = request.GET.get("search", "").strip()
    selected_statuses = [
        status for status in dict.fromkeys(request.GET.getlist("status")) if status in ProcedureTemplateAnswer.Status.values
    ]

    # Pick the latest version before applying filters so an older match cannot replace it.
    order = (Coalesce("submission_date", "creation_date").desc(), "-creation_date", "-pk") if applicant else SUBMISSION_ORDER
    latest_version = scoped_answers.filter(reference_group=OuterRef("reference_group")).order_by(*order).values("pk")[:1]
    answers = scoped_answers.filter(pk=Subquery(latest_version))
    filter_templates = (
        ProcedureTemplate.objects.filter(procedure_answers__in=answers)
        .select_related("regulation", "regulator")
        .prefetch_related("regulation__translations", "regulator__translations")
        .order_by("reference")
        .distinct()
    )
    regulation_options: dict[int, tuple[str, str]] = {}
    regulator_options: dict[int, tuple[str, str]] = {}
    # Use a template UUID for each option so filter links don't expose regulator or regulation database IDs.
    for template in filter_templates:
        regulation_options.setdefault(template.regulation_id, (str(template.reference), str(template.regulation)))
        regulator_options.setdefault(template.regulator_id, (str(template.reference), str(template.regulator)))

    filter_params = QueryDict(mutable=True)
    if selected_statuses:
        filter_params.setlist("status", selected_statuses)
        answers = answers.filter(status__in=selected_statuses)
    filter_choices = {}
    for field, lookup, options in (
        ("regulation", "procedure_template__regulation_id", regulation_options),
        ("regulator", "procedure_template__regulator_id", regulator_options),
    ):
        filter_choices[field] = sorted(options.values(), key=lambda option: option[1].casefold())
        selected = request.GET.get(field, "")
        relation_id = next((pk for pk, (value, _) in options.items() if value == selected), None)
        if relation_id is not None:
            filter_params[field] = selected
            answers = answers.filter(**{lookup: relation_id})

    available_sectors = company.sectors.all() if company else Sector.objects.filter(proceduretemplate__in=filter_templates).distinct()
    sectors = list(available_sectors.prefetch_related("translations"))
    filter_choices["sector"] = sorted(((sector.acronym, str(sector)) for sector in sectors), key=lambda option: option[1].casefold())
    sector_acronym = request.GET.get("sector", "")
    if any(sector.acronym == sector_acronym for sector in sectors):
        filter_params["sector"] = sector_acronym
        answers = answers.filter(procedure_template__sectors__acronym=sector_acronym)

    try:
        submission_date = parse_date(request.GET.get("submission_date", ""))
    except ValueError:
        submission_date = None
    comparison = request.GET.get("submission_comparison", "before")
    if submission_date is not None and comparison in ("before", "after"):
        filter_params["submission_date"] = submission_date.isoformat()
        filter_params["submission_comparison"] = comparison
        # The current version can be a draft even when an earlier version was submitted for this regulation.
        latest_submission = (
            scoped_answers.filter(
                reference_group=OuterRef("reference_group"),
                procedure_template__regulation_id=OuterRef("procedure_template__regulation_id"),
                submission_date__isnull=False,
            )
            .order_by("-submission_date")
            .values("submission_date")[:1]
        )
        date_lookup = "last_submission__date__lt" if comparison == "before" else "last_submission__date__gt"
        answers = answers.alias(last_submission=Subquery(latest_submission)).filter(**{date_lookup: submission_date})

    answers = answers.select_related("procedure_template__regulation", "procedure_template__regulator").prefetch_related(
        "procedure_template__translations",
        "procedure_template__regulation__translations",
        "procedure_template__regulator__translations",
    )
    if search:
        search_match = (
            Q(procedure_template__translations__name__icontains=search)
            | Q(procedure_template__regulation__translations__label__icontains=search)
            | Q(procedure_template__regulator__translations__name__icontains=search)
            | Q(reference__icontains=search)
        )
        if not applicant:
            search_match |= Q(company__name__icontains=search) | Q(company_name__icontains=search)
        answers = answers.filter(search_match).distinct()

    if applicant:
        answers = answers.annotate(
            has_responses=Exists(ProcedureQuestionResponse.objects.filter(procedure_answer_id=OuterRef("public_id"))),
            has_other_versions=Exists(
                ProcedureTemplateAnswer.objects.filter(reference_group=OuterRef("reference_group")).exclude(pk=OuterRef("pk"))
            ),
        )

    dashboard_options: dict[str, object]
    if applicant:
        dashboard_options = {
            "dashboard_url_name": "selfregistration",
            "regulations": procedure_regulations(company),
            "creation_token": signing.dumps(str(uuid4()), salt=creation_salt(request, company)),
        }
    else:
        answers = answers.select_related("company")
        group_counts: Counter[str] = Counter()
        status_counts = answers.order_by().values("status").annotate(total=Count("pk", distinct=True))
        for row in status_counts:
            tone, _icon = STATUS_APPEARANCES.get(row["status"], ("", ""))
            group_counts[tone] += row["total"]
        groups = [
            ("", _("All")),
            ("review", _("To review")),
            ("action", _("Operator side")),
            ("update", _("Update")),
            ("passed", _("Up to date")),
        ]
        selected_group = request.GET.get("group", "")
        status_groups = []
        for key, label in groups:
            params = filter_params.copy()
            if search:
                params["search"] = search
            if key:
                params["group"] = key
            status_groups.append((key, label, group_counts[key], params.urlencode()))
        if selected_group and any(key == selected_group for key, _label in groups):
            filter_params["group"] = selected_group
            answers = answers.filter(
                status__in=[status for status, appearance in STATUS_APPEARANCES.items() if appearance[0] == selected_group]
            )
        dashboard_options = {
            "dashboard_url_name": "selfregistration_regulator_dashboard",
            "status_groups": status_groups,
            "selected_group": filter_params.get("group", ""),
        }
    return render(
        request,
        template_name,
        {
            "answers": answers,
            "answer_rows": [(answer, *STATUS_APPEARANCES.get(answer.status, ("", ""))) for answer in answers],
            "search": search,
            "selected_statuses": selected_statuses,
            "filter_params": filter_params,
            "filter_choices": filter_choices,
            "status_choices": ProcedureTemplateAnswer.Status.choices,
            "legend_columns": (STATUS_LEGEND[:3], STATUS_LEGEND[3:]),
            **dashboard_options,
        },
    )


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


def creation_salt(request: HttpRequest, company: Company | None) -> str:
    return f"selfregistration.create.{company.pk if company else 'none'}.{request.session.session_key}"


@login_required
@check_user_is_correct
@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def new_procedure(request: HttpRequest) -> HttpResponse:
    user, company = applicant(request)
    regulations = procedure_regulations(company)
    salt = creation_salt(request, company)
    selected_regulation = request.POST.get("regulation", "")
    selected_procedure = request.POST.get("procedure", "")
    error = ""
    if request.method == "POST":
        try:
            public_id = signing.loads(request.POST.get("creation_token", ""), salt=salt, max_age=settings.SESSION_COOKIE_AGE)
        except signing.BadSignature:
            error = _("This form has expired. Select a regulation and procedure again.")
        else:
            selected = next(
                (
                    candidate
                    for _, procedures in regulations
                    if str(procedures[0].reference) == selected_regulation
                    for candidate in procedures
                    if str(candidate.reference) == selected_procedure
                ),
                None,
            )
            if selected is None:
                error = _("Select a regulation and one of its procedures.")
            else:
                # The form token supplies the record ID so retrying the same POST doesn't create another draft.
                answer, _created = ProcedureTemplateAnswer.objects.get_or_create(
                    public_id=public_id,
                    company=company,
                    defaults={
                        "procedure_template": selected,
                        "created_by": user,
                        "creator_name": (user.get_full_name() or user.email)[:255],
                        "company_name": company.name if company else "",
                    },
                )
                return redirect("selfregistration_procedure", public_id=answer.public_id)
    return render(
        request,
        "selfregistration/start_procedure.html",
        {
            "regulations": regulations,
            "selected_regulation": selected_regulation,
            "selected_procedure": selected_procedure,
            "creation_token": signing.dumps(str(uuid4()), salt=salt),
            "error": error,
        },
        status=400 if error else 200,
    )


@login_required
@check_user_is_correct
@require_POST
@never_cache
def new_version(request: HttpRequest, public_id: UUID) -> HttpResponse:
    user, company = applicant(request)
    scope = applicant_answers(user, company)
    source = get_object_or_404(scope, public_id=public_id)
    with transaction.atomic():
        source.lock_group()
        group = scope.filter(reference_group=source.reference_group)
        draft = group.filter(status=ProcedureTemplateAnswer.Status.UNSUBMITTED).first()
        if draft is None:
            latest = group.order_by(*SUBMISSION_ORDER).first()
            if latest is None or latest.pk != source.pk:
                return redirect("selfregistration")
            draft = ProcedureTemplateAnswer.objects.create(
                reference_group=latest.reference_group,
                procedure_template_id=latest.procedure_template_id,
                company=company,
                created_by=user,
                creator_name=(user.get_full_name() or user.email)[:255],
                company_name=company.name if company else "",
            )
    return redirect("selfregistration_procedure", public_id=draft.public_id)


@login_required
@check_user_is_correct
@require_POST
@never_cache
def delete_procedure(request: HttpRequest, public_id: UUID) -> HttpResponse:
    answer = get_object_or_404(applicant_answers(*applicant(request)), public_id=public_id)
    with transaction.atomic():
        try:
            answer.lock_group()
            answer.refresh_from_db(fields=["status"])
        except ProcedureTemplateAnswer.DoesNotExist:
            return redirect("selfregistration")
        has_other_versions = ProcedureTemplateAnswer.objects.filter(reference_group=answer.reference_group).exclude(pk=answer.pk).exists()
        if (
            answer.status == ProcedureTemplateAnswer.Status.UNSUBMITTED
            and not answer.question_responses.exists()
            and not has_other_versions
        ):
            answer.delete()
    return redirect("selfregistration")


def visible_procedure_versions(request: HttpRequest) -> tuple[QuerySet[ProcedureTemplateAnswer], str]:
    user = request.user
    if isinstance(user, User) and user.in_group("RegulatorAdmin") and "selfregistration" in user.get_module_permissions():
        return regulator_submissions(user), "selfregistration_regulator_dashboard"
    return applicant_answers(*applicant(request)), "selfregistration"


@login_required
@check_user_is_correct
@require_safe
@never_cache
def procedure_versions(request: HttpRequest, public_id: UUID) -> HttpResponse:
    scope, dashboard = visible_procedure_versions(request)
    answer = get_object_or_404(scope, public_id=public_id)
    if request.GET.get("dialog") != "1":
        return redirect(dashboard)
    versions = (
        scope.filter(reference_group=answer.reference_group)
        .exclude(status=ProcedureTemplateAnswer.Status.UNSUBMITTED)
        .order_by(*SUBMISSION_ORDER)
    )
    version_rows = [(version, *STATUS_APPEARANCES.get(version.status, ("", ""))) for version in versions]
    return render(
        request,
        "modals/sr_version_rows.html",
        {"answer": answer, "versions": versions, "version_rows": version_rows},
    )


@login_required
@check_user_is_correct
@require_safe
@never_cache
def procedure_snapshot(request: HttpRequest, public_id: UUID) -> HttpResponse:
    scope, dashboard = visible_procedure_versions(request)
    answer = get_object_or_404(scope.exclude(status=ProcedureTemplateAnswer.Status.UNSUBMITTED), public_id=public_id)
    return render_procedure_review(request, answer, dashboard)


def render_procedure_review(
    request: HttpRequest, answer: ProcedureTemplateAnswer, dashboard: str, decision: ProcedureReviewForm | None = None
) -> HttpResponse:
    template = answer.procedure_template
    pages = list(template.pages.select_related("category").prefetch_related("category__translations"))
    review_steps = [
        ("information", _("Procedure information")),
        *((str(index), str(page.category)) for index, page in enumerate(pages, start=1)),
        ("confirmation", _("Confirmation") if decision is not None else _("Regulator decision & feedback")),
    ]
    step_indexes = {key: index for index, (key, _) in enumerate(review_steps)}
    bound_decision = decision is not None and decision.is_bound
    step_index = step_indexes.get("confirmation" if bound_decision else request.GET.get("step", ""), 0)
    review_page = pages[step_index - 1] if 1 <= step_index <= len(pages) else None
    tone, icon = STATUS_APPEARANCES[answer.status]
    return render(
        request,
        "selfregistration/regulator_procedure.html",
        {
            "answer": answer,
            "operator_name": answer.company_name or (answer.company.name if answer.company else "—"),
            "procedure": template,
            "review_step": review_steps[step_index][0],
            "review_steps": review_steps,
            "previous_step": review_steps[step_index - 1][0] if step_index else None,
            "next_step": review_steps[step_index + 1][0] if step_index < len(review_steps) - 1 else None,
            "page": review_page,
            "form": ProcedurePageForm(review_page, responses=page_responses(answer, review_page.pk)) if review_page else None,
            "decision": decision,
            "status_tone": tone,
            "status_icon": icon,
            "dashboard_url_name": dashboard,
        },
        status=400 if bound_decision else 200,
    )


def page_responses(answer: ProcedureTemplateAnswer, page_id: int) -> list[ProcedureQuestionResponse]:
    return list(
        answer.question_responses.filter(Q(placement__page_id=page_id) | Q(placement__parent_group__placement__page_id=page_id))
        .select_related("placement__parent_group__placement")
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


def review_procedure(request: HttpRequest, user: User, public_id: UUID) -> HttpResponse:
    submissions = regulator_submissions(user)
    latest = submissions.filter(reference_group=OuterRef("reference_group")).order_by(*SUBMISSION_ORDER).values("pk")[:1]
    pending = submissions.filter(
        pk=Subquery(latest),
        public_id=public_id,
        status=ProcedureTemplateAnswer.Status.UNDER_REVIEW,
    )
    answer = get_object_or_404(
        pending.select_related("company", "procedure_template__regulation", "procedure_template__regulator").prefetch_related(
            "procedure_template__translations",
            "procedure_template__regulation__translations",
            "procedure_template__regulator__translations",
        )
    )
    decision = ProcedureReviewForm(request.POST if request.method == "POST" else None)
    if decision.is_valid():
        with transaction.atomic():
            answer.lock_group()
            if not pending.update(
                status=decision.cleaned_data["review_status"],
                revision_deadline=decision.cleaned_data["revision_deadline"],
                review_comment=decision.cleaned_data["review_comment"],
                last_update=timezone.now(),
            ):
                raise Http404
        return redirect("selfregistration_regulator_dashboard")

    return render_procedure_review(request, answer, "selfregistration_regulator_dashboard", decision)


@login_required
@check_user_is_correct
@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def procedure(request: HttpRequest, public_id: UUID) -> HttpResponse:
    user = request.user
    if isinstance(user, User) and user.in_group("RegulatorAdmin") and "selfregistration" in user.get_module_permissions():
        return review_procedure(request, user, public_id)
    user, company = applicant(request)
    scope = applicant_answers(user, company)
    answer = get_object_or_404(
        scope.select_related("procedure_template__regulation", "procedure_template__regulator"),
        public_id=public_id,
    )
    if answer.status != ProcedureTemplateAnswer.Status.UNSUBMITTED:
        return redirect("selfregistration")

    template = answer.procedure_template
    # Bind draft answers to this procedure and session until submission.
    salt = f"selfregistration.procedure.{answer.public_id}.{user.pk}.{request.session.session_key}"
    pages = list(template.pages.select_related("category").prefetch_related("category__translations"))
    action = ""
    if request.method == "POST":
        try:
            draft = signing.loads(request.POST.get("draft", ""), salt=salt, max_age=settings.SESSION_COOKIE_AGE)
        except signing.BadSignature:
            return HttpResponseBadRequest(_("This draft has expired or is invalid. Open New procedure to start again."))
        draft.setdefault("occurrences", {})
        action = request.POST.get("action", "")
    else:
        draft = initial_procedure_draft(answer, pages)

    step = draft["step"]
    furthest_step = draft.get("furthest_step", step)
    form = None
    if step == 0 and action == "next":
        step = 1
    elif 1 <= step <= len(pages) and request.method == "POST":
        key = str(step)
        counts = draft["counts"].get(key, {})
        form = ProcedurePageForm(pages[step - 1], request.POST, counts)
        if action.startswith(("add:", "remove:")):
            operation, group_key = action.split(":", 1)
            for section in form.sections:
                if section.key == group_key and section.key and section.visible:
                    count = form.counts[group_key]
                    counts = form.counts | {group_key: count + (1 if operation == "add" else -1)}
                    form = ProcedurePageForm(pages[step - 1], form.answers, counts)
                    if operation == "remove" and group_key in draft["occurrences"].get(key, {}):
                        del draft["occurrences"][key][group_key][form.counts[group_key] :]
                    break
        draft["answers"][key] = form.draft_answers()
        draft["counts"][key] = form.counts
        if action == "next" and form.is_valid():
            step += 1
            form = None

    confirmation_step = len(pages) + 1
    confirmed = draft["step"] == confirmation_step and request.POST.get("confirm_information") == "1"
    confirmation_error = ""

    def saved_form(page_index: int) -> ProcedurePageForm:
        key = str(page_index)
        saved = draft["answers"].get(key)
        data = None
        if saved is not None:
            # Rebuild the POST shape so fields with multiple selections keep every value.
            data = QueryDict(mutable=True)
            for name, values in saved.items():
                data.setlist(name, values)
        return ProcedurePageForm(pages[page_index - 1], data, draft["counts"].get(key), occurrence_ids=draft["occurrences"].get(key))

    if action.startswith("go:"):
        target = action[3:]
        if target.isascii() and target.isdigit() and len(target) <= len(str(furthest_step)):
            destination = int(target)
            if destination <= furthest_step and destination != step:
                # Revisiting the signature step must go through confirmation again.
                if destination > confirmation_step:
                    destination = confirmation_step
                    if step == confirmation_step:
                        action = "signature"
                # Returning is always allowed. A forward jump must check any pages the user edited on the way back.
                for page_index in range(max(step, 1), min(destination, confirmation_step)):
                    page_form = saved_form(page_index)
                    if not page_form.is_bound or not page_form.is_valid():
                        step, form = page_index, page_form
                        break
                else:
                    step, form = destination, None

    summary = []
    validated_forms = []
    if step >= confirmation_step:
        # Confirmation must reflect validated answers from every page, including any page edited after going back.
        for page_index, page in enumerate(pages, start=1):
            page_form = saved_form(page_index)
            if not page_form.is_bound or not page_form.is_valid():
                step, form = page_index, page_form
                break
            validated_forms.append(page_form)
            summary.append((page.category, page_form.summary()))
        else:
            if step == confirmation_step:
                expected_action = "signature" if template.signature_required else "submit"
                if action == expected_action:
                    if not confirmed:
                        confirmation_error = _("Confirm that the information is accurate and complete before continuing.")
                    elif template.signature_required:
                        step += 1
                    else:
                        submitted_at = timezone.now()
                        with transaction.atomic():
                            # Serialize review, submission and version creation for the same procedure.
                            answer.lock_group()
                            submitted = scope.filter(pk=answer.pk, status=ProcedureTemplateAnswer.Status.UNSUBMITTED).update(
                                status=ProcedureTemplateAnswer.Status.UNDER_REVIEW,
                                submission_date=submitted_at,
                                last_update=submitted_at,
                            )
                            if submitted:
                                creator_name = (user.get_full_name() or user.email)[:255]
                                ProcedureQuestionResponse.objects.bulk_create(
                                    [
                                        ProcedureQuestionResponse(
                                            procedure_answer=answer,
                                            placement_id=placement_id,
                                            payload=payload,
                                            created_by=user,
                                            creator_name=creator_name,
                                            company_name=company.name if company else "",
                                        )
                                        for page_form in validated_forms
                                        for placement_id, payload in page_form.response_payloads().items()
                                    ]
                                )
                        return redirect("selfregistration")

    if 1 <= step <= len(pages) and form is None:
        form = saved_form(step)

    navigation_steps = [_("Procedure information")]
    navigation_steps.extend(str(page.category) for page in pages)
    navigation_steps.append(_("Confirmation"))
    if template.signature_required:
        navigation_steps.append(_("Signature"))

    primary_action = ""
    confirmation_sections = []
    if step < confirmation_step:
        primary_action = "next"
    elif step == confirmation_step:
        primary_action = "signature" if template.signature_required else "submit"
        template_name = template.safe_translation_getter("name", any_language=True)
        procedure_label = " — ".join(filter(None, (template_name, str(template.regulator))))
        confirmation_sections = [
            (
                _("Procedure information"),
                [
                    (_("Regulation"), str(template.regulation)),
                    (_("Procedure"), procedure_label),
                    (_("Entity name"), company.name if company else ""),
                    (_("Registered address"), (company.address or "") if company else ""),
                ],
            ),
            *summary,
        ]

    draft["step"] = step
    draft["furthest_step"] = max(furthest_step, step)
    return render(
        request,
        "selfregistration/new_procedure.html",
        {
            "company": company,
            "procedure": template,
            "answer": answer,
            "draft": signing.dumps(draft, salt=salt, compress=True),
            "step": step,
            "primary_action": primary_action,
            "furthest_step": draft["furthest_step"],
            "navigation_steps": navigation_steps,
            "page": pages[step - 1] if 1 <= step <= len(pages) else None,
            "confirmation_step": confirmation_step,
            "summary": summary,
            "confirmation_sections": confirmation_sections,
            "confirmed": confirmed,
            "confirmation_error": confirmation_error,
            "form": form,
            "show_form_errors": action != "refresh" and not action.startswith(("add:", "remove:")),
        },
    )
