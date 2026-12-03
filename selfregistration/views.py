from collections import Counter
from typing import TYPE_CHECKING, TypedDict
from uuid import UUID, uuid4

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.db import transaction
from django.db.models import Count, OuterRef, Q, Subquery
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseBadRequest, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from governanceplatform.decorators import check_user_is_correct
from governanceplatform.helpers import get_active_company_from_session
from governanceplatform.models import Company, RegulatorUser, Sector, User

from .dashboard import STATUS_APPEARANCES, STATUS_LEGEND
from .forms import ProcedurePageForm, ProcedureReviewForm
from .models import ProcedureQuestionResponse, ProcedureTemplate, ProcedureTemplateAnswer

if TYPE_CHECKING:
    from django.db.models import QuerySet


class ProcedureDraft(TypedDict):
    step: int
    furthest_step: int
    answers: dict[str, dict[str, list[str]]]
    counts: dict[str, dict[str, int]]


@login_required
@check_user_is_correct
def index(request: HttpRequest) -> HttpResponse:
    user = request.user
    if not isinstance(user, User) or "selfregistration" not in user.get_module_permissions():
        raise Http404
    if user.is_operator():
        company = get_active_company_from_session(request)
        if company is None:
            raise Http404
        return render_dashboard(
            request, ProcedureTemplateAnswer.objects.filter(company=company), "selfregistration/operator_dashboard.html", company=company
        )
    if user.in_group("RegulatorAdmin"):
        return redirect("selfregistration_regulator_dashboard")
    raise Http404


@login_required
@check_user_is_correct
@require_safe
def regulator_dashboard(request: HttpRequest) -> HttpResponse:
    user = request.user
    if not isinstance(user, User) or not user.in_group("RegulatorAdmin") or "selfregistration" not in user.get_module_permissions():
        raise Http404
    regulators = RegulatorUser.objects.filter(
        user=user, is_regulator_administrator=True, regulator__functionalities__type="selfregistration"
    ).values("regulator_id")
    # Pick the latest version visible to the regulator, even if an operator is working on a newer draft.
    answers = ProcedureTemplateAnswer.objects.filter(procedure_template__regulator__in=regulators).exclude(
        status=ProcedureTemplateAnswer.Status.UNSUBMITTED
    )
    return render_dashboard(request, answers, "selfregistration/regulator_dashboard.html")


@login_required
@check_user_is_correct
@require_safe
def register_data(request: HttpRequest) -> HttpResponse:
    user = request.user
    if not isinstance(user, User) or not user.in_group("RegulatorAdmin") or "selfregistration" not in user.get_module_permissions():
        raise Http404
    return render(request, "selfregistration/register_data.html")


def render_dashboard(
    request: HttpRequest, scoped_answers: QuerySet[ProcedureTemplateAnswer], template_name: str, *, company: Company | None = None
) -> HttpResponse:
    search = request.GET.get("search", "").strip()
    selected_statuses = [
        status for status in dict.fromkeys(request.GET.getlist("status")) if status in ProcedureTemplateAnswer.Status.values
    ]

    # Pick the latest version before applying filters so an older match cannot replace it.
    latest_version = scoped_answers.filter(reference=OuterRef("reference")).order_by("-creation_date", "-pk").values("pk")[:1]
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
                reference=OuterRef("reference"),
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
        if company is None:
            search_match |= Q(company__name__icontains=search) | Q(company_name__icontains=search)
        answers = answers.filter(search_match).distinct()

    dashboard_options: dict[str, object]
    if company:
        dashboard_options = {
            "dashboard_url_name": "selfregistration",
            "regulations": procedure_regulations(company),
            "creation_token": signing.dumps(str(uuid4()), salt=f"selfregistration.create.{company.pk}.{request.session.session_key}"),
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


def procedure_regulations(company: Company) -> list[tuple[str, list[ProcedureTemplate]]]:
    # A template with no sector restriction is available to every operator.
    templates = (
        ProcedureTemplate.objects.filter(
            active=True,
            state=ProcedureTemplate.State.PUBLISHED,
        )
        .filter(Q(sectors__isnull=True) | Q(sectors__in=company.sectors.all()))
        .select_related("regulation", "regulator")
        .prefetch_related("translations", "regulation__translations", "regulator__translations")
        .distinct()
    )
    grouped: dict[int, tuple[str, list[ProcedureTemplate]]] = {}
    for candidate in templates:
        if candidate.regulation_id not in grouped:
            grouped[candidate.regulation_id] = (str(candidate.regulation), [])
        grouped[candidate.regulation_id][1].append(candidate)
    return sorted(grouped.values(), key=lambda entry: entry[0].casefold())


def operator_company(request: HttpRequest) -> tuple[User, Company]:
    user = request.user
    if not isinstance(user, User) or not user.is_operator() or "selfregistration" not in user.get_module_permissions():
        raise Http404
    company = get_active_company_from_session(request)
    if company is None:
        raise Http404
    return user, company


@login_required
@check_user_is_correct
@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def new_procedure(request: HttpRequest) -> HttpResponse:
    user, company = operator_company(request)
    regulations = procedure_regulations(company)
    salt = f"selfregistration.create.{company.pk}.{request.session.session_key}"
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
                        "company_name": company.name,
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
@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def procedure(request: HttpRequest, public_id: UUID) -> HttpResponse:
    user = request.user
    if isinstance(user, User) and user.in_group("RegulatorAdmin") and "selfregistration" in user.get_module_permissions():
        regulators = RegulatorUser.objects.filter(
            user=user, is_regulator_administrator=True, regulator__functionalities__type="selfregistration"
        ).values("regulator_id")
        pending = ProcedureTemplateAnswer.objects.filter(
            public_id=public_id,
            procedure_template__regulator__in=regulators,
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
            updated = pending.update(
                status=decision.cleaned_data["review_status"],
                revision_deadline=decision.cleaned_data["revision_deadline"],
                review_comment=decision.cleaned_data["review_comment"],
                last_update=timezone.now(),
            )
            if not updated:
                raise Http404
            return redirect("selfregistration_regulator_dashboard")

        template = answer.procedure_template
        pages = list(template.pages.select_related("category").prefetch_related("category__translations"))
        review_steps = [
            ("information", _("Procedure information")),
            *((str(index), str(page.category)) for index, page in enumerate(pages, start=1)),
            ("confirmation", _("Confirmation")),
        ]
        step_indexes = {key: index for index, (key, _) in enumerate(review_steps)}
        step_index = step_indexes.get("confirmation" if decision.is_bound else request.GET.get("step", ""), 0)
        review_step = review_steps[step_index][0]
        review_page = None
        review_form = None
        if 1 <= step_index <= len(pages):
            review_page = pages[step_index - 1]
            responses = answer.question_responses.filter(
                Q(placement__page=review_page) | Q(placement__parent_group__placement__page=review_page)
            ).select_related("placement__parent_group__placement")
            review_form = ProcedurePageForm(review_page, responses=list(responses))

        tone, icon = STATUS_APPEARANCES[answer.status]
        return render(
            request,
            "selfregistration/regulator_procedure.html",
            {
                "answer": answer,
                "operator_name": answer.company_name or (answer.company.name if answer.company else "—"),
                "procedure": template,
                "review_step": review_step,
                "review_steps": review_steps,
                "previous_step": review_steps[step_index - 1][0] if step_index else None,
                "next_step": review_steps[step_index + 1][0] if step_index < len(review_steps) - 1 else None,
                "page": review_page,
                "form": review_form,
                "decision": decision,
                "status_tone": tone,
                "status_icon": icon,
            },
            status=400 if decision.is_bound else 200,
        )

    user, company = operator_company(request)
    answer = get_object_or_404(
        ProcedureTemplateAnswer.objects.select_related("procedure_template__regulation", "procedure_template__regulator"),
        public_id=public_id,
        company=company,
    )
    if answer.status != ProcedureTemplateAnswer.Status.UNSUBMITTED:
        return redirect("selfregistration")

    template = answer.procedure_template
    # Bind draft answers to this procedure and session until submission.
    salt = f"selfregistration.procedure.{answer.public_id}.{user.pk}.{request.session.session_key}"
    draft: ProcedureDraft = {"step": 0, "furthest_step": 0, "answers": {}, "counts": {}}
    action = ""
    if request.method == "POST":
        try:
            draft = signing.loads(request.POST.get("draft", ""), salt=salt, max_age=settings.SESSION_COOKIE_AGE)
        except signing.BadSignature:
            return HttpResponseBadRequest(_("This draft has expired or is invalid. Open New procedure to start again."))
        action = request.POST.get("action", "")

    pages = list(template.pages.select_related("category").prefetch_related("category__translations"))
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
        return ProcedurePageForm(pages[page_index - 1], data, draft["counts"].get(key))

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
                            # Claim the draft before inserting responses so concurrent submits cannot overwrite them.
                            submitted = ProcedureTemplateAnswer.objects.filter(
                                pk=answer.pk, company=company, status=ProcedureTemplateAnswer.Status.UNSUBMITTED
                            ).update(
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
                                            company_name=company.name,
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
                    (_("Entity name"), company.name),
                    (_("Registered address"), company.address or ""),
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
