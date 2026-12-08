from typing import TYPE_CHECKING

import django_filters
from django import forms
from django.db.models import OuterRef, Q, QuerySet, Subquery
from django.utils.translation import gettext_lazy as _

from governanceplatform.models import Company, Sector
from incidents.forms import DropdownCheckboxSelectMultiple

from .models import ProcedureTemplate, ProcedureTemplateAnswer

if TYPE_CHECKING:
    import datetime as dt

SUBMISSION_COMPARISONS = (("before", _("Before")), ("after", _("After")))


class ProcedureAnswerFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(method="filter_search", label=_("Search"))
    regulation = django_filters.ChoiceFilter(method="filter_regulation", label=_("Regulation"), empty_label=_("All regulations"))
    submission_comparison = django_filters.ChoiceFilter(
        choices=SUBMISSION_COMPARISONS, method="filter_submission_comparison", label=_("Submission date comparison"), empty_label=None
    )
    submission_date = django_filters.DateFilter(
        method="filter_submission_date", label=_("Last submission date"), widget=forms.DateInput(attrs={"type": "date"})
    )
    status = django_filters.MultipleChoiceFilter(
        choices=ProcedureTemplateAnswer.Status.choices, widget=DropdownCheckboxSelectMultiple(), label=_("Status")
    )
    sector = django_filters.ChoiceFilter(field_name="procedure_template__sectors__acronym", label=_("Sector"), empty_label=_("All sectors"))
    regulator = django_filters.ChoiceFilter(method="filter_regulator", label=_("Regulator"), empty_label=_("All regulators"))

    class Meta:
        model = ProcedureTemplateAnswer
        fields: list[str] = []

    def __init__(
        self,
        *args,
        scoped_answers: QuerySet[ProcedureTemplateAnswer],
        applicant: bool,
        company: Company | None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.scoped_answers = scoped_answers
        self.applicant = applicant
        templates = (
            ProcedureTemplate.objects.filter(procedure_answers__in=self.queryset)
            .select_related("regulation", "regulator")
            .prefetch_related("regulation__translations", "regulator__translations")
            .order_by("reference")
            .distinct()
        )
        regulations: dict[int, tuple[str, str]] = {}
        regulators: dict[int, tuple[str, str]] = {}
        # A template UUID stands for each option so filter links don't expose regulator or regulation database IDs.
        for template in templates:
            regulations.setdefault(template.regulation_id, (str(template.reference), str(template.regulation)))
            regulators.setdefault(template.regulator_id, (str(template.reference), str(template.regulator)))
        self.regulation_ids = {reference: pk for pk, (reference, _label) in regulations.items()}
        self.regulator_ids = {reference: pk for pk, (reference, _label) in regulators.items()}
        self.filters["regulation"].extra["choices"] = sorted(regulations.values(), key=lambda option: option[1].casefold())
        self.filters["regulator"].extra["choices"] = sorted(regulators.values(), key=lambda option: option[1].casefold())

        sectors = company.sectors.all() if company else Sector.objects.filter(proceduretemplate__in=templates).distinct()
        self.filters["sector"].extra["choices"] = sorted(
            ((sector.acronym, str(sector)) for sector in sectors.prefetch_related("translations")), key=lambda option: option[1].casefold()
        )

    def filter_search(self, queryset: QuerySet, name: str, value: str) -> QuerySet:
        matches = (
            Q(procedure_template__translations__name__icontains=value)
            | Q(procedure_template__regulation__translations__label__icontains=value)
            | Q(procedure_template__regulator__translations__name__icontains=value)
            | Q(reference__icontains=value)
        )
        if not self.applicant:
            matches |= Q(company__name__icontains=value) | Q(company_name__icontains=value)
        return queryset.filter(matches).distinct()

    def filter_regulation(self, queryset: QuerySet, name: str, value: str) -> QuerySet:
        return queryset.filter(procedure_template__regulation_id=self.regulation_ids[value])

    def filter_regulator(self, queryset: QuerySet, name: str, value: str) -> QuerySet:
        return queryset.filter(procedure_template__regulator_id=self.regulator_ids[value])

    def filter_submission_comparison(self, queryset: QuerySet, name: str, value: str) -> QuerySet:
        # Only qualifies submission_date, which applies it.
        return queryset

    def filter_submission_date(self, queryset: QuerySet, name: str, value: dt.date) -> QuerySet:
        # The current version can be a draft even when an earlier version was submitted for this regulation.
        latest_submission = (
            self.scoped_answers.filter(
                reference_group=OuterRef("reference_group"),
                procedure_template__regulation_id=OuterRef("procedure_template__regulation_id"),
                submission_date__isnull=False,
            )
            .order_by("-submission_date")
            .values("submission_date")[:1]
        )
        after = self.form.cleaned_data.get("submission_comparison") == "after"
        lookup = "last_submission__date__gt" if after else "last_submission__date__lt"
        return queryset.alias(last_submission=Subquery(latest_submission)).filter(**{lookup: value})
