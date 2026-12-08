from typing import TypedDict

from django.utils.translation import gettext_lazy as _


def get_functionality_choices():
    return FUNCTIONALITIES


def get_api_module_choices():
    return API_MODULES


# New flag used for logs
ADDITION = 1
CHANGE = 2
DELETION = 3
VIEW = 4
CONNECTION = 5
DECONNECTION = 6
EXPORT = 7

ACTION_FLAG_CHOICES = {
    ADDITION: _("Addition"),
    CHANGE: _("Modification"),
    DELETION: _("Deletion"),
    # VIEW: _('View'),
    CONNECTION: _("Login"),
    DECONNECTION: _("Logout"),
    EXPORT: _("Export"),
}

# Status of an export built in the background, shared by every module that offers one.
EXPORT_STATUS = [
    ("RUNNING", "Running"),
    ("DONE", "Successful"),
    ("FAIL", "Failed"),
]

# Excel refuses a longer sheet name.
EXCEL_SHEET_NAME_MAX_LENGTH = 31
# Excel refuses to open a file holding a longer cell without repairing it.
EXCEL_CELL_MAX_LENGTH = 32767

# Functionalities list
FUNCTIONALITIES = {
    "incidents": _("Incident notification"),
    "securityobjectives": _("Security Objective"),
    "reporting": _("Reporting"),
    "selfregistration": _("Self-registration"),
}

# Roles a platform admin may enable on each functionality. A role left out here can
# never reach the module, so offering it in the admin would be a switch that does nothing.
FUNCTIONALITY_ELIGIBLE_ROLES = {
    "incidents": ["RegulatorAdmin", "RegulatorUser", "OperatorAdmin", "OperatorUser", "IncidentUser", "ObserverAdmin", "ObserverUser"],
    "securityobjectives": ["RegulatorAdmin", "RegulatorUser", "OperatorAdmin", "OperatorUser"],
    "reporting": ["RegulatorAdmin", "RegulatorUser"],
    "selfregistration": [
        "RegulatorAdmin",
        "RegulatorUser",
        "OperatorAdmin",
        "OperatorUser",
        "IncidentUser",
        "ObserverAdmin",
        "ObserverUser",
    ],
}

# Functionalities switched for the whole instance: a regulator user needs no switch on their regulator.
INSTANCE_WIDE_FUNCTIONALITIES = {"incidents"}

# Role given to an account created from the sign-up page. The landing page offers logged-out visitors
# the modules this role opens, since those are the ones a new account reaches.
SIGNUP_ROLE = "IncidentUser"

# Modules the read-only API serves, one per viewset `module`. Listed explicitly rather than derived from
# FUNCTIONALITIES: a module belongs here only once it has an endpoint, or granting it would do nothing.
# The APIModuleAccess rows follow this dict on every migrate (signals.sync_api_modules).
API_MODULES = {
    "incidents": FUNCTIONALITIES["incidents"],
    "securityobjectives": FUNCTIONALITIES["securityobjectives"],
    "reporting": FUNCTIONALITIES["reporting"],
}

# Roles a platform admin may grant API access to, per module. The API never widens web access, so
# each list stays within the roles that reach the module on the web.
API_ELIGIBLE_ROLES = {
    "incidents": FUNCTIONALITY_ELIGIBLE_ROLES["incidents"],
    "securityobjectives": FUNCTIONALITY_ELIGIBLE_ROLES["securityobjectives"],
    "reporting": FUNCTIONALITY_ELIGIBLE_ROLES["reporting"],
}

# Crockford base32 omits I, L, O and U so a reference survives being read aloud or
# transcribed from a PDF without being confused for 1 or 0.
CROCKFORD_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
REFERENCE_TOKEN_LENGTH = 8

# List pages whose display choices are kept per user across sessions (UserPreference).
# Column names follow the table's data-sort-field so they survive columns being added
# or reordered; a column whose content depends on the role gets one neutral name.
INCIDENT_LIST_COLUMNS = (
    "status",
    "last_update",
    "notification_date",
    "detection_date",
    "starting_date",
    "resolution_date",
    "company_identifier",
    "company_name",
    "regulator",
    "regulation",
    "reference",
    "sectors",
    "report",
)
INCIDENT_LIST_HIDDEN_COLUMNS = ("detection_date", "starting_date", "resolution_date", "reference")


class ListPreferencePage(TypedDict, total=False):
    aspects: tuple[str, ...]
    # A key of the module's ALLOWED_SORT_FIELDS, and the direction.
    default_sort: tuple[str, str]
    # Or the dotted path of a function returning the user's columns, for a page whose columns are data.
    columns: tuple[str, ...] | str
    hidden_columns: tuple[str, ...]


LIST_PREFERENCE_PAGES: dict[str, ListPreferencePage] = {
    "incidents": {
        "aspects": ("filters", "sort", "columns", "legend"),
        "default_sort": ("last_update", "desc"),
        "columns": INCIDENT_LIST_COLUMNS,
        "hidden_columns": INCIDENT_LIST_HIDDEN_COLUMNS,
    },
    "regulator_incidents": {
        "aspects": ("filters", "sort", "columns", "legend"),
        "default_sort": ("last_update", "desc"),
        "columns": INCIDENT_LIST_COLUMNS,
        "hidden_columns": INCIDENT_LIST_HIDDEN_COLUMNS,
    },
    "securityobjectives": {
        "aspects": ("filters", "sort", "columns", "legend"),
        "default_sort": ("last_update", "desc"),
        "columns": (
            "status",
            "last_update",
            "submit_date",
            "identifier",
            "framework",
            "company",
            "sectors",
            "year",
            "progress",
        ),
    },
    "so_declaration": {
        "aspects": ("legend",),
    },
    "selfregistration": {
        "aspects": ("filters", "sort", "columns"),
        "default_sort": ("last_update", "desc"),
        # "company" is the operator for regulators and the procedure for operators; regulators have no regulator column.
        "columns": ("status", "creation_date", "company", "regulator", "regulation", "reference", "sectors"),
    },
    "selfregistration_register": {
        "aspects": ("filters", "sort", "columns"),
        "default_sort": ("registered_at", "desc"),
        # Besides the two dates, each form version has its own columns, configured by the regulator.
        "columns": "selfregistration.register.register_column_keys",
    },
    "reporting": {
        "aspects": ("filters", "sort", "columns"),
        "default_sort": ("updated_at", "desc"),
        "columns": ("updated_at", "created_at", "created_by", "name", "regulation", "standard", "year", "sectors"),
    },
    "reporting_project_dashboard": {
        "aspects": ("filters", "sort"),
        "default_sort": ("company", "desc"),
    },
    "report_recommendations": {
        "aspects": ("filters",),
    },
}

# Written by the preferences endpoint; filters and sort are written by the list views.
CLIENT_PREFERENCE_ASPECTS = ("columns", "legend")

# Kept in the session only: a search or a page number carried into the next login would
# hide rows without the user remembering why.
SESSION_ONLY_LIST_PARAMS = ("search", "page")

# Shared by every list: they all render the same pagination component. Keep it ascending:
# the template reads the first entry as the smallest page size, below which it hides pagination.
PER_PAGE_CHOICES = (10, 25, 50, 100)
DEFAULT_PER_PAGE = 10
