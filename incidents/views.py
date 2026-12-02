import html
import json
import logging
from collections import defaultdict
from datetime import date
from functools import partial
from typing import TYPE_CHECKING
from urllib.parse import urlencode

import pytz
from celery.exceptions import CeleryError
from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.postgres.aggregates import ArrayAgg
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import CharField, F, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.http import FileResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.dateparse import parse_datetime
from django.utils.html import strip_tags
from django.utils.translation import gettext_lazy as _
from django.utils.translation import override
from django.views.decorators.http import require_http_methods
from django_countries import countries
from django_otp.decorators import otp_required
from formtools.wizard.views import SessionWizardView
from kombu.exceptions import OperationalError

from governanceplatform.async_pdf import discard_pdf, forget_pdf_task, get_pdf_task, pdf_error_response, queue_pdf_task, serve_pdf
from governanceplatform.decorators import check_user_is_correct, regulator_role_required
from governanceplatform.globals import PER_PAGE_CHOICES
from governanceplatform.helpers import (
    annotate_translated_field_from_related_models,
    bind_applicable_filters,
    celery_health_check,
    default_sort_key,
    get_active_company_from_session,
    get_by_public_id,
    is_observer_user,
    is_user_operator,
    is_user_regulator,
    render_error_messages,
    sort_queryset_by_field,
    update_list_params,
    user_in_group,
)
from governanceplatform.models import (
    Regulation,
    Sector,
    User,
)
from governanceplatform.settings import (
    MAX_PRELIMINARY_NOTIFICATION_PER_DAY_PER_USER,
    PARLER_DEFAULT_LANGUAGE_CODE,
    SITE_NAME,
    TIME_ZONE,
)

from .access_control import (
    approved_companies_by_user,
    assignable_companies,
    assignable_incident_ids,
    can_access_incident,
    can_assign_incident,
    can_create_incident_report,
    can_edit_incident_report,
    can_export_incidents,
    get_exportable_incidents,
    get_observer_incidents,
    regulator_assignable_companies,
)
from .email import send_email
from .filters import IncidentFilter
from .forms import (
    AssignIncidentForm,
    ContactForm,
    ExportIncidentsForm,
    IncidentStatusForm,
    RegulatorIncidentWorkflowCommentForm,
    get_forms_list,
)
from .globals import (
    ALLOWED_SORT_FIELDS,
    CONNECTOR_LOG_ROLE,
    REGIONAL_AREA,
    REPORT_STATUS_MAP,
    WORKFLOW_REVIEW_STATUS,
)
from .helpers import (
    convert_to_utc,
    create_entry_log,
    extract_ids,
    get_workflow_categories,
    is_deadline_exceeded,
    save_answers,
)
from .models import (
    Impact,
    Incident,
    IncidentExport,
    IncidentWorkflow,
    LogReportRead,
    ReportTimeline,
    SectorRegulation,
    SectorRegulationWorkflow,
    Workflow,
)
from .tasks import generate_incident_export_task, generate_incident_pdf_task, get_latest_reports

if TYPE_CHECKING:
    from uuid import UUID


logger = logging.getLogger(__name__)


@login_required
@otp_required
@check_user_is_correct
def get_incidents(request):
    """Returns the list of incidents depending on the account type."""
    user = request.user
    incidents = Incident.objects.filter(sector_regulation__isnull=False)
    html_view = "operator/incidents.html"
    preference_page = "regulator_incidents" if request.path == reverse("regulator_incidents") else "incidents"
    list_preferences = update_list_params(request, preference_page, IncidentFilter, ALLOWED_SORT_FIELDS)
    if isinstance(list_preferences, HttpResponseRedirect):
        return list_preferences
    incidents_filter_params = list_preferences.filters
    incidents_sort_params = list_preferences.sort

    if is_user_regulator(user):
        html_view = "regulator/incidents.html"
        request.session["is_regulator_incidents"] = False
        if request.path == reverse("regulator_incidents"):
            html_view = "operator/incidents.html"
            # Filter regulator incidents
            incidents = incidents.filter(regulator=user.regulators.first())
            request.session["is_regulator_incidents"] = True
        elif user_in_group(user, "RegulatorUser"):
            # RegulatorUser has access to all incidents linked by sectors.
            incidents = incidents.filter(
                sector_regulation__regulator__in=user.regulators.all(),
                affected_sectors__in=request.user.get_sectors().all(),
            ).distinct()

        else:
            # Filter incidents by regulator
            incidents = incidents.filter(sector_regulation__regulator__in=user.regulators.all())
    elif is_observer_user(user):
        html_view = "observer/incidents.html"
        incidents = get_observer_incidents(user.observers.first())
    elif is_user_operator(user):
        # OperatorAdmin/User can see all the reports of the selected company, and the notifier
        # their own incidents that no operator holds yet, whichever company is selected.
        visible = Q(is_awaiting_assignment=True, contact_user=user)
        company_id = request.session.get("company_in_use")
        if company_id and user.companyuser_set.filter(company__id=company_id, approved=True).exists():
            visible |= Q(company__id=company_id)
        incidents = incidents.filter(visible)
    else:
        # IncidentUser can see only their reports.
        incidents = incidents.filter(contact_user=user)

    # Apply sorting
    sort_field = incidents_sort_params["sort_field"]
    sort_direction = incidents_sort_params["sort_direction"]

    if sort_field == "company_name":
        annotated_name = ALLOWED_SORT_FIELDS.get(sort_field)["field"]
        incidents = annotate_translated_field_from_related_models(
            incidents,
            full_path="regulator__translations__full_name",
            annotated_name="__regulator_name",
        )
        incidents = incidents.annotate(
            **{
                annotated_name: Coalesce(
                    F("company__name"),
                    F("__regulator_name"),
                    F("company_name"),
                    output_field=CharField(),
                )
            }
        )

    if sort_field == "company_identifier":
        annotated_name = ALLOWED_SORT_FIELDS.get(sort_field)["field"]
        incidents = annotate_translated_field_from_related_models(
            incidents,
            full_path="regulator__translations__name",
            annotated_name="__regulator_identifier",
        )
        incidents = incidents.annotate(
            **{
                annotated_name: Coalesce(
                    F("company__identifier"),
                    F("__regulator_identifier"),
                    Value(""),
                    output_field=CharField(),
                )
            }
        )

    if sort_field in ["starting_date", "resolution_date"]:
        annotated_name = ALLOWED_SORT_FIELDS.get(sort_field)["field"]
        latest_incident_workflow = IncidentWorkflow.objects.filter(incident=OuterRef("pk")).order_by("-timestamp")
        incidents = incidents.annotate(
            **{annotated_name: Subquery(latest_incident_workflow.values(f"report_timeline__incident_{sort_field}")[:1])}
        )

    incidents = sort_queryset_by_field(
        incidents,
        sort_field,
        sort_direction,
        default_sort_key(preference_page),
        ALLOWED_SORT_FIELDS,
    )

    f, incidents_filter_params = bind_applicable_filters(partial(IncidentFilter, queryset=incidents), incidents_filter_params)
    incident_list = f.qs.prefetch_related(
        "sector_regulation__workflows__sectorregulationworkflow_set",
        "incidentworkflow_set__workflow__sectorregulationworkflow_set",
    )

    per_page = list_preferences.per_page
    page_number = incidents_filter_params.get("page")
    paginator = Paginator(incident_list, per_page)
    page_obj = paginator.get_page(page_number)

    awaiting_on_page = [incident for incident in page_obj.object_list if incident.is_awaiting_assignment]
    companies_by_notifier = approved_companies_by_user({incident.contact_user_id for incident in awaiting_on_page})
    all_companies = None
    # An incident user keeps reaching their incidents whoever holds them; an operator user does not.
    incident_user_ids = set(
        User.objects.filter(id__in={incident.contact_user_id for incident in awaiting_on_page}, groups__name="IncidentUser").values_list(
            "id", flat=True
        )
    )
    assignable_ids = assignable_incident_ids(user, awaiting_on_page)
    for incident in awaiting_on_page:
        if incident.pk not in assignable_ids:
            continue
        notifier_companies = companies_by_notifier.get(incident.contact_user_id, [])
        choices = notifier_companies
        if not incident.is_notified_by(user):
            if all_companies is None:
                all_companies = list(regulator_assignable_companies(user))
            # The notifier's operators come first: assigning elsewhere takes the incident out of their reach.
            notifier_companies = [company for company in notifier_companies if company in all_companies]
            choices = notifier_companies + [company for company in all_companies if company not in notifier_companies]
        if choices:
            incident.assignable_companies = json.dumps(
                [
                    {
                        "id": company.id,
                        "name": company.name,
                        "notifier_is_member": company in notifier_companies,
                        # Nobody to warn about once the notifier's account is gone
                        "notifier_loses_access": incident.contact_user_id is not None
                        and company not in notifier_companies
                        and incident.contact_user_id not in incident_user_ids,
                    }
                    for company in choices
                ]
            )

    for incident in page_obj.object_list:
        incident.all_reports = []
        completed_workflows = incident.get_workflows_completed()
        all_workflows = incident.get_all_workflows()
        completed_workflow_ids = [wf.workflow.id for wf in completed_workflows]
        all_workflow_ids = [wf.id for wf in all_workflows]

        incident.formsStatus = IncidentStatusForm(
            instance=incident,
        )

        for idx, report in enumerate(all_workflows):
            latest = incident.get_latest_incident_workflow_by_workflow(report)
            latest_id = latest.id if latest else None
            report_id = report.id
            latest_incident_workflow = None

            latest_incident_workflow = next(
                (iw for iw in completed_workflows if iw.workflow.id == report.id and (latest_id is None or iw.id == latest_id)),
                None,
            )

            status = (
                latest_incident_workflow.review_status
                if latest_incident_workflow
                else is_deadline_exceeded(
                    report,
                    incident,
                )
            )

            mapping = REPORT_STATUS_MAP.get(status, REPORT_STATUS_MAP["UNDE"])

            is_disabled = False

            if html_view == "operator/incidents.html":
                if incident.incident_status == "CLOSE":
                    is_disabled = True
                if not completed_workflows and idx != 0:
                    is_disabled = True
                elif idx < len(all_workflow_ids) - 1 and all_workflow_ids[idx + 1] in completed_workflow_ids:
                    is_disabled = True
                elif idx < len(all_workflow_ids) - 1 and idx > 1 and all_workflow_ids[idx - 1] not in completed_workflow_ids:
                    is_disabled = True
                elif (
                    len(all_workflow_ids) > 1
                    and idx == len(all_workflow_ids) - 1
                    and all_workflow_ids[idx - 1] not in completed_workflow_ids
                ):
                    is_disabled = True

            incident.all_reports.append(
                {
                    "id": report_id,
                    "name": str(report),
                    "latest_incident_workflow": latest_incident_workflow,
                    "css_class": mapping["class"],
                    "tooltip": mapping["tooltip"],
                    "is_disabled": is_disabled,
                }
            )

    is_filtered = {k: v for k, v in incidents_filter_params.items() if k not in ["page", "per_page", "sort_field", "sort_direction"]}

    return render(
        request,
        html_view,
        context={
            "site_name": SITE_NAME,
            "filter": f,
            "sort_field": sort_field,
            "sort_direction": sort_direction,
            "default_sort_field": default_sort_key(preference_page),
            "per_page_choices": PER_PAGE_CHOICES,
            "incidents": page_obj,
            "is_filtered": bool(is_filtered),
            "is_regulator_incidents": request.session.get("is_regulator_incidents", False),
            "can_export_incidents": can_export_incidents(user),
            "preference_page": preference_page,
            "visible_columns": list_preferences.columns,
            "show_legend": list_preferences.legend,
            "awaiting_assignment_count": (
                incidents.filter(is_awaiting_assignment=True, contact_user=user).count() if is_user_operator(user) else 0
            ),
        },
    )


@login_required
@otp_required
@check_user_is_correct
def get_form_list(request, form_list=None):
    """Initialize data for the preliminary notification."""
    if is_incidents_report_limit_reached(request):
        return redirect("incidents")
    if form_list is None:
        form_list = get_forms_list()
    contact_form = ContactForm()
    return FormWizardView.as_view(
        form_list,
        initial_dict={"0": contact_form.prepare_initial_value(request=request)},
        condition_dict={
            "3": lambda wizard: show_form_condition(wizard).get("has_sector", False),
            "4": lambda wizard: show_form_condition(wizard).get("detection_date_needed", False),
        },
    )(request)


@login_required
@otp_required
@check_user_is_correct
def create_workflow(request):
    incident_id = request.GET.get("incident_id", None)
    workflow_id = request.GET.get("workflow_id", None)
    if not workflow_id and not incident_id:
        messages.error(request, _("Missing data, incident report not created."))
        return redirect("incidents")

    incident = get_by_public_id(Incident, incident_id)
    workflow = Workflow.objects.filter(id=workflow_id).first()

    if not workflow:
        messages.error(request, _("Workflow not found"))
        return redirect("incidents")

    if not incident:
        messages.error(request, _("Incident not found"))
        return redirect("incidents")

    if incident.incident_status == "CLOSE":
        messages.error(request, _("The incident has been closed"))
        return redirect("incidents")

    if not incident.is_fillable(workflow):
        messages.error(request, _("Forbidden"))
        return redirect("incidents")

    user = request.user
    company_id = request.session.get("company_in_use")

    if not can_create_incident_report(user, incident, company_id):
        messages.error(request, _("Forbidden"))
        return redirect("incidents")
    form_list = get_forms_list(incident=incident)
    request.incident = incident.id
    request.workflow = workflow
    request.incident_workflow = None
    return WorkflowWizardView.as_view(
        form_list,
    )(request)


@login_required
@otp_required
@check_user_is_correct
def review_workflow(request):
    company_id = request.session.get("company_in_use")
    incident_workflow_id = request.GET.get("incident_workflow_id", None)
    if not incident_workflow_id:
        messages.error(request, _("No incident report could be found."))
        return redirect("incidents")
    user = request.user
    incident_workflow = get_by_public_id(IncidentWorkflow, incident_workflow_id)
    if incident_workflow is None:
        messages.error(request, _("No incident report could be found."))
        return redirect("incidents")

    incident = incident_workflow.incident

    is_regulator_incidents = request.session.get("is_regulator_incidents", False)

    is_regulator_incident = True if incident.regulator == user.regulators.first() and is_regulator_incidents else False

    if can_access_incident(user, incident, company_id):
        form_list = get_forms_list(
            incident=incident_workflow.incident,
            workflow=incident_workflow.workflow,
            incident_workflow=incident_workflow,
            is_regulator=is_user_regulator(user),
            is_regulator_incident=is_regulator_incident,
            read_only=True,
        )
        request.incident_workflow = incident_workflow.id
        return WorkflowWizardView.as_view(
            form_list,
            read_only=True,
        )(request)
    messages.error(request, _("Forbidden"))
    return redirect("incidents")


@login_required
@otp_required
@check_user_is_correct
def edit_workflow(request):
    incident_id = request.GET.get("incident_id", None)
    workflow_id = request.GET.get("workflow_id", None)
    incident_workflow_id = request.GET.get("incident_workflow_id", None)
    user = request.user
    company_id = request.session.get("company_in_use")
    incident = None
    incident_workflow = None
    if not workflow_id and not incident_id and not incident_workflow_id:
        messages.error(request, _("No incident report could be found."))
        return redirect("incidents")
    if workflow_id and incident_id:
        incident = get_by_public_id(Incident, incident_id)
        workflow = Workflow.objects.filter(id=workflow_id).first()
        if not workflow:
            messages.error(request, _("Workflow not found"))
            return redirect("incidents")
        if not incident:
            messages.error(request, _("Incident not found"))
            return redirect("incidents")
        if incident.incident_status == "CLOSE":
            messages.error(request, _("The incident has been closed"))
            return redirect("incidents")
        if not is_user_regulator(user):
            if not incident.is_fillable(workflow):
                messages.error(request, _("Forbidden"))
                return redirect("incidents")
    # for the moment we only pass the incident workflow for regulator
    elif incident_workflow_id and is_user_regulator(user):
        incident_workflow = get_by_public_id(IncidentWorkflow, incident_workflow_id)
        if incident_workflow is None:
            messages.error(request, _("No incident report could be found."))
            return redirect("incidents")
    else:
        messages.error(request, _("Forbidden"))
        return redirect("incidents")

    is_regulator_incidents = request.session.get("is_regulator_incidents", False)

    if incident and can_edit_incident_report(user, incident, company_id):
        is_regulator_incident = True if incident.regulator == user.regulators.first() and is_regulator_incidents else False

        if incident_workflow is None:
            incident_workflow = IncidentWorkflow.objects.filter(incident=incident, workflow=workflow).order_by("timestamp")
            incident_workflow = incident_workflow.last()

        if incident_workflow:
            request.incident = incident_workflow.incident.id
            form_list = get_forms_list(
                incident=incident_workflow.incident,
                workflow=incident_workflow.workflow,
                incident_workflow=incident_workflow,
                is_regulator=is_user_regulator(user),
                is_regulator_incident=is_regulator_incident,
            )
            request.incident_workflow = incident_workflow.id

            return WorkflowWizardView.as_view(
                form_list,
            )(request)
    if incident_workflow and can_edit_incident_report(user, incident_workflow.incident, company_id):
        is_regulator_incident = (
            True if incident_workflow.incident.regulator == user.regulators.first() and is_regulator_incidents else False
        )

        form_list = get_forms_list(
            incident=incident_workflow.incident,
            workflow=incident_workflow.workflow,
            incident_workflow=incident_workflow,
            is_regulator=is_user_regulator(user),
            is_regulator_incident=is_regulator_incident,
        )
        request.incident_workflow = incident_workflow.id

        return WorkflowWizardView.as_view(
            form_list,
        )(request)

    messages.error(request, _("Forbidden"))
    return redirect("incidents")


@login_required
@otp_required
@regulator_role_required
@check_user_is_correct
@require_http_methods(["POST"])
def edit_incident(request, incident_id: UUID):
    """Returns the list of incident as regulator."""

    company_id = request.session.get("company_in_use")

    try:
        incident = Incident.objects.get(public_id=incident_id)
    except Incident.DoesNotExist:
        messages.error(request, _("Incident not found"))
        return redirect("incidents")

    if not can_edit_incident_report(request.user, incident, company_id):
        return redirect("incidents")

    incident_form = IncidentStatusForm(request.POST, instance=incident)

    if incident_form.is_valid():
        incident = incident_form.save(commit=False)
        response = {"id": incident.public_id}
        incident_status = incident_form.cleaned_data.get("incident_status")
        old, new = incident_form.get_field_change("is_significative_impact")

        with transaction.atomic():
            incident.save()
            if old != new:
                message = "IMP. True" if new is True else "IMP. False"
                create_entry_log(request.user, incident, None, message, request)

        # Notify only once the closure is committed: a failed save must not leave
        # regulators told about a closure that never happened.
        if incident_status == "CLOSE" and incident.sector_regulation and incident.sector_regulation.closing_email:
            send_email(incident.sector_regulation.closing_email, incident)

        for field_name in incident_form.cleaned_data:
            response[field_name] = incident_form.cleaned_data[field_name]

        return JsonResponse(response)

    return redirect("incidents")


@login_required
@otp_required
@check_user_is_correct
def access_log(request, incident_id: UUID):
    user = request.user
    company_id = request.session.get("company_in_use")
    try:
        incident = Incident.objects.get(public_id=incident_id)
    except Incident.DoesNotExist:
        messages.error(request, _("Incident not found"))
        return JsonResponse({"error": "Incident not found"}, status=404)

    if not can_access_incident(user, incident, company_id):
        messages.error(request, _("Forbidden"))
        return JsonResponse({"error": "Forbidden"}, status=403)

    is_regulator_incidents = request.session.get("is_regulator_incidents", False)

    is_regulator_incident = True if incident.regulator == user.regulators.first() and is_regulator_incidents else False

    log = LogReportRead.objects.filter(incident=incident).order_by("-timestamp")
    if is_user_operator(user) or user_in_group(user, "IncidentUser"):
        log = (
            log.exclude(user__regulatoruser__isnull=False)
            .exclude(user__observers__isnull=False)
            # A deleted user leaves user=NULL, so the role recorded at logging time is all that is left to filter on.
            .exclude(user__isnull=True, role__in=["RegulatorAdmin", "RegulatorUser", "ObserverAdmin", "ObserverUser", CONNECTOR_LOG_ROLE])
        )
    if is_regulator_incident:
        log = log.filter(user__regulatoruser__regulator=user.regulators.first())
    context = {
        "log": log,
        "incident": incident,
    }
    return render(request, "modals/access_log.html", context)


@login_required
@otp_required
@check_user_is_correct
@require_http_methods(["POST"])
def download_incident_pdf(request, incident_id: UUID):
    incident = Incident.objects.filter(public_id=incident_id).first()
    if incident is None:
        return pdf_error_response(request, _("Incident not found"), 404)

    if not can_access_incident(request.user, incident, request.session.get("company_in_use")):
        return pdf_error_response(request, _("Forbidden"), 403)

    latest_workflow = incident.get_latest_incident_workflow()
    timestamp = latest_workflow.timestamp if latest_workflow else incident.incident_notification_date
    filename = f"Incident_{incident.incident_id}_{timestamp:%Y-%m-%d}.pdf"

    return queue_incident_pdf(request, incident, None, filename)


@login_required
@otp_required
@check_user_is_correct
@require_http_methods(["POST"])
def download_incident_report_pdf(request, incident_workflow_id: UUID):
    incident_workflow = IncidentWorkflow.objects.select_related("incident", "workflow").filter(public_id=incident_workflow_id).first()
    if incident_workflow is None:
        return pdf_error_response(request, _("No incident report could be found."), 404)

    incident = incident_workflow.incident
    if not can_access_incident(request.user, incident, request.session.get("company_in_use")):
        return pdf_error_response(request, _("Forbidden"), 403)

    filename = f"{incident.incident_id}_{incident_workflow.workflow.name}_{incident_workflow.timestamp:%Y-%m-%d}.pdf"

    return queue_incident_pdf(request, incident, incident_workflow, filename)


def queue_incident_pdf(request, incident: Incident, incident_workflow: IncidentWorkflow | None, filename: str) -> JsonResponse:
    incident_workflow_id = incident_workflow.id if incident_workflow else None

    return queue_pdf_task(
        request,
        "incident",
        generate_incident_pdf_task,
        (incident.id, incident_workflow_id, translation.get_language()),
        {"incident_id": incident.id, "incident_workflow_id": incident_workflow_id, "filename": filename},
    )


@login_required
@otp_required
@check_user_is_correct
@require_http_methods(["GET"])
def incident_pdf_download(request, task_id: UUID):
    task_key = str(task_id)
    pending_pdf = get_pdf_task(request, "incident", task_key)
    forget_pdf_task(request, task_key)

    user = request.user
    incident = Incident.objects.filter(pk=pending_pdf["incident_id"]).first()
    incident_workflow = IncidentWorkflow.objects.filter(pk=pending_pdf["incident_workflow_id"]).first()

    # Access can be revoked between the request and the download, so it is checked again
    # rather than trusted from the moment the file was produced.
    if incident is None or not can_access_incident(user, incident, request.session.get("company_in_use")):
        discard_pdf(task_key)
        messages.error(request, _("Forbidden"))
        return redirect("incidents")

    response = serve_pdf(task_key, pending_pdf["filename"])
    create_entry_log(user, incident, incident_workflow, "DOWNLOAD", request)

    return response


@login_required
@otp_required
@check_user_is_correct
@require_http_methods(["POST"])
def delete_incident(request, incident_id: UUID):
    user = request.user
    company_id = request.session.get("company_in_use")

    try:
        incident = Incident.objects.get(public_id=incident_id)
    except Incident.DoesNotExist:
        messages.error(request, _("Incident not found"))
        return redirect("incidents")

    if not can_create_incident_report(user, incident, company_id):
        messages.error(request, _("Forbidden"))
        return redirect("incidents")

    try:
        with transaction.atomic():
            # Lock the row for the whole check-then-delete. On PostgreSQL a concurrent
            # IncidentWorkflow insert must take FOR KEY SHARE on this parent row, which
            # conflicts with FOR UPDATE, so a report cannot slip in and be cascaded away.
            locked_incident = Incident.objects.select_for_update().get(pk=incident.pk)
            if locked_incident.workflows.exists():
                messages.error(request, _("The incident could not be deleted."))
            else:
                locked_incident.delete()
                messages.success(request, _("The incident has been deleted."))
    except Exception:
        logger.error(
            "Error deleting incident",
            extra={
                "incident_id": incident.pk,
                "user_id": user.id,
                "company_id": company_id,
            },
            exc_info=True,
        )
        messages.error(request, _("An error occurred while deleting the incident."))
        return redirect("incidents")
    return redirect("incidents")


@login_required
@otp_required
@check_user_is_correct
@require_http_methods(["POST"])
def assign_incident(request, incident_id: UUID):
    """Give an operator an incident notified without one; all its users then see it."""
    incident = Incident.objects.select_related("sector_regulation__regulator", "contact_user").filter(public_id=incident_id).first()
    if incident is None:
        messages.error(request, _("Incident not found"))
        return redirect("incidents")

    if not can_assign_incident(request.user, incident):
        messages.error(request, _("Forbidden"))
        return redirect("incidents")

    form = AssignIncidentForm(request.POST, companies=assignable_companies(request.user, incident))
    if not form.is_valid():
        messages.error(request, _("Select one of the operators listed."))
        return redirect("incidents")

    company = form.cleaned_data["company"]
    with transaction.atomic():
        # Of two assignments racing for the same incident, the second must not overwrite the first.
        awaiting = Incident.objects.filter(pk=incident.pk, is_awaiting_assignment=True)
        assigned = awaiting.update(company=company, is_awaiting_assignment=False)
        if assigned:
            create_entry_log(request.user, incident, None, f"ASSIGN {company.name}", request)

    if not assigned:
        messages.error(request, _("The incident has already been assigned to an operator."))
        return redirect("incidents")

    messages.success(
        request,
        _("Incident %(reference)s has been assigned to %(operator)s.") % {"reference": incident.incident_id, "operator": company.name},
    )
    return redirect("incidents")


def get_incident_export_choices(user: User) -> dict:
    """What the export form may offer, and which workflows and reports each choice leads to."""
    regulation_ids = []
    sectorregulation_ids = []
    workflows_ids = []

    if user_in_group(user, "RegulatorAdmin"):
        regulator = user.regulators.first()
        if regulator:
            sectorregulations = regulator.sectorregulation_set.all()
            regulation_ids = sectorregulations.values_list("regulation", flat=True).distinct()
            sectorregulation_ids = sectorregulations.values_list("id", flat=True).distinct()
            workflows_ids = sectorregulations.values_list("workflows", flat=True).distinct()

    elif is_observer_user(user):
        observer = user.observers.first()
        if observer:
            observer_regulations = observer.observerregulation_set.values_list("regulation", flat=True).distinct()
            regulation_ids = observer_regulations
            sectorregulations = SectorRegulation.objects.filter(regulation__in=observer_regulations)
            sectorregulation_ids = sectorregulations.values_list("id", flat=True).distinct()
            workflows_ids = sectorregulations.values_list("workflows", flat=True).distinct()

    regulation_qs = Regulation.objects.filter(id__in=regulation_ids).order_by("id")
    sectorregulation_qs = SectorRegulation.objects.filter(id__in=sectorregulation_ids).order_by("id")
    # A workflow can be reused by several sector regulations, so every id the user may see
    # is aggregated and the report filter offers it under each of them.
    workflow_qs = (
        Workflow.objects.filter(id__in=workflows_ids)
        .annotate(
            sectorregulation_ids=ArrayAgg(
                "sectorregulation__id",
                filter=Q(sectorregulation__id__in=sectorregulation_ids),
                distinct=True,
            )
        )
        .order_by("id")
    )

    sectorregulations_by_regulation = defaultdict(list)
    for sectorregulation_id, regulation_id in sectorregulation_qs.values_list("id", "regulation"):
        sectorregulations_by_regulation[str(regulation_id)].append(sectorregulation_id)

    reports_by_sectorregulation = defaultdict(list)
    for workflow in workflow_qs:
        for sectorregulation_id in workflow.sectorregulation_ids:
            reports_by_sectorregulation[str(sectorregulation_id)].append(workflow.id)

    return {
        "regulation_qs": regulation_qs,
        "sectorregulation_qs": sectorregulation_qs,
        "workflow_qs": workflow_qs,
        "sectorregulations_by_regulation": dict(sectorregulations_by_regulation),
        "reports_by_sectorregulation": dict(reports_by_sectorregulation),
    }


@login_required
@otp_required
@check_user_is_correct
@require_http_methods(["GET", "POST"])
def export_incidents(request):
    user = request.user

    if not can_export_incidents(user):
        messages.error(request, _("Forbidden"))
        return JsonResponse({"error": "Forbidden"}, status=403)

    choices = get_incident_export_choices(user)
    querysets = {key: choices[key] for key in ("regulation_qs", "sectorregulation_qs", "workflow_qs")}

    if request.method == "POST":
        form = ExportIncidentsForm(request.POST, **querysets)
        if form.is_valid():
            filters = form.get_filters()
            incidents = get_exportable_incidents(user, filters)
            has_rows = incidents.exists() if filters["mode"] == "summary" else get_latest_reports(incidents, filters["workflows"]).exists()

            if not has_rows:
                messages.error(request, _("No incidents available for export."))
                return JsonResponse({"messages": render_error_messages(request)}, status=400)

            extension = "xlsx" if filters["file_format"] == "xlsx" else "zip"
            export = IncidentExport.objects.create(
                user=user,
                regulation_id=filters["regulation"],
                filename=f"NI_export_{timezone.localtime().strftime('%Y%m%d-%H%M')}.{extension}",
            )

            try:
                task = generate_incident_export_task.delay(export.id, user.id, filters, translation.get_language())
            except OperationalError, CeleryError, ConnectionError:
                # Nothing was produced, so the job row would only ever sit at RUNNING.
                export.delete()
                logger.exception("Failed to queue the incident export", extra={"user_id": user.id})
                messages.error(request, _("The export could not be started. Please try again later."))
                return JsonResponse({"messages": render_error_messages(request)}, status=400)

            IncidentExport.objects.filter(id=export.id).update(task_id=task.id)

            return JsonResponse({"export_uuid": export.file_uuid})

        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
        return JsonResponse({"messages": render_error_messages(request)}, status=400)

    form = ExportIncidentsForm(**querysets)
    return render(
        request,
        "modals/export_incidents.html",
        {
            "form": form,
            "sectorregulations_by_regulation": choices["sectorregulations_by_regulation"],
            "reports_by_sectorregulation": choices["reports_by_sectorregulation"],
        },
    )


@login_required
@otp_required
@require_http_methods(["GET"])
def incident_export_status(request, file_uuid: UUID):
    export = get_object_or_404(IncidentExport, file_uuid=file_uuid, user=request.user)

    # A queued job whose worker or broker is gone would never change status, leaving the
    # browser polling for it forever.
    if export.task_status == "RUNNING" and not celery_health_check(settings.INTERACTIVE_QUEUE):
        export.task_status = "FAIL"
        export.save()

    response = {"status": export.task_status}

    if export.task_status == "DONE":
        response["download_uuid"] = export.file_uuid

    if export.task_status == "FAIL":
        messages.error(request, _("The export failed."))
        response["messages"] = render_error_messages(request)

    return JsonResponse(response)


@login_required
@otp_required
@require_http_methods(["GET"])
def download_incident_export(request, file_uuid: UUID):
    user = request.user

    # The right can be revoked between the export and its download, so it is checked again
    # rather than trusted from the moment the file was produced.
    if not can_export_incidents(user):
        return JsonResponse({"error": "Forbidden"}, status=403)

    # Until the task succeeds there is no complete file to send.
    export = get_object_or_404(IncidentExport, file_uuid=file_uuid, user=user, task_status="DONE")

    return FileResponse(open(export.get_file_path(), "rb"), as_attachment=True, filename=export.filename)


def is_incidents_report_limit_reached(request):
    number_preliminary_today = Incident.objects.filter(contact_user=request.user, incident_notification_date__date=date.today()).count()
    if number_preliminary_today >= MAX_PRELIMINARY_NOTIFICATION_PER_DAY_PER_USER:
        messages.error(
            request,
            _("The daily limit of incident reports has been reached. Please try again tomorrow."),
        )
        return True
    return False


# if there are no sectors or detection date needed don't show  condition dict for wizard
def show_form_condition(wizard):
    regulations_data = wizard.storage.get_step_data("1")
    regulators_data = wizard.storage.get_step_data("2")

    if not regulations_data or not regulators_data:
        return {"has_sector": False, "detection_date_needed": False}

    regulations_ids = regulations_data.getlist("1-regulations", [])
    regulator_ids = regulators_data.getlist("2-regulators", [])

    if not regulations_ids or not regulator_ids:
        return {"has_sector": False, "detection_date_needed": False}

    sector_regulation_qs = SectorRegulation.objects.filter(Q(regulation_id__in=regulations_ids) & Q(regulator_id__in=regulator_ids))

    has_sector = sector_regulation_qs.filter(sectors__isnull=False).exists()
    detection_date_needed = sector_regulation_qs.filter(is_detection_date_needed=True).exists()

    return {"has_sector": has_sector, "detection_date_needed": detection_date_needed}


class FormWizardView(SessionWizardView):
    """Wizard to manage the preliminary form."""

    template_name = "incidents/declaration.html"

    def get_context_data(self, form, **kwargs):
        context = super().get_context_data(form=form, **kwargs)

        context["steps"] = [
            _("Contact"),
            _("Legal bases"),
            _("Regulators"),
            _("Sectors"),
            _("Detection date"),
        ]
        context["action"] = "Create"
        context["is_regulator_incidents"] = self.request.session.get("is_regulator_incidents", False)
        if is_user_operator(self.request.user):
            context["active_company"] = get_active_company_from_session(self.request)
        return context

    def get_form(self, step=None, data=None, files=None):
        form = super().get_form(step=step, data=data, files=files)
        # An operator user notifies for the operator in use unless they chose another legal entity.
        # Disabled, the field keeps its initial value whatever is posted; it has to be enabled when
        # that choice was made, or the name typed would be dropped.
        if (step or self.steps.current) == "0" and is_user_operator(self.request.user) and get_active_company_from_session(self.request):
            other_entity = form.fields["notify_for_other_entity"].to_python(form.data.get(form.add_prefix("notify_for_other_entity")))
            form.fields["company_name"].disabled = not other_entity
        return form

    def render_goto_step(self, goto_step, **kwargs):
        form = self.get_form(self.steps.current, data=self.request.POST)

        if form.is_valid():
            current_data = form.cleaned_data
            storaged_data = self.get_cleaned_data_for_step(self.steps.current) or None

            # Cleared with None, not {}: empty data would bind the form and hide its initial values (e.g. TIME_ZONE)
            if storaged_data and self.steps.current in ["1", "2"] and current_data != storaged_data:
                self.storage.set_step_data(goto_step, None)
                self.storage.set_step_data("3", None)

            self.storage.set_step_data(self.steps.current, self.process_step(form))

        elif int(self.steps.current) < int(goto_step):
            return self.render_revalidation_failure(self.steps.current, form)
        else:
            self.storage.set_step_data(self.steps.current, None)

        # Both the Next button's target and the form list formtools caches per request were resolved before
        # this answer was stored, yet steps "3"/"4" exist only if the chosen regulations and regulators call for them.
        del self._resolved_form_list
        if int(goto_step) > int(self.steps.current):
            if self.steps.current == self.steps.last:
                return self.render_done(form, **kwargs)
            goto_step = self.steps.next

        return super().render_goto_step(goto_step, **kwargs)

    def get_form_initial(self, step):
        def get_step_list(step_num, key):
            step_data = self.storage.get_step_data(step_num) or None
            if not step_data:
                return []

            return step_data.getlist(key, [])

        if step == "2":  # Regulators
            regulations = get_step_list("1", "1-regulations")
            return self.initial_dict.get(step, {"regulations": regulations})

        if step == "3":  # Sectors
            regulations = get_step_list("1", "1-regulations")
            regulators = get_step_list("2", "2-regulators")
            sectors = get_step_list("3", "3-sectors")

            return self.initial_dict.get(
                step,
                {
                    "regulations": regulations,
                    "regulators": regulators,
                    "sectors": sectors,
                },
            )

        return self.initial_dict.get(step, {})

    def done(self, form_list, **kwargs):
        if is_incidents_report_limit_reached(self.request):
            return redirect("incidents")

        user = self.request.user
        data = self.get_all_cleaned_data()
        regulator = user.regulators.first() if is_user_regulator(user) else None
        company = None
        if not regulator and not data.get("notify_for_other_entity"):
            company = get_active_company_from_session(self.request)
        sectors_id = extract_ids(data.get("sectors", []))
        regulators_id = extract_ids(data.get("regulators", []))
        regulations_id = extract_ids(data.get("regulations", []))
        if regulator:
            company_name = str(regulator)
        elif company:
            company_name = company.name
        else:
            company_name = data.get("company_name")

        sector_regulations = (
            SectorRegulation.objects.filter(
                Q(sectors__in=sectors_id) | Q(sectors__isnull=True),
                regulator__in=regulators_id,
                regulation__in=regulations_id,
                workflows__isnull=False,
                active=True,
            )
            .order_by()
            .distinct()
        )

        if not sector_regulations.exists():
            messages.error(self.request, _("No incident notification workflow found for the selected criteria."))
            return redirect("incidents")

        incident_timezone = data.get("incident_timezone", TIME_ZONE)
        incident_detection_date = data.get("detection_date", None)

        if incident_detection_date:
            local_tz = pytz.timezone(incident_timezone)
            local_dt = local_tz.localize(incident_detection_date.replace(tzinfo=None))
            incident_detection_date = local_dt.astimezone(pytz.utc)

        created_incidents = []
        for sector_regulation in sector_regulations:
            opening_email_to_send = None
            with transaction.atomic():
                incident = Incident.objects.create(
                    contact_lastname=data.get("contact_lastname"),
                    contact_firstname=data.get("contact_firstname"),
                    contact_title=data.get("contact_title"),
                    contact_email=data.get("contact_email"),
                    contact_telephone=data.get("contact_telephone"),
                    # technical contact
                    technical_lastname=data.get("technical_lastname"),
                    technical_firstname=data.get("technical_firstname"),
                    technical_title=data.get("technical_title"),
                    technical_email=data.get("technical_email"),
                    technical_telephone=data.get("technical_telephone"),
                    incident_reference=data.get("incident_reference"),
                    complaint_reference=data.get("complaint_reference"),
                    contact_user=user,
                    company=company,
                    regulator=regulator,
                    is_awaiting_assignment=not company and not regulator,
                    company_name=company_name,
                    sector_regulation=sector_regulation,
                    incident_timezone=data.get("incident_timezone", TIME_ZONE),
                    incident_detection_date=incident_detection_date,
                )
                if incident:
                    created_incidents.append(incident)
                    # Detect if a regulator is submitting the incident
                    is_regulator_incidents = self.request.session.get("is_regulator_incidents", False)

                    self.is_regulator_incident = True if regulator and is_regulator_incidents else False

                    sec = sector_regulation.sectors.values_list("id", flat=True)
                    selected_sectors = Sector.objects.filter(id__in=sectors_id).values_list("id", flat=True)
                    affected_sectors = selected_sectors & sec
                    incident.affected_sectors.set(affected_sectors)

                    create_entry_log(user, incident, None, "CREATE", self.request)

                    # capture email to send after the atomic block
                    if sector_regulation.opening_email is not None:
                        opening_email_to_send = sector_regulation.opening_email

            # send The email notification opening — outside the atomic block
            if opening_email_to_send is not None:
                send_email(
                    opening_email_to_send,
                    incident,
                    send_to_observers=True,
                )

        if not company and not regulator:
            messages.success(
                self.request,
                _(
                    "Your notification %(references)s has been submitted. It is not linked to any operator: "
                    "only you and the regulator can see it. To be attached to the legal entity concerned, "
                    "please contact the regulator using Contact at the top right of the screen."
                )
                % {"references": ", ".join(i.incident_id for i in created_incidents)},
            )

        if sector_regulations.count() > 1:
            return redirect("regulator_incidents") if self.is_regulator_incident else redirect("incidents")

        sr_workflow = SectorRegulationWorkflow.objects.filter(sector_regulation=sector_regulation).order_by("position").first()

        if not sr_workflow or not sr_workflow.workflow:
            return redirect("incidents")

        query_params = urlencode(
            {
                "incident_id": incident.public_id,
                "workflow_id": sr_workflow.workflow.id,
            }
        )

        url = f"{reverse('create_workflow')}?{query_params}"
        return redirect(url)


def comment_text(comment: str | None) -> str:
    # Summernote leaves markup such as "<p><br></p>" behind when its text is deleted, so compare the visible text only
    return html.unescape(strip_tags(comment or "")).strip()


class WorkflowWizardView(SessionWizardView):
    """Wizard to manage the different workflows."""

    template_name = "incidents/declaration.html"
    incident = None
    workflow = None
    incident_workflow = None
    read_only = False

    def __init__(self, read_only=False, **kwargs):
        self.form_list = kwargs.pop("form_list")
        self.read_only = read_only
        super().__init__(**kwargs)

    def get_form_kwargs(self, step=None):
        user = self.request.user
        if step is None:
            step = self.steps.current
        kwargs = super().get_form_kwargs(step)

        position = int(step)
        is_regulator_incidents = self.request.session.get("is_regulator_incidents", False)

        if self.request.incident_workflow:
            self.incident_workflow = IncidentWorkflow.objects.get(pk=self.request.incident_workflow)
            self.incident = self.incident_workflow.incident
            self.workflow = self.incident_workflow.workflow
            self.is_regulator_incident = True if self.incident.regulator == user.regulators.first() and is_regulator_incidents else False
            sector_regulation = self.incident.sector_regulation
            regulation_sector_has_impacts = (
                sector_regulation is not None
                and Impact.objects.filter(
                    regulations=sector_regulation.regulation,
                    sectors__in=self.incident.affected_sectors.all(),
                ).exists()
            )

            self.workflow.is_impact_needed = bool(self.workflow.is_impact_needed and regulation_sector_has_impacts)

            is_new_incident_workflow = not self.read_only and (is_user_regulator(user) == self.is_regulator_incident)

            self.categories_workflow = get_workflow_categories(
                self.workflow,
                self.incident_workflow,
                is_new_incident_workflow,
            )

            if position == 0:
                kwargs.update(
                    {
                        "instance": self.incident_workflow.report_timeline,
                        "incident": self.incident,
                    }
                )
            # Regulator case
            elif (
                position == len(self.form_list) - 2
                and self.workflow.is_impact_needed
                and is_user_regulator(user)
                and not self.is_regulator_incident
            ):
                kwargs.update({"incident": self.incident, "incident_workflow": self.incident_workflow})
            elif position == len(self.form_list) - 1 and is_user_regulator(user) and not self.is_regulator_incident:
                kwargs.update({"instance": self.incident_workflow})
            # Operator case
            elif (
                position == len(self.form_list) - 1
                and self.workflow.is_impact_needed
                and (not is_user_regulator(user) or self.is_regulator_incident)
            ):
                kwargs.update({"incident": self.incident, "incident_workflow": self.incident_workflow})
            else:
                # regulator pass directly the incident_workflow
                kwargs.update(
                    {
                        "position": position - 1,
                        "incident_workflow": self.incident_workflow,
                        "categories_workflow": self.categories_workflow,
                        "is_new_incident_workflow": not self.read_only and (is_user_regulator(user) == self.is_regulator_incident),
                    }
                )
        elif self.request.incident:
            self.incident = Incident.objects.get(pk=self.request.incident)
            self.is_regulator_incident = True if self.incident.regulator == user.regulators.first() and is_regulator_incidents else False

            if not self.request.workflow:
                self.workflow = self.incident.get_next_step()
            else:
                self.workflow = self.request.workflow

            sector_regulation = self.incident.sector_regulation
            regulation_sector_has_impacts = (
                sector_regulation is not None
                and Impact.objects.filter(
                    regulations=sector_regulation.regulation,
                    sectors__in=self.incident.affected_sectors.all(),
                ).exists()
            )

            self.workflow.is_impact_needed = bool(self.workflow.is_impact_needed and regulation_sector_has_impacts)

            is_new_incident_workflow = not self.read_only and (is_user_regulator(user) == self.is_regulator_incident)

            self.categories_workflow = get_workflow_categories(
                self.workflow,
                self.incident_workflow,
                is_new_incident_workflow,
            )
            if position == 0:
                kwargs.update({"incident": self.incident})
            elif position == len(self.form_list) - 1 and self.workflow.is_impact_needed:
                kwargs.update({"incident": self.incident})
            else:
                kwargs.update(
                    {
                        "position": position - 1,
                        "workflow": self.workflow,
                        "incident": self.incident,
                        "categories_workflow": self.categories_workflow,
                        "is_new_incident_workflow": not self.read_only and (is_user_regulator(user) == self.is_regulator_incident),
                    }
                )

        return kwargs

    def get(self, request, *args, **kwargs):
        incident_workflow_id = request.GET.get("incident_workflow_id", None)
        if incident_workflow_id:
            company_id = request.session.get("company_in_use")
            user = request.user
            incident_workflow = get_by_public_id(IncidentWorkflow, incident_workflow_id)

            if incident_workflow and can_access_incident(user, incident_workflow.incident, company_id):
                create_entry_log(user, incident_workflow.incident, incident_workflow, "READ", request)

        return super().get(self, request, *args, **kwargs)

    def get_form(self, step=None, data=None, files=None):
        if step is None:
            step = self.steps.current
        position = int(step)
        user = self.request.user
        self.is_review = False

        # Operator : Complete an existing workflow or see historic
        # Regulator : See the report
        form = super().get_form(step=step, data=data, files=files)

        if self.incident:
            form.incident = self.incident

        # Read only for regulator except for last form (save comment)
        # Read only for operator review (read_only = True)
        if self.read_only:
            last_form_index = -1
        else:
            last_form_index = len(self.form_list) - 1
        if (is_user_regulator(user) and position != last_form_index) and not self.is_regulator_incident or self.read_only:
            self.is_review = True
            for field in form.fields:
                form.fields[field].disabled = True
                form.fields[field].required = False

                # replace following widget by more readable in read only
                if form.fields[field].widget.__class__.__name__ == "DropdownCheckboxSelectMultiple":
                    COUNTRY_DICT = dict(countries)
                    REGIONAL_DICT = dict(REGIONAL_AREA)
                    initial = " - ".join(
                        map(
                            lambda val: str(COUNTRY_DICT.get(val, REGIONAL_DICT.get(val, val))),
                            form.fields[field].initial,
                        )
                    )

                    new_field = forms.CharField(
                        required=False,
                        disabled=True,
                        label=form.fields[field].label,
                        initial=initial,
                        widget=forms.TextInput(attrs=form.fields[field].widget.attrs),
                    )
                    new_field.is_conditional = form.fields[field].is_conditional
                    form.fields[field] = new_field

        else:
            for field_name in form.fields:
                field = form.fields[field_name]
                widget_classes = field.widget.attrs.get("class", "")
                if "answer-modified" in widget_classes:
                    field.widget.attrs["class"] = widget_classes.replace("answer-modified", "").strip()

        return form

    def get_context_data(self, form, **kwargs):
        user = self.request.user
        context = super().get_context_data(form=form, **kwargs)
        raw_date = self.storage.extra_data.get("autosave_comment_date")
        context["autosave_comment_date"] = parse_datetime(raw_date) if raw_date else None

        if self.workflow is not None:
            context["action"] = "Edit" if self.read_only or (is_user_regulator(user) and not self.is_regulator_incident) else "Create"
            context["is_regulator_incident"] = self.is_regulator_incident
            context["steps"] = []
            context["steps"].append(_("Incident Timeline"))
            context["steps"].extend(self.categories_workflow)
            if self.workflow.is_impact_needed:
                sector_regulation = self.incident.sector_regulation
                regulation_sector_has_impacts = (
                    sector_regulation is not None
                    and Impact.objects.filter(
                        regulations=sector_regulation.regulation,
                        sectors__in=self.incident.affected_sectors.all(),
                    ).exists()
                )
                if regulation_sector_has_impacts:
                    context["steps"].append(_("Impacts"))

            user = self.request.user
            if is_user_regulator(user) and not self.is_regulator_incident:
                context["steps"].append(_("Comment/Explanation"))

            # Flag every step whose form holds a changed answer so the wizard
            # nav highlights them. Only relevant where the "answer-modified"
            # markers are kept (regulator review / read-only); operators have
            # them stripped in get_form, so skip the extra form builds for them.
            context["modified_steps"] = []
            if self.read_only or (is_user_regulator(user) and not self.is_regulator_incident):
                saved_is_review = getattr(self, "is_review", False)
                current_step = self.steps.current
                for step in self.steps.all:
                    step_form = form if step == current_step else self.get_form(step)
                    if any("answer-modified" in field.widget.attrs.get("class", "") for field in step_form.fields.values()):
                        context["modified_steps"].append(step)
                self.is_review = saved_is_review
        return context

    def render_goto_step(self, goto_step, **kwargs):
        current_step = self.steps.current
        form = self.get_form(current_step, data=self.request.POST, files=self.request.FILES)

        if int(current_step) < int(goto_step) and not form.is_valid():
            # If the form is not valid, we don't allow to go to the next step
            return self.render_revalidation_failure(current_step, form)

        self.storage.set_step_data(current_step, self.process_step(form))
        self.storage.set_step_files(current_step, self.process_step_files(form))

        # If the user is in review mode and is going to the last step,
        # we ensure that all previous steps are stored, this avoid render validation.
        if self.is_review and not self.read_only and goto_step == self.steps.last:
            for step in self.steps.all:
                if step == goto_step or self.storage.get_step_data(step):
                    continue
                form = self.get_form(step)
                self.storage.set_step_data(step, self.process_step(form))

        # Temporarily store the regulator's comment until the form is submitted
        if not self.read_only and isinstance(form, RegulatorIncidentWorkflowCommentForm):
            autosave_date = timezone.now()
            self.storage.set_step_data(current_step, self.process_step(form))
            self.storage.extra_data["autosave_comment_date"] = autosave_date.isoformat()

        return super().render_goto_step(goto_step, **kwargs)

    def done(self, form_list, **kwargs):
        user = self.request.user
        data = self.get_all_cleaned_data()
        if (not is_user_regulator(user) or self.is_regulator_incident) and not self.read_only:
            incident_timezone = data.get("incident_timezone", TIME_ZONE)
            incident_starting_date = data.get("incident_starting_date", None)
            incident_detection_date = data.get("incident_detection_date", None)
            incident_resolution_date = data.get("incident_resolution_date", None)
            local_tz = pytz.timezone(incident_timezone)
            email = self.workflow.submission_email or None
            self.incident = self.incident or get_object_or_404(Incident, pk=self.request.incident)
            self.incident.review_status = "DELIV"
            self.incident.incident_timezone = incident_timezone

            if incident_starting_date:
                incident_starting_date = convert_to_utc(incident_starting_date, local_tz)

            if incident_detection_date and not (
                self.incident.sector_regulation and self.incident.sector_regulation.is_detection_date_needed
            ):
                self.incident.incident_detection_date = convert_to_utc(incident_detection_date, local_tz)

            if incident_resolution_date:
                incident_resolution_date = convert_to_utc(incident_resolution_date, local_tz)

            with transaction.atomic():
                self.incident.save()
                # create the report timeline
                report_timeline = ReportTimeline.objects.create(
                    report_timeline_timezone=incident_timezone,
                    incident_starting_date=incident_starting_date,
                    incident_detection_date=self.incident.incident_detection_date,
                    incident_resolution_date=incident_resolution_date,
                )
                # We create a new incident workflow in all the case (history)
                incident_workflow = IncidentWorkflow.objects.create(
                    incident=self.incident,
                    workflow=self.workflow,
                    report_timeline=report_timeline,
                )
                save_answers(incident_workflow, self.workflow, data)
                create_entry_log(user, self.incident, incident_workflow, "CREATE", self.request)

            # send the submission email outside the atomic block
            if email and not self.incident.incident_status == "CLOSE":
                send_email(
                    email,
                    self.incident,
                    workflow=incident_workflow.workflow,
                    incident_workflow=incident_workflow,
                    send_to_observers=True,
                )
        # save the comment if the user is regulator
        elif is_user_regulator(user) and not self.read_only:
            incident_workflow = (
                IncidentWorkflow.objects.all().filter(incident=self.incident, workflow=self.workflow).order_by("-timestamp").first()
            )
            previous_comment = incident_workflow.comment
            incident_workflow.comment = data.get("comment", None)
            review_status = data.get("review_status", None)
            status_changed_email = None
            if review_status is not None and incident_workflow.review_status != review_status:
                if (
                    incident_workflow.incident.sector_regulation.report_status_changed_email
                    and not incident_workflow.incident.incident_status == "CLOSE"
                ):
                    status_changed_email = incident_workflow.incident.sector_regulation.report_status_changed_email
                incident_workflow.review_status = review_status
                with override(PARLER_DEFAULT_LANGUAGE_CODE):
                    status_label = dict(WORKFLOW_REVIEW_STATUS).get(review_status, "")
                    create_entry_log(
                        user,
                        self.incident,
                        incident_workflow,
                        f"REVIEW STATUS: {status_label}",
                        self.request,
                    )
            incident_workflow.save()
            if comment_text(incident_workflow.comment) != comment_text(previous_comment):
                create_entry_log(
                    user,
                    incident_workflow.incident,
                    incident_workflow,
                    "COMMENT",
                    self.request,
                )

            if status_changed_email is not None:
                send_email(
                    status_changed_email,
                    incident_workflow.incident,
                    workflow=incident_workflow.workflow,
                    incident_workflow=incident_workflow,
                )

        return redirect("regulator_incidents") if self.is_regulator_incident else redirect("incidents")
