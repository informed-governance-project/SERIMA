"""Who may read, create and edit a given incident report."""

from typing import TYPE_CHECKING

from django.db.models import Exists, OuterRef, Q

from governanceplatform.helpers import (
    is_observer_user,
    is_user_operator,
    is_user_regulator,
    user_in_group,
)
from governanceplatform.models import Company

from .models import Incident

if TYPE_CHECKING:
    from django.db.models import QuerySet

    from governanceplatform.models import Observer, User


def get_observer_incidents(observer: Observer) -> QuerySet[Incident]:
    """The incidents an observer is entitled to see, per its regulation rules."""
    base_qs = Incident.objects.exclude(sector_regulation__isnull=True)

    observer_regulations = observer.observerregulation_set.all()
    if not observer_regulations:
        return Incident.objects.none()

    final_q = Q()

    for observer_regulation in observer_regulations:
        regulation = observer_regulation.regulation
        sectors = observer_regulation.sectors.all()
        filter_conditions = observer_regulation.incident_rule
        conditions = filter_conditions.get("conditions", [])

        regulation_q = Q(sector_regulation__regulation=regulation)
        # A rule without sectors spans the whole regulation, asectorial incidents included
        sectors_q = Q(affected_sectors__in=sectors) if sectors else Q()

        if conditions:
            for condition in conditions:
                condition_q = Q()

                for code in condition.get("include", []):
                    condition_q &= Q(
                        Exists(
                            Company.entity_categories.through.objects.filter(
                                company=OuterRef("company"),
                                entitycategory__code=code,
                            )
                        )
                    )

                for code in condition.get("exclude", []):
                    condition_q &= ~Q(company__entity_categories__code=code)

                final_q |= regulation_q & sectors_q & condition_q
        else:
            final_q |= regulation_q & sectors_q

    return base_qs.filter(final_q).distinct()


def observer_can_access_incident(observer: Observer, incident: Incident) -> bool:
    return get_observer_incidents(observer).filter(pk=incident.pk).exists()


def can_access_incident(user: User, incident: Incident, company_id: int | None = None) -> bool:
    # if it's regulator incident
    if (
        is_user_regulator(user)
        and Incident.objects.filter(
            pk=incident.id,
            regulator=user.regulators.first(),
        ).exists()
    ):
        return True

    # RegulatorUser can access only incidents from accessible sectors.
    if (
        user_in_group(user, "RegulatorUser")
        and Incident.objects.filter(pk=incident.id, sector_regulation__regulator=user.regulators.first()).exists()
    ):
        return incident.affected_sectors.filter(id__in=user.get_sectors().all()).exists()

    # RegulatorAdmin can access only incidents from accessible regulators.
    if (
        user_in_group(user, "RegulatorAdmin")
        and Incident.objects.filter(pk=incident.id, sector_regulation__regulator=user.regulators.first()).exists()
    ):
        return True
    # OperatorAdmin/User can access only incidents related to selected company.
    # company_id is None for non-operator roles; without the guard the lookups
    # would become IS NULL and match company-less incidents.
    if (
        company_id
        and is_user_operator(user)
        and user.companyuser_set.filter(company__id=company_id, approved=True).exists()
        and Incident.objects.filter(pk=incident.id, company__id=company_id).exists()
    ):
        return True
    # IncidentUser can access their reports.
    if user_in_group(user, "IncidentUser") and Incident.objects.filter(pk=incident.id, contact_user=user).exists():
        return True
    if is_observer_user(user) and observer_can_access_incident(user.observers.first(), incident):
        return True

    return False


# check if the user is allowed to create an incident_workflow
def can_create_incident_report(user: User, incident: Incident, company_id: int | None = None) -> bool:
    # if it's incident user
    if user_in_group(user, "IncidentUser") and Incident.objects.filter(pk=incident.id, contact_user=user).exists():
        return True

    # if it's the incident of the user he can create
    if company_id and incident.contact_user == user and user.companyuser_set.filter(company__id=company_id, approved=True).exists():
        return True

    # if it's regulator incident
    if (
        is_user_regulator(user)
        and Incident.objects.filter(
            pk=incident.id,
            regulator=user.regulators.first(),
        ).exists()
    ):
        return True

    # OperatorAdmin/User can create only incidents related to selected company.
    if (
        company_id
        and is_user_operator(user)
        and user.companyuser_set.filter(company__id=company_id, approved=True).exists()
        and Incident.objects.filter(pk=incident.id, company__id=company_id).exists()
    ):
        return True

    return False


# check if the user is allowed to edit an incident_workflow
# for regulators to add message
def can_edit_incident_report(user: User, incident: Incident, company_id: int | None = None) -> bool:
    # Whoever may file a report may also edit it. Editing additionally lets the regulator
    # responsible for the incident's sector regulation add a message.
    if can_create_incident_report(user, incident, company_id):
        return True

    # Deleting a SectorRegulation leaves incidents behind (SET_NULL); they have no
    # regulator to match, so the remaining regulator branches cannot grant access.
    sector_regulation = incident.sector_regulation
    if sector_regulation is None:
        return False

    # if he is the regulator admin of the incident need to be link to his regulator
    if user_in_group(user, "RegulatorAdmin") and sector_regulation.regulator == user.regulators.first():
        return True
    # if he is the regulator user of the incident, he need to have the sectors
    if user_in_group(user, "RegulatorUser") and sector_regulation.regulator == user.regulators.first():
        return incident.affected_sectors.filter(id__in=user.get_sectors().all()).exists()

    return False


def can_export_incidents(user: User) -> bool:
    regulator = user.regulators.first()
    observer = user.observers.first()
    return bool(
        (
            regulator
            and user.regulatoruser_set.filter(
                regulator=regulator,
                is_regulator_administrator=True,
                can_export_incidents=True,
            ).exists()
        )
        or (observer and user.observeruser_set.filter(observer=observer, can_export_incidents=True).exists())
    )


def get_export_scope(user: User) -> QuerySet[Incident]:
    """The incidents an export may draw from, before the submitted filters narrow them."""
    if user_in_group(user, "RegulatorAdmin"):
        return Incident.objects.filter(sector_regulation__regulator__in=user.regulators.all())
    observer = user.observers.first()
    if is_observer_user(user) and observer:
        return get_observer_incidents(observer)
    return Incident.objects.none()


def get_exportable_incidents(user: User, filters: dict) -> QuerySet[Incident]:
    """The incidents the user may export, narrowed by the submitted filters.

    The scope is rebuilt from the user on every call, including inside the Celery task, so
    the filters can only narrow what the user may already see.
    """
    queryset = get_export_scope(user).filter(
        incident_notification_date__date__gte=filters["from_date"],
        incident_notification_date__date__lte=filters["to_date"],
    )
    if filters["regulation"]:
        queryset = queryset.filter(sector_regulation__regulation_id=filters["regulation"])
    if filters["sectorregulations"]:
        queryset = queryset.filter(sector_regulation_id__in=filters["sectorregulations"])
    return queryset
