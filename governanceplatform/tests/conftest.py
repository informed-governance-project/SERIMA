import pytest
from django.contrib.auth.models import Group
from django.utils import timezone
from django.utils.translation import activate

from conftest import import_from_json
from governanceplatform.globals import FUNCTIONALITY_ELIGIBLE_ROLES
from governanceplatform.models import (
    Company,
    CompanyUser,
    EntityCategory,
    Functionality,
    Observer,
    ObserverRegulation,
    Regulation,
    Regulator,
    Sector,
    User,
)
from governanceplatform.permissions import update_all_group_permissions
from governanceplatform.tests.data import (
    companies_data,
    functionalities_data,
    observers_data,
    permission_groups,
    regulations,
    regulators_data,
    sectors,
    users,
)


# Creates the group assigned to temporary incident-reporting users.
@pytest.fixture
def incident_user_group(db):
    return Group.objects.get_or_create(name="IncidentUser")[0]


# Returns a factory that creates a user with controlled account activity dates.
@pytest.fixture
def create_incident_user(incident_user_group):
    def _create_incident_user(*, email, date_joined, last_login=None, group=None):
        user = User.objects.create_user(email=email, password="password")
        User.objects.filter(pk=user.pk).update(date_joined=date_joined, last_login=last_login)
        user.refresh_from_db()
        user.groups.add(group or incident_user_group)
        return user

    return _create_incident_user


@pytest.fixture
def operator_admin_with_pending_link(populate_db):
    """
    An OperatorAdmin of COM1, an approved member of it, and an IncidentUser whose link awaits approval.

    populate_db links opadmin@com1.lu without setting is_company_administrator, so the CompanyUser
    post_save signal leaves the account as an OperatorUser. Promoting the link here is what actually
    puts it in the OperatorAdmin group.
    """
    company = Company.objects.get(identifier="COM1")

    operator_admin = User.objects.get(email="opadmin@com1.lu")
    admin_link = CompanyUser.objects.get(user=operator_admin, company=company)
    admin_link.is_company_administrator = True
    admin_link.save()
    operator_admin.refresh_from_db()

    member = User.objects.get(email="opuser@com1.lu")
    incident_user = User.objects.get(email="iu1@iu.lu")

    return {
        "company": company,
        "operator_admin": operator_admin,
        "admin_link": admin_link,
        "member": member,
        "member_link": CompanyUser.objects.get(user=member, company=company),
        "incident_user": incident_user,
        "pending_link": CompanyUser.objects.create(user=incident_user, company=company, approved=False),
    }


@pytest.fixture
def populate_db(db):
    """
    Populate the DB
    """

    # Force default language for translatable
    activate("en")

    # Dependencies M2M
    entity_category = EntityCategory.objects.create(label="Critical")

    # Create companies
    created_companies = import_from_json(Company, companies_data)

    # Create functionnality; the incidents one comes from a migration unless a transactional test flushed it
    created_functionalities = [
        Functionality.objects.get_or_create(type=entry["type"], defaults={"name": entry["name"]})[0] for entry in functionalities_data
    ]

    # Create regulators
    created_regulators = import_from_json(Regulator, regulators_data)

    # Create an observer
    created_observers = import_from_json(Observer, observers_data)

    # Create permission groups
    # The incidents functionality migration already creates the role groups
    created_permission_groups = [Group.objects.get_or_create(**entry)[0] for entry in permission_groups]
    # Open every functionality to all its eligible roles, so the per-entity switches decide access
    for functionality in created_functionalities:
        functionality.roles.set(Group.objects.filter(name__in=FUNCTIONALITY_ELIGIBLE_ROLES[functionality.type]))

    # Create sectors
    created_sectors = import_from_json(Sector, sectors)

    # Create regulations
    created_regulations = import_from_json(Regulation, regulations)
    # Rules without sectors span every sector, asectorial incidents included
    for regulation in created_regulations:
        ObserverRegulation.objects.create(observer=created_observers[0], regulation=regulation)

    # Create users
    created_users = import_from_json(User, users)
    # special set for user and permissions
    initialize_user(created_users)
    link_entity_user(users, created_users)
    update_all_group_permissions()

    return {
        "companies": created_companies,
        "functionnalities": created_functionalities,
        "regulators": created_regulators,
        "observers": created_observers,
        "entity_categories": [entity_category],
        "permissions_groups": created_permission_groups,
        "sectors": created_sectors,
        "regulations": created_regulations,
        "users": created_users,
    }


def initialize_user(users):
    for user in users:
        user.accepted_terms_date = timezone.now()
        user.save()


def link_entity_user(raw_data, created_users):
    for user in raw_data:
        if "email" in user:
            user_db = User.objects.filter(email=user["email"]).first()
            if "companies" in user and user_db:
                for c in user["companies"]:
                    if "identifier" in c:
                        company_db = Company.objects.get(identifier=c["identifier"])
                        user_db.companies.add(company_db)
                        user_db.save()
                        cu = CompanyUser.objects.get(user=user_db, company=company_db)
                        cu.approved = c["approved"] if "approved" in c else True
                        cu.save()
