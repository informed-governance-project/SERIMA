from __future__ import annotations

import hashlib
import importlib
import logging
import secrets
import uuid
from typing import TYPE_CHECKING

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.contrib import admin
from django.contrib.auth.models import AbstractUser, Group, PermissionsMixin
from django.contrib.sessions.base_session import AbstractBaseSession
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Deferrable
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.translation import gettext, ngettext
from django.utils.translation import gettext_lazy as _
from django.views.decorators.debug import sensitive_variables
from django_countries.fields import CountryField
from parler.models import TranslatableModel, TranslatedFields
from phonenumber_field.modelfields import PhoneNumberField

from .connectors.registry import connector_type_choices
from .globals import (
    ACTION_FLAG_CHOICES,
    API_ELIGIBLE_ROLES,
    INSTANCE_WIDE_FUNCTIONALITIES,
    get_api_module_choices,
    get_functionality_choices,
)
from .managers import CustomUserManager
from .settings import CONNECTOR_SECRET_KEY

if TYPE_CHECKING:
    from datetime import datetime

    from django.db.models import QuerySet

logger = logging.getLogger(__name__)


class ApplicationConfig(models.Model):
    key = models.CharField(max_length=128, unique=True)
    value = models.CharField(max_length=255)

    def change_uuid_value(self):
        self.value = uuid.uuid4().hex[:8]
        self.save()


# sector
class Sector(TranslatableModel):
    translations = TranslatedFields(name=models.CharField(_("Name"), max_length=100))
    parent = models.ForeignKey(
        "self",
        null=True,
        on_delete=models.CASCADE,
        blank=True,
        default=None,
        verbose_name=_("Parent Sector"),
        related_name="children",
    )
    acronym = models.CharField(verbose_name=_("Acronym"), max_length=4, unique=True)

    # name of the regulator who create the object
    creator_name = models.CharField(
        verbose_name=_("Creator name"),
        max_length=255,
        blank=True,
        default=None,
        null=True,
    )
    creator = models.ForeignKey(
        "governanceplatform.regulator",
        verbose_name=_("Creator"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        default=None,
    )

    def get_safe_translation(self):
        name_translation = self.safe_translation_getter("name", any_language=True)
        return name_translation or ""

    def __str__(self):
        name = self.safe_translation_getter("name", any_language=True)
        if name and self.parent:
            parent_name = self.parent.safe_translation_getter("name", any_language=True)
            return parent_name + " → " + name
        if name and self.parent is None:
            return name
        return ""

    class Meta:
        verbose_name = _("Sector")
        verbose_name_plural = _("Sectors")


# esssential services
class Service(TranslatableModel):
    translations = TranslatedFields(name=models.CharField(_("Name"), max_length=100))
    sector = models.ForeignKey(Sector, verbose_name=_("Sector"), on_delete=models.CASCADE)
    acronym = models.CharField(verbose_name=_("Acronym"), max_length=4)

    def __str__(self):
        name_translation = self.safe_translation_getter("name", any_language=True)
        return name_translation if name_translation else ""

    class Meta:
        verbose_name = _("Service")
        verbose_name_plural = _("Services")


class Functionality(TranslatableModel):
    translations = TranslatedFields(
        name=models.CharField(verbose_name=_("Name"), max_length=100),
        # Shown on the module's card on the homepage.
        description=models.TextField(verbose_name=_("Description"), blank=True, default=""),
    )

    type = models.CharField(
        verbose_name=_("Type"),
        max_length=100,
        choices=get_functionality_choices,
        null=False,
        unique=True,
    )
    roles = models.ManyToManyField(
        Group,
        verbose_name=_("Roles"),
        blank=True,
        related_name="functionalities",
    )
    # Switching a module off keeps its roles and regulators, so switching it back on restores access as it was.
    is_active = models.BooleanField(verbose_name=_("Active"), default=True)

    def __str__(self):
        name_translation = self.safe_translation_getter("name", any_language=True)
        return name_translation or ""

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["type"],
                name="Unique_Type",
                deferrable=Deferrable.DEFERRED,
            ),
        ]
        verbose_name = _("Functionality")
        verbose_name_plural = _("Functionalities")


class APIModuleAccess(models.Model):
    module = models.CharField(verbose_name=_("Module"), max_length=100, choices=get_api_module_choices, unique=True)
    roles = models.ManyToManyField(Group, verbose_name=_("Roles"), blank=True, related_name="api_modules")

    def __str__(self):
        return str(get_api_module_choices().get(self.module, self.module))

    class Meta:
        verbose_name = _("API access")
        verbose_name_plural = _("API access")


# operator has type (critical, essential, etc.) who give access to functionalities
class OperatorType(TranslatableModel):
    translations = TranslatedFields(type=models.CharField(verbose_name=_("Type"), max_length=100))
    functionalities = models.ManyToManyField(
        Functionality,
        verbose_name=_("Functionalities"),
    )

    def __str__(self):
        type_translation = self.safe_translation_getter("type", any_language=True)
        return type_translation or ""


# operator are companies
class Company(models.Model):
    identifier = models.CharField(
        max_length=10,
        verbose_name=_("Acronym"),
        unique=True,
    )  # requirement from business concat(name_country_regulator)
    name = models.CharField(max_length=64, verbose_name=_("Name"), unique=True)
    country = models.CharField(
        max_length=200,
        verbose_name=_("Country"),
        null=True,
        choices=list(CountryField().choices),
    )
    address = models.CharField(
        max_length=255,
        verbose_name=_("Address"),
        blank=True,
        default=None,
        null=True,
    )
    email = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        default=None,
        verbose_name=_("Email address"),
    )
    phone_number = PhoneNumberField(
        verbose_name=_("Phone number"),
        max_length=30,
        blank=True,
        default=None,
        null=True,
    )
    types = models.ManyToManyField(
        OperatorType,
        verbose_name=_("Types"),
    )
    entity_categories = models.ManyToManyField(
        "governanceplatform.EntityCategory",
        verbose_name=_("Entity categories"),
        blank=True,
    )
    sectors = models.ManyToManyField(
        Sector,
        verbose_name=_("sectors"),
        blank=True,
    )

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = _("Operator")
        verbose_name_plural = _("Operators")


# Regulator
class Regulator(TranslatableModel):
    translations = TranslatedFields(
        name=models.CharField(max_length=64, verbose_name=_("Name")),
        full_name=models.TextField(blank=True, default="", null=True, verbose_name=_("Full name")),
        description=models.TextField(blank=True, default="", null=True, verbose_name=_("Description")),
    )
    country = models.CharField(
        max_length=200,
        null=True,
        choices=list(CountryField().choices),
        verbose_name=_("Country"),
    )
    address = models.CharField(max_length=255, verbose_name=_("Address"))
    email_for_notification = models.EmailField(
        verbose_name=_("E-mail address for incident notification"),
        default=None,
        blank=True,
        null=True,
    )
    functionalities = models.ManyToManyField(
        Functionality,
        verbose_name=_("Functionalities"),
        blank=True,
        # An instance-wide functionality needs no switch per entity.
        limit_choices_to=~models.Q(type__in=INSTANCE_WIDE_FUNCTIONALITIES),
    )

    def __str__(self):
        name_translation = self.safe_translation_getter("name", any_language=True)
        return name_translation or ""

    class Meta:
        verbose_name = _("Regulator")
        verbose_name_plural = _("Regulators")


# Observer
class Observer(TranslatableModel):
    translations = TranslatedFields(
        name=models.CharField(default="", max_length=64, verbose_name=_("Name")),
        full_name=models.TextField(blank=True, default="", null=True, verbose_name=_("Full name")),
        description=models.TextField(blank=True, default="", null=True, verbose_name=_("Description")),
    )
    country = models.CharField(
        max_length=200,
        null=True,
        choices=list(CountryField().choices),
        verbose_name=_("Country"),
    )
    address = models.CharField(max_length=255, verbose_name=_("Address"))
    email_for_notification = models.EmailField(
        verbose_name=_("E-mail address for incident notification"),
        default=None,
        blank=True,
        null=True,
    )
    functionalities = models.ManyToManyField(
        Functionality,
        verbose_name=_("Functionalities"),
        blank=True,
        # An instance-wide functionality needs no switch per entity.
        limit_choices_to=~models.Q(type__in=INSTANCE_WIDE_FUNCTIONALITIES),
    )
    # connector types this observer is allowed to use; set by PlatformAdmin, acts as a filter
    allowed_connector_types = models.JSONField(default=list, blank=True, verbose_name=_("Available connectors"))

    class NotificationMode(models.TextChoices):
        DEFAULT = "default", _("Default (e-mail when no active connector)")
        DEFAULT_AND_CONNECTORS = "default_and_connectors", _("E-mail and connectors")
        CONNECTORS_ONLY = "connectors_only", _("Connectors only (never e-mail)")

    notification_mode = models.CharField(
        max_length=32,
        choices=NotificationMode.choices,
        default=NotificationMode.DEFAULT,
        verbose_name=_("Notification mode"),
    )

    def deactivate_disallowed_connectors(self):
        # connectors whose type is no longer in the allow-list are switched off
        self.connectors.exclude(connector_type__in=self.allowed_connector_types or []).update(is_active=False)

    def __str__(self):
        name_translation = self.safe_translation_getter("name", any_language=True)
        return name_translation or ""

    class Meta:
        verbose_name = _("Observer")
        verbose_name_plural = _("Observers")


class ObserverConnector(models.Model):
    observer = models.ForeignKey(
        Observer,
        on_delete=models.CASCADE,
        related_name="connectors",
        verbose_name=_("Observer"),
    )
    connector_type = models.CharField(max_length=32, choices=connector_type_choices, verbose_name=_("Type"))
    name = models.CharField(max_length=100, verbose_name=_("Name"))
    is_active = models.BooleanField(default=True, verbose_name=_("Active"))
    config = models.JSONField(default=dict, blank=True, verbose_name=_("Configuration"))
    _secret = models.CharField(
        db_column="secret",
        max_length=512,
        blank=True,
        null=True,
        verbose_name=_("Secret"),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def secret(self):
        if self._secret is None or self._secret.strip() == "":
            return ""
        try:
            cipher_suite = Fernet(CONNECTOR_SECRET_KEY)
            val = cipher_suite.decrypt(str.encode(self._secret))
            return val.decode()
        except InvalidToken, ValueError, TypeError:
            # A rotated or malformed CONNECTOR_SECRET_KEY makes every stored secret unreadable.
            # Degrade to "no secret" so the admin still renders, but say so in the logs.
            logger.exception("Unable to decrypt the secret of connector %s", self.pk)
            return ""

    @secret.setter
    def secret(self, val):
        if not val:
            self._secret = None
            return

        cipher_suite = Fernet(CONNECTOR_SECRET_KEY)

        enc_val = cipher_suite.encrypt(str.encode(val))
        self._secret = enc_val.decode()

    def get_impl(self):
        from .connectors.registry import get_connector_class

        return get_connector_class(self.connector_type)(self)

    def clean(self):
        super().clean()
        try:
            impl = self.get_impl()
        except KeyError:
            raise ValidationError({"connector_type": _("Unknown connector type")})
        # the admin add view exposes no config fields (two-step flow); the
        # configuration is validated on the change view once the type is known
        if self.pk or self.config:
            self.config = impl.validate_config(self.config or {})

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = _("Observer connector")
        verbose_name_plural = _("Observer connectors")
        constraints = [
            models.UniqueConstraint(fields=["observer", "name"], name="unique_connector_name_per_observer"),
        ]


# define an abstract class which make  the difference between operator and regulator
class User(AbstractUser, PermissionsMixin):
    username = None
    email = models.EmailField(
        verbose_name=_("Email address"),
        unique=True,
        error_messages={
            "unique": _("An account with this email address already exists."),
        },
    )
    phone_number = PhoneNumberField(
        max_length=30,
        blank=True,
        default=None,
        null=True,
        verbose_name=_("Phone number"),
    )
    companies = models.ManyToManyField(
        Company,
        through="CompanyUser",
        verbose_name=_("Operators"),
    )
    regulators = models.ManyToManyField(
        Regulator,
        through="RegulatorUser",
        verbose_name=_("Regulators"),
    )
    observers = models.ManyToManyField(
        Observer,
        through="ObserverUser",
        verbose_name=_("Observers"),
    )

    is_staff = models.BooleanField(
        verbose_name=_("Administrator"),
        default=False,
        help_text=_("Determines if the user can log in via the administration interface."),
    )

    email_verified = models.BooleanField(
        verbose_name=_("Email verified"),
        default=False,
        help_text=_("Indicates whether the user has verified their email address."),
    )

    accepted_terms = models.BooleanField(default=False)
    accepted_terms_date = models.DateTimeField(blank=True, null=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    objects = CustomUserManager()

    @admin.display(
        description=_("Companies"),
        ordering="companies__name",
    )
    def get_companies(self):
        return ", ".join([company.name for company in self.companies.all().distinct()])

    @admin.display(
        description=_("Regulator"),
        ordering="regulators__translations__name",
    )
    def get_regulators(self):
        return ", ".join([regulator.safe_translation_getter("name", any_language=True) for regulator in self.regulators.all()])

    @admin.display(
        description=_("Observer"),
        ordering="observers__translations__name",
    )
    def get_observers(self):
        return ", ".join([observer.safe_translation_getter("name", any_language=True) for observer in self.observers.all()])

    @admin.display(
        description=_("Roles"),
        ordering="groups__name",
    )
    def get_permissions_groups(self):
        return ", ".join([group.name for group in self.groups.all()])

    def save(self, *args, **kwargs):
        self.email = self.email.lower()
        super().save(*args, **kwargs)

    def in_group(self, group_name: str) -> bool:
        """Scan the prefetched group set rather than filtering, so callers that already
        prefetched groups do not pay one query per role check."""
        return any(group.name == group_name for group in self.groups.all())

    def is_regulator(self) -> bool:
        return self.in_group("RegulatorAdmin") or self.in_group("RegulatorUser")

    def is_operator(self) -> bool:
        return self.in_group("OperatorAdmin") or self.in_group("OperatorUser")

    def is_observer(self) -> bool:
        return self.in_group("ObserverAdmin") or self.in_group("ObserverUser")

    def get_sectors(self):
        sectors = Sector.objects.none()
        if self.in_group("RegulatorUser"):
            ru = RegulatorUser.objects.filter(user=self).first()
            sectors = ru.sectors
        elif self.in_group("RegulatorAdmin"):
            sectors = Sector.objects.all()
        return sectors

    def get_sector_companies(self) -> QuerySet[Company]:
        """The operators in at least one of the user's sectors: those a regulator user handles (#944)."""
        return Company.objects.filter(sectors__in=self.get_sectors().all()).distinct()

    def get_module_permissions(self, roles: list[Group] | None = None) -> list[str]:
        """A module must be active and the user's role enabled on it; regulators then also need it
        enabled on their regulator, unless it is switched for the whole instance. Operators have
        no entity switch.

        ``roles`` overrides the user's groups, for an API key acting with its company's role."""
        # Listing the groups reuses the prefetch done at authentication instead of a subquery
        roles = list(self.groups.all()) if roles is None else roles
        functionalities = Functionality.objects.filter(is_active=True, roles__in=roles)
        if self.is_regulator():
            functionalities = functionalities.filter(
                models.Q(type__in=INSTANCE_WIDE_FUNCTIONALITIES) | models.Q(regulator__in=self.regulators.all())
            )
        return list(functionalities.values_list("type", flat=True).distinct())

    def get_api_modules(self, roles: list[Group] | None = None) -> set[str]:
        """The modules this user may read through the API: granted to their role, and reachable on the web."""
        roles = list(self.groups.all()) if roles is None else roles
        if not roles:
            return set()
        role_names = {group.name for group in roles}
        granted = set(APIModuleAccess.objects.filter(roles__in=roles).values_list("module", flat=True))
        # The API skips RestrictViewsMiddleware, so it re-checks eligibility in case a grant bypassed the admin form.
        eligible = {module for module in granted if role_names & set(API_ELIGIBLE_ROLES.get(module, []))}
        return eligible & set(self.get_module_permissions(roles))

    class Meta:
        verbose_name_plural = _("Users")
        verbose_name = _("User")
        permissions = (
            ("import_user", "Can import user"),
            ("export_user", "Can export user"),
        )


# Password User History
class PasswordUserHistory(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    hashed_password = models.CharField(max_length=128)
    timestamp = models.DateTimeField(auto_now_add=True)


class CompanyUser(models.Model):
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        verbose_name=_("Operator"),
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        verbose_name=_("User"),
    )
    is_company_administrator = models.BooleanField(default=False, verbose_name=_("Is administrator"))

    approved = models.BooleanField(default=False, verbose_name=_("Approved"))

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "company"], name="unique_CompanyUser"),
        ]
        verbose_name = _("Company User")
        verbose_name_plural = _("Company Users")

    def __str__(self):
        return self.user.get_full_name() or self.user.email

    def clean(self):
        is_incident_user = self.user.groups.filter(name="IncidentUser").exists()
        # manage the case of the creation of the company pk is none
        if self.company.pk is not None:
            has_admin = self.company.companyuser_set.filter(is_company_administrator=True).exists()
        else:
            has_admin = False

        if is_incident_user and self.is_company_administrator and not self.approved:
            raise ValidationError(_("Incident users can only become administrator after being approved."))

        if not has_admin and not self.is_company_administrator:
            raise ValidationError(_("The first user of an operator must be an administrator."))


# link between the admin regulator users and the regulators.
class RegulatorUser(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        verbose_name=_("User"),
    )
    regulator = models.ForeignKey(
        Regulator,
        on_delete=models.CASCADE,
        verbose_name=_("Regulator"),
    )
    is_regulator_administrator = models.BooleanField(default=False, verbose_name=_("Is administrator"))
    can_export_incidents = models.BooleanField(default=False, verbose_name=_("Can export incidents"))
    can_export_security_objectives = models.BooleanField(default=False, verbose_name=_("Can export security objectives"))
    sectors = models.ManyToManyField(Sector, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "regulator"], name="unique_RegulatorUser"),
        ]
        verbose_name = _("Regulator user")
        verbose_name_plural = _("Regulator users")

    def __str__(self):
        return self.user.get_full_name() or self.user.email

    def get_inline_summary(self) -> str:
        """Shown in the title of a collapsed admin card, so the role stays visible closed."""
        if self.is_regulator_administrator:
            return gettext("Administrator")
        # len() of all() rather than count(): the admin prefetches the sectors.
        count = len(self.sectors.all())
        return ngettext("%(count)d sector", "%(count)d sectors", count) % {"count": count}


# link between the admin observer users and the observer entity.
class ObserverUser(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        verbose_name=_("User"),
    )
    observer = models.ForeignKey(
        Observer,
        on_delete=models.CASCADE,
        verbose_name=_("Observer"),
    )
    is_observer_administrator = models.BooleanField(default=False, verbose_name=_("Is administrator"))
    can_export_incidents = models.BooleanField(default=False, verbose_name=_("Can export incidents"))

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "observer"], name="unique_ObserverUser"),
        ]
        verbose_name = _("Observer user")
        verbose_name_plural = _("Observer users")

    def __str__(self):
        return self.user.get_full_name() or self.user.email


# Different regulation like NIS etc.
class Regulation(TranslatableModel):
    translations = TranslatedFields(
        label=models.CharField(
            max_length=255,
            verbose_name=_("Label"),
        )
    )
    regulators = models.ManyToManyField(
        Regulator,
        default=None,
        blank=True,
        verbose_name=_("Regulators"),
    )

    @admin.display(description=_("Regulators"))
    def get_regulators(self):
        return [regulator.safe_translation_getter("name", any_language=True) for regulator in self.regulators.all()]

    def __str__(self):
        label_translation = self.safe_translation_getter("label", any_language=True)
        return label_translation or ""

    class Meta:
        verbose_name_plural = _("Regulations")
        verbose_name = _("Regulation")


# To categorize the operator, used for the observers to see or not the incident
class EntityCategory(TranslatableModel):
    translations = TranslatedFields(
        label=models.CharField(
            max_length=255,
            verbose_name=_("Label"),
        )
    )
    code = models.CharField(
        max_length=255,
        verbose_name=_("Code"),
    )

    def __str__(self):
        label_translation = self.safe_translation_getter("label", any_language=True)
        return label_translation or ""

    def get_safe_translation(self):
        return str(self)

    class Meta:
        verbose_name_plural = _("Entity categories")
        verbose_name = _("Entity category")


# link between the observers and the regulation
class ObserverRegulation(models.Model):
    regulation = models.ForeignKey(
        Regulation,
        on_delete=models.CASCADE,
        verbose_name=_("Legal basis"),
    )

    sectors = models.ManyToManyField(Sector, blank=True, verbose_name=_("Sectors"))
    observer = models.ForeignKey(
        Observer,
        on_delete=models.CASCADE,
        verbose_name=_("Observer"),
    )
    incident_rule = models.JSONField(
        verbose_name=_("Incident rules"),
        null=True,
        blank=True,
        default=dict,
    )

    def save(self, *args, **kwargs):
        if self.incident_rule is None or self.incident_rule == "":
            self.incident_rule = {}
        super().save(*args, **kwargs)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["regulation", "observer"], name="unique_Observerregulation"),
        ]
        verbose_name = _("Observer regulation")
        verbose_name_plural = _("Observer regulations")

    def __str__(self):
        return str(self.regulation)

    def get_inline_summary(self) -> str:
        """Shown in the title of a collapsed admin card: what the observer receives, as
        incidents.access_control.get_observer_incidents reads it."""
        # len() of all() rather than count(): the admin prefetches the sectors.
        sector_count = len(self.sectors.all())
        rule_count = len((self.incident_rule or {}).get("conditions", []))
        sectors = (
            ngettext("%(count)d sector", "%(count)d sectors", sector_count) % {"count": sector_count}
            if sector_count
            else gettext("All sectors")
        )
        rules = (
            ngettext("%(count)d rule", "%(count)d rules", rule_count) % {"count": rule_count} if rule_count else gettext("All incidents")
        )
        return f"{sectors} · {rules}"


# class to record the script logs
class ScriptLogEntry(models.Model):
    action_time = models.DateTimeField(auto_now=True, verbose_name=_("Timestamp"))
    action_flag = models.PositiveSmallIntegerField(verbose_name=_("Activity"))
    object_id = models.TextField(null=True, blank=True, verbose_name=_("Object id"))
    object_repr = models.CharField(max_length=200, verbose_name=_("Object representation"))
    additional_info = models.TextField(null=True, blank=True, verbose_name=_("Additional information"))

    class Meta:
        verbose_name = _("Script execution logs")
        verbose_name_plural = _("Script execution logs")

    def __str__(self):
        return f"{self.action()} - {self.object_repr}"

    # Define a method to return human-readable action names
    def action(self):
        return ACTION_FLAG_CHOICES.get(self.action_flag, "Unknown")


class UserSession(AbstractBaseSession):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="sessions",
        db_index=True,
    )

    @classmethod
    def get_session_store_class(cls):
        return importlib.import_module("governanceplatform.sessions").SessionStore

    class Meta:
        verbose_name = _("User session")
        verbose_name_plural = _("User sessions")


class APIKey(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="api_keys")
    name = models.CharField(max_length=100)
    prefix = models.CharField(max_length=14, editable=False)
    digest = models.CharField(max_length=64, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    # An operator key reads only this company's records, like the web shows only the company in use.
    company = models.ForeignKey(Company, on_delete=models.CASCADE, null=True, blank=True, related_name="api_keys")

    @classmethod
    @sensitive_variables("token")
    def issue(cls, *, user: User, name: str, expires_at: datetime, company: Company | None = None) -> tuple[APIKey, str]:
        if expires_at <= timezone.now():
            raise ValidationError(_("The expiry must be in the future."))
        # 256 random bits make a fast, unsalted digest safe; no recoverable key is stored.
        token = "serima_" + secrets.token_urlsafe(32)
        key = cls.objects.create(
            user=user,
            name=name,
            prefix=token[:14],
            digest=hashlib.sha256(token.encode()).hexdigest(),
            expires_at=expires_at,
            company=company,
        )
        return key, token

    @cached_property
    def roles(self) -> list[Group]:
        """The roles the key acts with. An operator key takes the user's role in its company, not the group
        left by the company last selected on the web; it has none once that membership is no longer approved."""
        if self.company_id is None:
            return [] if self.user.is_operator() else list(self.user.groups.all())
        membership = self.user.companyuser_set.filter(company_id=self.company_id, approved=True).first()
        if membership is None:
            return []
        return list(Group.objects.filter(name="OperatorAdmin" if membership.is_company_administrator else "OperatorUser"))

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None and self.expires_at > timezone.now()


class UserPreference(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="preferences",
    )
    # "<page>.<aspect>", one row per aspect so the list view (filters, sort) and the
    # preferences endpoint (columns, legend) never overwrite each other's values.
    key = models.CharField(max_length=64)
    value = models.JSONField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("User preference")
        verbose_name_plural = _("User preferences")
        constraints = [
            models.UniqueConstraint(fields=["user", "key"], name="unique_user_preference_key"),
        ]

    def __str__(self):
        return f"{self.user} - {self.key}"
