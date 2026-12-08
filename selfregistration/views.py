import io
from collections import Counter
from functools import partial
from typing import TYPE_CHECKING, Literal, NamedTuple, TypedDict, TypeGuard
from uuid import UUID, uuid4

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Exists, F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseBadRequest, HttpResponseRedirect, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import formats, timezone
from django.utils.http import content_disposition_header
from django.utils.text import slugify
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from governanceplatform.decorators import check_user_is_correct
from governanceplatform.globals import PER_PAGE_CHOICES
from governanceplatform.helpers import (
    bind_applicable_filters,
    default_sort_key,
    format_export_datetime,
    get_active_company_from_session,
    list_session_key,
    sort_queryset_by_field,
    update_list_params,
    write_export_csv,
    write_tables_xlsx,
)
from governanceplatform.models import Company, Regulation, RegulatorUser, User

from .dashboard import ALLOWED_SORT_FIELDS, STATUS_APPEARANCES, STATUS_GROUPS, STATUS_LEGEND
from .filters import ProcedureAnswerFilter, RegisterEntryFilter
from .forms import (
    ConfirmCompanyForm,
    DashboardExportForm,
    ProcedurePageForm,
    ProcedureReviewForm,
    RegisterExportForm,
    RegisterPopulationForm,
)
from .models import ProcedureQuestionResponse, ProcedureTemplate, ProcedureTemplateAnswer, RegisterEntry, RegisterValue
from .register import DATE_COLUMNS, population_rows, register_entries, register_rows, register_templates, save_to_register, template_columns

if TYPE_CHECKING:
    from django.db.models import QuerySet

    from .models import PageInTemplate


SUBMISSION_ORDER = (F("submission_date").desc(nulls_last=True), "-creation_date", "-pk")
# Operators confirm from the homepage whether they act for their active company (its id) or for one not linked to them (None).
COMPANY_CHOICE_SESSION_KEY = "selfregistration_company"
# Opens the homepage dialog, for an operator who reached the module without confirming the company.
CONFIRM_COMPANY_PARAMETER = "confirm-selfregistration"
# The register's list preferences page, and the session key of its selected form version.
REGISTER_PAGE = "selfregistration_register"
REGISTER_SESSION_KEY = "selfregistration_register_template"
XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ProcedureStep(NamedTuple):
    """One entry of the step bar: the wizard moves by submitting `action`, the read-only view by following `href`."""

    label: str
    state: Literal["current", "reachable", "locked"]
    href: str = ""
    action: str = ""


class ProcedureDraft(TypedDict):
    step: int
    furthest_step: int
    answers: dict[str, dict[str, list[str]]]
    counts: dict[str, dict[str, int]]
    occurrences: dict[str, dict[str, list[str]]]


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


@login_required
@check_user_is_correct
@require_safe
@never_cache
def index(request: HttpRequest) -> HttpResponse:
    user = request.user
    if is_sr_reviewer(user):
        # Pick the latest version visible to the regulator, even if an operator is working on a newer draft.
        return render_dashboard(request, regulator_submissions(user), "regulator/sr_dashboard.html")
    if is_sr_regulator(user):
        return redirect("selfregistration_register_data")
    user = applicant_user(request)
    confirmed, company = chosen_company(request, user)
    if not confirmed:
        return redirect(f"{reverse('index')}?{CONFIRM_COMPANY_PARAMETER}")
    return render_dashboard(request, applicant_answers(user, company), "operator/sr_dashboard.html", applicant=True, company=company)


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
@never_cache
def register_data(request: HttpRequest) -> HttpResponse:
    user = request.user
    if not is_sr_regulator(user):
        raise Http404
    groups, default = register_versions(user)
    by_reference = {str(edition.reference): edition for _label, editions in groups for edition in editions}
    if "template" in request.GET and request.GET["template"] not in by_reference:
        raise Http404

    previous = request.session.get(REGISTER_SESSION_KEY, "")
    template = by_reference.get(request.GET.get("template", "")) or by_reference.get(previous) or default
    # One select picks the register: its regulation, as an option group, then its form version.
    register_groups = [(label, [(str(edition.reference), edition_label(edition)) for edition in editions]) for label, editions in groups]
    context: dict[str, object] = {"register_groups": register_groups, "template": template}
    if template is None:
        return render(request, "selfregistration/register_data.html", context)

    request.session[REGISTER_SESSION_KEY] = str(template.reference)
    if previous and previous != str(template.reference):
        # The page number belongs to the other form version's register.
        list_params = request.session.get(list_session_key(REGISTER_PAGE), {})
        request.session[list_session_key(REGISTER_PAGE)] = {key: value for key, value in list_params.items() if key != "page"}

    columns = template_columns(template)
    sort_fields = {key: {"field": key, "type": "datetime"} for key in DATE_COLUMNS} | {
        str(column.reference): {"field": "register_sort", "type": "string"} for column in columns
    }
    list_preferences = update_list_params(request, REGISTER_PAGE, RegisterEntryFilter, sort_fields)
    if isinstance(list_preferences, HttpResponseRedirect):
        return list_preferences
    entry_filter, filter_params = bind_applicable_filters(
        partial(RegisterEntryFilter, queryset=register_entries(template)), list_preferences.filters
    )
    sort_field = list_preferences.sort["sort_field"]
    sort_direction = list_preferences.sort["sort_direction"]
    entries = entry_filter.qs
    if sort_column := next((column for column in columns if str(column.reference) == sort_field), None):
        entries = entries.alias(
            register_sort=Subquery(RegisterValue.objects.filter(entry=OuterRef("pk"), column=sort_column).values("value")[:1])
        )
    entries = sort_queryset_by_field(entries, sort_field, sort_direction, default_sort_key(REGISTER_PAGE), sort_fields)
    page = Paginator(entries, list_preferences.per_page).get_page(filter_params.get("page"))
    visible = list_preferences.columns
    table_columns = [(str(column.reference), str(column), visible.get(str(column.reference), True)) for column in columns]
    context |= {
        "register_label": f"{next(label for label, editions in groups if template in editions)} — {edition_label(template)}",
        "columns": columns,
        "table_columns": table_columns,
        "visible_columns": visible,
        "entries": page,
        "rows": [
            (row.entry, [(key, shown, value) for (key, _label, shown), value in zip(table_columns, row.cells, strict=True)])
            for row in register_rows(list(page), columns)
        ],
        "filter": entry_filter,
        "is_filtered": any(key not in ("page", "per_page") for key in filter_params),
        "sort_field": sort_field,
        "sort_direction": sort_direction,
        "default_sort_field": default_sort_key(REGISTER_PAGE),
        "per_page_choices": PER_PAGE_CHOICES,
    }
    return render(request, "selfregistration/register_data.html", context)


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


@login_required
@check_user_is_correct
@require_http_methods(["GET", "POST"])
@never_cache
def register_export(request: HttpRequest) -> HttpResponse:
    user = request.user
    if not is_sr_regulator(user):
        raise Http404
    groups, default = register_versions(user)
    by_reference = {str(edition.reference): edition for _label, editions in groups for edition in editions}
    registers = [
        (str(index), label, [(str(edition.reference), edition_label(edition)) for edition in editions])
        for index, (label, editions) in enumerate(groups)
    ]
    form = RegisterExportForm(request.POST or None, registers=registers)
    title = _("Export register data")
    if request.method == "POST":
        if not form.is_valid():
            return render(request, "modals/sr_export.html", {"form": form, "registers": registers, "title": title}, status=400)
        return register_export_file(by_reference[form.cleaned_data["version"]], form.cleaned_data["file_format"])
    # The modal opens on the register the user last looked at.
    current = request.session.get(REGISTER_SESSION_KEY) or (str(default.reference) if default else "")
    for key, _label, versions in registers:
        if any(reference == current for reference, _version in versions):
            form = RegisterExportForm(initial={"register": key, "version": current}, registers=registers)
    return render(request, "modals/sr_export.html", {"form": form, "registers": registers, "title": title})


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


@login_required
@check_user_is_correct
@require_http_methods(["GET", "POST"])
@never_cache
def dashboard_export(request: HttpRequest) -> HttpResponse:
    user = request.user
    if not is_sr_reviewer(user):
        raise Http404
    submissions = regulator_submissions(user)
    regulations = sorted(
        Regulation.objects.filter(pk__in=submissions.values("procedure_template__regulation")).prefetch_related("translations"),
        key=lambda regulation: str(regulation).casefold(),
    )
    choices = [(str(index), str(regulation)) for index, regulation in enumerate(regulations)]
    form = DashboardExportForm(request.POST or None, regulations=choices)
    title = _("Export procedures")
    if request.method == "GET" or not form.is_valid():
        status = 400 if request.method == "POST" else 200
        return render(request, "modals/sr_export.html", {"form": form, "title": title}, status=status)
    regulation = regulations[int(form.cleaned_data["regulation"])]
    # One row per procedure: its latest submitted version, as on the dashboard.
    latest_version = submissions.filter(reference_group=OuterRef("reference_group")).order_by(*SUBMISSION_ORDER).values("pk")[:1]
    answers = (
        submissions.filter(pk=Subquery(latest_version), procedure_template__regulation=regulation, status__in=form.cleaned_data["statuses"])
        .select_related("company")
        .order_by(*SUBMISSION_ORDER)
    )
    table: list[list[str]] = [
        [_("Status"), _("Creation date"), _("Operator"), _("Regulation"), _("Reference")],
        *(
            [
                answer.get_status_display(),
                format_export_datetime(answer.creation_date),
                answer.company_name or (answer.company.name if answer.company else ""),
                str(regulation),
                answer.reference,
            ]
            for answer in answers
        ),
    ]
    return export_response("SR_procedures", str(regulation), table, form.cleaned_data["file_format"])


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


def register_scope(template: ProcedureTemplate) -> tuple[int, int]:
    return template.regulator_id, template.regulation_id


def edition_label(template: ProcedureTemplate) -> str:
    published = formats.date_format(timezone.localtime(template.published_at), "SHORT_DATE_FORMAT") if template.published_at else ""
    if template.state == ProcedureTemplate.State.PUBLISHED:
        return _("Current version (%(date)s)") % {"date": published}
    return _("Archived version (%(date)s)") % {"date": published}


def registrable_version(user: User, answer: ProcedureTemplateAnswer) -> bool:
    """Only the latest version of a procedure, once passed, can be saved to the register."""
    if answer.status != ProcedureTemplateAnswer.Status.PASSED:
        return False
    latest = regulator_submissions(user).filter(reference_group=answer.reference_group).order_by(*SUBMISSION_ORDER).first()
    return latest is not None and latest.pk == answer.pk


@login_required
@check_user_is_correct
@require_POST
@never_cache
def save_register(request: HttpRequest, public_id: UUID) -> HttpResponse:
    user = request.user
    if not is_sr_reviewer(user):
        raise Http404
    answer = get_object_or_404(regulator_submissions(user).select_related("procedure_template"), public_id=public_id)
    with transaction.atomic():
        answer.lock_group()
        answer.refresh_from_db(fields=["status"])
        entry = RegisterEntry.objects.filter(reference_group=answer.reference_group).prefetch_related("values").first()
        # A version is saved once; the next passed version replaces it in the register.
        if not registrable_version(user, answer) or (entry is not None and entry.answer_id == answer.pk):
            raise Http404
        rows = population_rows(answer, entry)
        form = RegisterPopulationForm(rows, request.POST)
        if not form.is_valid():
            return render_procedure_review(request, answer, register_form=form)
        save_to_register(answer, rows, form.cleaned_data, user)
    messages.success(request, _("The procedure was saved to the register."))
    return redirect(f"{reverse('selfregistration_snapshot', args=[answer.public_id])}?step=confirmation")


def render_dashboard(
    request: HttpRequest,
    scoped_answers: QuerySet[ProcedureTemplateAnswer],
    template_name: str,
    *,
    applicant: bool = False,
    company: Company | None = None,
) -> HttpResponse:
    if not applicant and "group" in request.GET:
        # Kept with the search rather than the filters: pagination and sort links leave it in place, and Reset clears it.
        session_key = list_session_key("selfregistration")
        session_params = request.session.get(session_key, {}).copy()
        session_params.pop("page", None)
        if request.GET["group"] in dict(STATUS_GROUPS):
            session_params["group"] = request.GET["group"]
        request.session[session_key] = session_params
    list_preferences = update_list_params(request, "selfregistration", ProcedureAnswerFilter, ALLOWED_SORT_FIELDS)
    if isinstance(list_preferences, HttpResponseRedirect):
        return list_preferences

    # Pick the latest version before applying filters so an older match cannot replace it.
    order = (Coalesce("submission_date", "creation_date").desc(), "-creation_date", "-pk") if applicant else SUBMISSION_ORDER
    latest_version = scoped_answers.filter(reference_group=OuterRef("reference_group")).order_by(*order).values("pk")[:1]
    answer_filter, filter_params = bind_applicable_filters(
        partial(
            ProcedureAnswerFilter,
            queryset=scoped_answers.filter(pk=Subquery(latest_version)),
            scoped_answers=scoped_answers,
            applicant=applicant,
            company=company,
        ),
        list_preferences.filters,
    )
    answers = answer_filter.qs.select_related("procedure_template__regulation", "procedure_template__regulator").prefetch_related(
        "procedure_template__translations",
        "procedure_template__regulation__translations",
        "procedure_template__regulator__translations",
    )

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
        # A status group narrows the filtered list after the counts are taken, so every group's count stays visible.
        selected_group = filter_params.get("group", "")
        if selected_group:
            answers = answers.filter(
                status__in=[status for status, appearance in STATUS_APPEARANCES.items() if appearance[0] == selected_group]
            )
        dashboard_options = {
            "status_groups": [(key, label, group_counts[key]) for key, label in STATUS_GROUPS],
            "selected_group": selected_group,
        }
    sort_field = list_preferences.sort["sort_field"]
    sort_direction = list_preferences.sort["sort_direction"]
    answers = sort_queryset_by_field(answers, sort_field, sort_direction, default_sort_key("selfregistration"), ALLOWED_SORT_FIELDS)
    page = Paginator(answers, list_preferences.per_page).get_page(filter_params.get("page"))
    return render(
        request,
        template_name,
        {
            "answers": page,
            "answer_rows": [(answer, *STATUS_APPEARANCES.get(answer.status, ("", ""))) for answer in page],
            "filter": answer_filter,
            "is_filtered": any(key not in ("page", "per_page", "group") for key in filter_params),
            "sort_field": sort_field,
            "sort_direction": sort_direction,
            "default_sort_field": default_sort_key("selfregistration"),
            "per_page_choices": PER_PAGE_CHOICES,
            "visible_columns": list_preferences.columns,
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


def visible_procedure_versions(request: HttpRequest) -> QuerySet[ProcedureTemplateAnswer]:
    user = request.user
    if is_sr_reviewer(user):
        return regulator_submissions(user)
    return applicant_answers(*applicant(request))


@login_required
@check_user_is_correct
@require_safe
@never_cache
def procedure_versions(request: HttpRequest, public_id: UUID) -> HttpResponse:
    scope = visible_procedure_versions(request)
    answer = get_object_or_404(scope, public_id=public_id)
    if request.GET.get("dialog") != "1":
        return redirect("selfregistration")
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
    scope = visible_procedure_versions(request)
    answer = get_object_or_404(scope.exclude(status=ProcedureTemplateAnswer.Status.UNSUBMITTED), public_id=public_id)
    return render_procedure_review(request, answer)


def render_procedure_review(
    request: HttpRequest,
    answer: ProcedureTemplateAnswer,
    decision: ProcedureReviewForm | None = None,
    register_form: RegisterPopulationForm | None = None,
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
    rejected = bound_decision or register_form is not None
    step_index = step_indexes.get("confirmation" if rejected else request.GET.get("step", ""), 0)
    review_page = pages[step_index - 1] if 1 <= step_index <= len(pages) else None
    tone, icon = STATUS_APPEARANCES[answer.status]
    register = None
    user = request.user
    if review_steps[step_index][0] == "confirmation" and decision is None and is_sr_reviewer(user) and registrable_version(user, answer):
        entry = RegisterEntry.objects.filter(reference_group=answer.reference_group).prefetch_related("values").first()
        if rows := population_rows(answer, entry):
            form = register_form or RegisterPopulationForm(rows)
            register = {
                "rows": [(row, form[row.name]) for row in rows],
                "saved": entry is not None and entry.answer_id == answer.pk,
            }
    return render(
        request,
        "selfregistration/procedure_version.html",
        {
            "answer": answer,
            "operator_name": answer.company_name or (answer.company.name if answer.company else "—"),
            "procedure": template,
            "review_step": review_steps[step_index][0],
            "review_steps": review_steps,
            "procedure_steps": [
                ProcedureStep(label, "current" if index == step_index else "reachable", href=f"?step={key}")
                for index, (key, label) in enumerate(review_steps)
            ],
            "previous_step": review_steps[step_index - 1][0] if step_index else None,
            "next_step": review_steps[step_index + 1][0] if step_index < len(review_steps) - 1 else None,
            "page": review_page,
            "form": ProcedurePageForm(review_page, responses=page_responses(answer, review_page.pk)) if review_page else None,
            "decision": decision,
            "status_tone": tone,
            "status_icon": icon,
            "register": register,
        },
        status=400 if rejected else 200,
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
        return redirect("selfregistration")

    return render_procedure_review(request, answer, decision)


@login_required
@check_user_is_correct
@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def procedure(request: HttpRequest, public_id: UUID) -> HttpResponse:
    user = request.user
    if is_sr_reviewer(user):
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
    if form is not None:
        form.add_autofill_suggestions(answer)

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
            "status_tone": STATUS_APPEARANCES[answer.status][0],
            "status_icon": STATUS_APPEARANCES[answer.status][1],
            "draft": signing.dumps(draft, salt=salt, compress=True),
            "step": step,
            "primary_action": primary_action,
            "furthest_step": draft["furthest_step"],
            "navigation_steps": navigation_steps,
            "procedure_steps": [
                ProcedureStep(
                    label,
                    "current" if index == step else "reachable" if index <= draft["furthest_step"] else "locked",
                    action=f"go:{index}",
                )
                for index, label in enumerate(navigation_steps)
            ],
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
