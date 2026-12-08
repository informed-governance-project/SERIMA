from typing import TYPE_CHECKING

from django.conf import settings
from django.utils.translation import get_language
from django.utils.translation import gettext_lazy as _

from governanceplatform import __version__

from .globals import FUNCTIONALITIES, SIGNUP_ROLE
from .helpers import (
    is_observer_user,
    is_user_regulator,
    user_in_group,
)
from .models import ApplicationConfig, Functionality
from .settings import COOKIEBANNER, REGULATOR_CONTACT, SITE_NAME

if TYPE_CHECKING:
    from django.db.models import QuerySet


def extra_content_for_all_templates(request):
    user = request.user
    extra_data = {
        "site_name": SITE_NAME,
        "is_staff": user.is_staff,
        "is_only_admin": False,
        "regulator_name": REGULATOR_CONTACT["name"],
        # the menu links to key management only for users the API would serve
        "api_enabled": settings.API_ENABLED and user.is_authenticated and bool(user.get_api_modules()),
    }
    extra_data["is_regulator"] = is_user_regulator(user)
    extra_data["is_regulator_admin"] = user_in_group(user, "RegulatorAdmin")
    extra_data["is_observer"] = is_observer_user(user)

    if user_in_group(user, "PlatformAdmin"):
        extra_data["is_only_admin"] = True
        extra_data["template_header"] = "admin/base_site.html"
        extra_data["site_header"] = SITE_NAME + " " + _("Settings")
        extra_data["site_title"] = SITE_NAME

    return extra_data


def get_version(request):
    """
    Context proprocessor used to render the version of the sowftware
    in the HTML template.
    """
    return __version__


def instance_configurations(request):
    return {
        "regulator": REGULATOR_CONTACT,
        "cookiebanner": COOKIEBANNER,
    }


def ordered_modules(functionalities: QuerySet[Functionality]) -> list[dict[str, str]]:
    """Type, translated name and description of each functionality, in the order of FUNCTIONALITIES, which is the menu's."""
    by_type = {functionality.type: functionality for functionality in functionalities.prefetch_related("translations")}
    language = get_language()
    return [
        {
            "type": module_type,
            "name": by_type[module_type].safe_translation_getter("name", language_code=language),
            "description": by_type[module_type].safe_translation_getter("description", default="", language_code=language),
        }
        for module_type in FUNCTIONALITIES
        if module_type in by_type
    ]


def newcomer_modules() -> list[dict[str, str]]:
    """The modules an account created from the sign-up page reaches, offered to logged-out visitors."""
    return ordered_modules(Functionality.objects.filter(is_active=True, roles__name=SIGNUP_ROLE))


def user_modules(request):
    path = request.path
    user_modules = []
    module_labels = {}

    if request.user.is_authenticated:
        user_modules = ordered_modules(Functionality.objects.filter(type__in=request.user.get_module_permissions()))
        module_labels = {f"/{module['type']}": module["name"] for module in user_modules}

    name = next(
        (label for prefix, label in module_labels.items() if path.startswith(prefix)),
        _("Modules"),
    )

    return {
        "user_modules": user_modules,
        "current_module": name,
    }


def cookiebanner_version(request):
    try:
        cfg = ApplicationConfig.objects.get(key="cookiebanner")
        version = cfg.value
    except ApplicationConfig.DoesNotExist:
        version = 0
    return {"cookiebanner_version": version}
