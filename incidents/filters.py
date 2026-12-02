import django_filters
from django import forms
from django.db.models import Q
from django.db.models.fields import BLANK_CHOICE_DASH
from django.utils.translation import gettext_lazy as _

from governanceplatform.helpers import get_sectors_grouped
from governanceplatform.models import Sector

from .forms import DropdownCheckboxSelectMultiple
from .models import Incident, SectorRegulation


# define specific query to get the regulation
def sector_regulation(request):
    return SectorRegulation.objects.distinct()


class IncidentFilter(django_filters.FilterSet):
    incident_id = django_filters.CharFilter(method="filter_reference")
    affected_sectors = django_filters.MultipleChoiceFilter(widget=DropdownCheckboxSelectMultiple(), label=_("Sectors"))
    # Declared rather than generated from Meta.fields: the generated one offers "Unknown" for no filter,
    # where the other fields of the pop-up offer the usual blank choice.
    is_significative_impact = django_filters.BooleanFilter(
        widget=forms.Select(choices=[*BLANK_CHOICE_DASH, ("true", _("Yes")), ("false", _("No"))]),
        label=_("Significant impact"),
    )
    sector_regulation = django_filters.ModelChoiceFilter(queryset=sector_regulation)
    operator_assignment = django_filters.ChoiceFilter(
        choices=[("assigned", _("Assigned to an operator")), ("unassigned", _("Not assigned to any operator"))],
        empty_label=_("All incidents"),
        method="filter_operator_assignment",
        label=_("Operator assignment"),
    )

    search = django_filters.CharFilter(method="filter_search", label=_("Search"))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        grouped_choices = get_sectors_grouped(Sector.objects.all())
        self.filters["affected_sectors"].field.choices = grouped_choices

    class Meta:
        model = Incident
        fields = [
            "incident_id",
            "incident_status",
            "is_significative_impact",
            "affected_sectors",
            "sector_regulation",
        ]

    def filter_operator_assignment(self, queryset, name, value):
        if value == "assigned":
            return queryset.filter(company__isnull=False)
        return queryset.filter(is_awaiting_assignment=True)

    def filter_reference(self, queryset, name, value):
        return queryset.filter(incident_id__icontains=value)

    def filter_search(self, queryset, name, value):
        return queryset.filter(
            Q(incident_id__icontains=value)
            | Q(contact_firstname__icontains=value)
            | Q(contact_lastname__icontains=value)
            | Q(technical_firstname__icontains=value)
            | Q(technical_lastname__icontains=value)
            | Q(company_name__icontains=value)
            | Q(company__identifier__icontains=value)
            | Q(company__name__icontains=value)
            | Q(regulator__translations__name__icontains=value)
            | Q(regulator__translations__full_name__icontains=value)
            | Q(sector_regulation__regulation__translations__label__icontains=value)
            | Q(affected_sectors__translations__name__icontains=value)
        ).distinct()
