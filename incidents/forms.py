import json
from datetime import datetime
from types import SimpleNamespace
from typing import cast

import pytz
from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q, QuerySet
from django.forms.widgets import ChoiceWidget
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from django_countries import countries
from parler.widgets import SortedCheckboxSelectMultiple
from unfold.widgets import UnfoldAdminSelectWidget

from governanceplatform.forms import FreeTextField
from governanceplatform.helpers import (
    get_active_company_from_session,
    is_user_regulator,
)
from governanceplatform.models import Company, Regulation, Regulator, Sector, Service
from governanceplatform.settings import TIME_ZONE

from .globals import CONDITIONAL_QUESTION_TYPES, INCIDENT_EXPORT_MODES, REGIONAL_AREA
from .helpers import get_workflow_categories
from .models import (
    Answer,
    ConditionalQuestionOption,
    ConditionalQuestionOptionsHistory,
    Impact,
    Incident,
    IncidentWorkflow,
    PredefinedAnswer,
    QuestionOptions,
    QuestionOptionsHistory,
    ReportTimeline,
    SectorRegulation,
    Workflow,
)
from .widgets import TempusDominusV6Widget


# TO DO: change the templates to custom one
class ServicesListCheckboxSelectMultiple(ChoiceWidget):
    allow_multiple_selected = True
    input_type = "checkbox"
    template_name = "django/forms/widgets/service_checkbox_select.html"
    option_template_name = "django/forms/widgets/service_checkbox_option.html"
    add_id_index = False
    checked_attribute = {"checked": True}
    option_inherits_attrs = True
    initial_data = None

    def __init__(self, *args, **kwargs):
        if "initial" in kwargs:
            self.initial_data = kwargs.pop("initial")
        super().__init__(*args, **kwargs)

    def create_option(self, *args, **kwargs):
        # The modified-answer markers belong on the container, which the template renders;
        # the option template already sets its own class.
        option = super().create_option(*args, **kwargs)
        option["attrs"].pop("class", None)
        option["attrs"].pop("data-previous-choices", None)
        return option

    def optgroups(self, name, value, attrs=None):
        """Return a list of optgroups for this widget."""
        groups = []
        has_selected = False

        for index, (option_value, option_label) in enumerate(self.choices):
            cleaned_value = option_value or ""
            subgroup = []
            if isinstance(option_label, (list, tuple)):
                group_name = cleaned_value
                subindex = 0
                choices = option_label
            else:
                group_name = None
                subindex = None
                choices = [(cleaned_value, option_label)]
            groups.append((group_name, subgroup, index))

            for subvalue, sublabel in choices:
                selected = (not has_selected or self.allow_multiple_selected) and str(subvalue) in value
                has_selected |= selected
                # manage default value
                if self.initial_data is not None:
                    if subvalue in self.initial_data:
                        selected = True

                subgroup.append(
                    self.create_option(
                        name,
                        subvalue,
                        sublabel,
                        selected,
                        index,
                        subindex=subindex,
                        attrs=attrs,
                    )
                )

                if subindex is not None:
                    subindex += 1
        return groups


class DropdownCheckboxSelectMultiple(ChoiceWidget):
    """A multiple select the multiselect plugin turns into a dropdown of checkboxes.

    The select is identified by the field name rather than by Django's id_<name>, which the
    scripts selecting it rely on, so the label has to point to that name to describe it.
    """

    allow_multiple_selected = True
    input_type = "select"
    template_name = "django/forms/widgets/dropdown_checkbox_select.html"
    option_template_name = "django/forms/widgets/dropdown_checkbox_option.html"

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["widget"]["attrs"]["id"] = name
        return context

    def id_for_label(self, id_, index=None):
        # Django builds the id as id_<html name>, and the select carries the html name.
        return id_.removeprefix("id_") if id_ else id_


class ConditionalChoiceWidgetMixin:
    """Mixin for choice widgets (radio/checkbox) that marks every answer opening a conditional
    question with a ``data-next-question-id`` attribute naming the question it opens, which is what
    ``syncConditionals()`` reads to fold that question in and out.

    Pass ``conditional_map`` as a dict
    ``{predefined_answer_id: next_question_options_id}`` when
    instantiating the widget.

    The mark belongs on the answer input rather than on the wrapping element because
    django-bootstrap5 renders every ``CheckboxSelectMultiple`` with a template of its own, which
    emits the id and the class of the widget and drops every other attribute it carries.
    """

    def __init__(self, *args, **kwargs):
        conditional_map = kwargs.pop("conditional_map", None) or {}
        self.conditional_map = {str(predefined_answer_id): next_id for predefined_answer_id, next_id in conditional_map.items()}
        super().__init__(*args, **kwargs)

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        next_question_options_id = self.conditional_map.get(str(value))
        if next_question_options_id is not None:
            option["attrs"]["data-next-question-id"] = next_question_options_id
        return option


class ConditionalCheckboxSelectMultiple(ConditionalChoiceWidgetMixin, forms.CheckboxSelectMultiple):
    """CheckboxSelectMultiple rendered from a template held in this project."""

    template_name = "django/forms/widgets/conditional_checkbox_select.html"

    def render(self, name, value, attrs=None, renderer=None):
        # the renderer of django-bootstrap5 overwrites template_name before the widget is rendered
        self.template_name = ConditionalCheckboxSelectMultiple.template_name
        return super().render(name, value, attrs, renderer)


class OtherCheckboxSelectMultiple(ConditionalChoiceWidgetMixin, ChoiceWidget):
    allow_multiple_selected = True
    input_type = "checkbox"
    template_name = "django/forms/widgets/other_checkbox_select.html"
    option_template_name = "django/forms/widgets/other_checkbox_option.html"

    def __init__(self, *args, **kwargs):
        if "input_type" in kwargs:
            self.input_type = kwargs.pop("input_type")
        super().__init__(*args, **kwargs)

    # this is the standard optgroups function, just add a hook to add new input
    # and modify the CSS class
    def optgroups(self, name, value, attrs=None):
        """Return a list of optgroups for this widget."""
        groups = []
        has_selected = False

        for index, (option_value, option_label) in enumerate(self.choices):
            cleaned_value = option_value or ""
            subgroup = []
            if isinstance(option_label, (list, tuple)):
                group_name = cleaned_value
                subindex = 0
                choices = option_label
            else:
                group_name = None
                subindex = None
                choices = [(cleaned_value, option_label)]
            groups.append((group_name, subgroup, index))

            for subvalue, sublabel in choices:
                selected = (not has_selected or self.allow_multiple_selected) and str(subvalue) in value
                has_selected |= selected

                subgroup.append(
                    self.create_option(
                        name,
                        subvalue,
                        sublabel,
                        selected,
                        index,
                        subindex=subindex,
                        attrs=attrs,
                    )
                )

                if subindex is not None:
                    subindex += 1
        return groups


def get_previous_answer_display(previous_answer, question_type: str) -> str:
    """Human-readable rendering of a previous free-text/coded Answer, shown in
    the "View previous version" modal. Choice questions (MULTI/MT/SO/ST) carry
    their previous selection as structured data instead (data-previous-choices)."""
    if previous_answer is None:
        return ""
    if question_type == "RL":
        regions = dict(REGIONAL_AREA)
        return " - ".join(str(regions.get(code, code)) for code in filter(None, str(previous_answer).split(",")))
    if question_type == "CL":
        countries_dict = dict(countries)
        return " - ".join(str(countries_dict.get(code, code)) for code in filter(None, str(previous_answer).split(",")))
    return str(previous_answer)


def build_previous_answer_node(question_option, incident_workflow, include_question_label=False, include_conditionals=True):
    """Build the previous answer of a question for the "View previous version"
    modal. Conditional child questions the previous answer had triggered are
    nested one level deep"""
    question = question_option.question
    question_type = question.question_type
    previous_answer = (
        Answer.objects.filter(
            question_options__question=question,
            incident_workflow__incident=incident_workflow.incident,
            incident_workflow__timestamp__lt=incident_workflow.timestamp,
        )
        .order_by("-timestamp")
        .first()
    )

    node = {}
    if include_question_label:
        node["question"] = str(question.label)
        node["field_id"] = "__question__" + str(question_option.id)

    if question_type in ["MULTI", "MT", "SO", "ST"]:
        previous_ids = set(previous_answer.predefined_answers.values_list("id", flat=True)) if previous_answer else set()
        conditional_next = {}
        if include_conditionals:
            conditional_next = {
                trigger.predefined_answer_id: trigger.next_question_options_id
                for trigger in ConditionalQuestionOption.objects.filter(question_options_id=question_option.id, deleted_at__isnull=True)
            }
        options = []
        for choice in question.predefinedanswer_set.all().order_by("position"):
            option = {"label": str(choice), "checked": choice.id in previous_ids}
            next_question_options_id = conditional_next.get(choice.id)
            if next_question_options_id and choice.id in previous_ids:
                child = QuestionOptions.objects.filter(id=next_question_options_id).first()
                if child is not None:
                    option["conditional"] = build_previous_answer_node(
                        child, incident_workflow, include_question_label=True, include_conditionals=False
                    )
            options.append(option)
        node["kind"] = "choice"
        node["type"] = "checkbox" if question_type in ["MULTI", "MT"] else "radio"
        node["options"] = options
        if question_type in ["ST", "MT"]:
            node["details"] = {"label": str(_("Add details")), "value": str(previous_answer) if previous_answer else ""}
    else:
        node["kind"] = "text"
        node["value"] = get_previous_answer_display(previous_answer, question_type)

    return node


def never_use_required_attribute(initial: object) -> bool:
    """Widget hook for conditional questions.

    Their wrapper is rendered with ``d-none`` until a trigger answer is selected, and a browser
    refuses to submit a form holding a hidden control marked with the HTML5 ``required``
    attribute, without reporting anything since that field cannot be focused. The mandatory flag
    of a conditional question is enforced in ``QuestionForm.clean()`` instead.
    """
    return False


# create a form for each category and add fields which represent questions
class QuestionForm(forms.Form):
    suffix_freetext = "_freetext_answer"

    # for dynamicly add question to forms
    def create_question(
        self,
        question_option,
        incident_workflow=None,
        incident=None,
        is_new_incident_workflow=False,
    ):
        initial_data = None
        field_name = "__question__" + str(question_option.id)
        question = question_option.question
        question_type = question_option.question.question_type
        last_historic_changes = QuestionOptionsHistory.objects.none()
        if is_new_incident_workflow:
            last_historic_changes = QuestionOptionsHistory.objects.filter(questionoptions__id=question_option.id).order_by("-timestamp")
        answer_queryset = Answer.objects.filter(
            question_options__question=question,
            incident_workflow=(incident.get_latest_incident_workflow() if incident else incident_workflow),
        ).order_by("-timestamp")
        previous_answer = None
        answer_modified = False

        if incident_workflow:
            previous_answer = (
                Answer.objects.filter(
                    question_options__question=question,
                    incident_workflow__incident=incident_workflow.incident,
                    incident_workflow__timestamp__lt=incident_workflow.timestamp,
                )
                .order_by("-timestamp")
                .first()
            )

        if question_type in ["MULTI", "MT", "SO", "ST"]:
            if answer_queryset.exists():
                initial_predefined_answers = list(
                    answer_queryset.exclude(predefined_answers__isnull=True).values_list("predefined_answers", flat=True)
                )
                if last_historic_changes.exists():
                    last_historic = last_historic_changes.first()
                    if last_historic.timestamp > answer_queryset.first().timestamp and last_historic.question != question_option.question:
                        initial_predefined_answers = []

                answer_modified = (
                    set(initial_predefined_answers) != set(previous_answer.predefined_answers.all().values_list("id", flat=True))
                    if previous_answer
                    else False
                )
                initial_data = initial_predefined_answers

            choices = [(choice.id, choice) for choice in question.predefinedanswer_set.all().order_by("position")]
            form_attrs = {
                "title": question.tooltip,
                "data-bs-toggle": "tooltip",
            }

            # build a mapping {predefined_answer_id: next_question_options_id}
            # for any conditional jumps configured on this question_option
            conditional_map = {}

            all_triggers = (
                question_option.conditional_triggers.all()
                if hasattr(question_option, "conditional_triggers")
                else ConditionalQuestionOption.objects.filter(question_options_id=question_option.id)
            )
            historic_triggers = ConditionalQuestionOptionsHistory.objects.filter(question_options_id=question_option.id)
            if not all_triggers.exists() and not historic_triggers.exists():
                conditional_map = None
            else:
                current_triggers = all_triggers.filter(deleted_at__isnull=True).select_related("next_question_options")
                deleted_triggers = all_triggers.filter(deleted_at__isnull=False).select_related("next_question_options")
                if current_triggers.exists():
                    conditional_map.update(
                        {
                            c.predefined_answer_id: c.next_question_options_id
                            for c in current_triggers
                            if c.next_question_options.is_conditional
                        }
                    )

                if answer_queryset.first() and not is_new_incident_workflow:
                    if deleted_triggers.exists():
                        conditional_map.update(
                            {
                                c.predefined_answer_id: c.next_question_options_id
                                for c in deleted_triggers
                                if c.deleted_at > answer_queryset.first().timestamp
                            }
                        )
                    if historic_triggers.exists():
                        conditional_map.update(
                            {
                                c.predefined_answer_id: c.next_question_options_id
                                for c in historic_triggers
                                if c.timestamp > answer_queryset.first().timestamp
                            }
                        )

            for predefined_answer_id, next_question_options_id in (conditional_map or {}).items():
                self.conditional_triggers.setdefault("__question__" + str(next_question_options_id), []).append(
                    (field_name, predefined_answer_id)
                )

            if question_type not in ["MULTI", "MT"]:
                form_attrs["class"] = "form-check-input"

            # ST/MT questions add a free-text "Add details" field; compute its
            # previous value and whether it changed, so the modal can show both
            # the choice selection and the details regardless of which changed.
            details_value = None
            details_modified = False
            if question_type in ["ST", "MT"] and answer_queryset.exists():
                details_answer = answer_queryset.first()
                if last_historic_changes.exists():
                    last_historic = last_historic_changes.first()
                    if last_historic.timestamp > details_answer.timestamp and last_historic.question != question_option.question:
                        details_answer = ""
                details_modified = str(details_answer) != str(previous_answer) if previous_answer else False
                details_value = str(details_answer) if str(details_answer) != "" else None

            if answer_modified:
                form_attrs["class"] = form_attrs.get("class", "") + " answer-modified"

            if (answer_modified or details_modified) and previous_answer is not None:
                form_attrs["data-previous-choices"] = json.dumps(build_previous_answer_node(question_option, incident_workflow))

            self.fields[field_name] = forms.MultipleChoiceField(
                required=question_option.is_mandatory,
                choices=choices,
                widget=(
                    ConditionalCheckboxSelectMultiple(attrs=form_attrs, conditional_map=conditional_map)
                    if question_type in ["MULTI", "MT"]
                    else OtherCheckboxSelectMultiple(input_type="radio", attrs=form_attrs, conditional_map=conditional_map)
                ),
                label=question.label,
                initial=initial_data,
            )

            if question_type in ["ST", "MT"]:
                self.fields[field_name + self.suffix_freetext] = FreeTextField(
                    required=False,
                    widget=forms.Textarea(
                        attrs={
                            "rows": 3,
                            "title": question.tooltip,
                            "data-bs-toggle": "tooltip",
                            "class": "st-mt-answer-modified " if details_modified else "",
                        }
                    ),
                    initial=str(details_value or ""),
                    label=_("Add details"),
                )
        elif question_type == "DATE":
            if answer_queryset.exists():
                answer = answer_queryset.first()
                if last_historic_changes.exists():
                    last_historic = last_historic_changes.first()
                    if last_historic.timestamp > answer.timestamp and last_historic.question != question_option.question:
                        answer = ""
                answer_modified = str(answer) != str(previous_answer) if previous_answer else False
                initial_data = datetime.strptime(str(answer), "%Y-%m-%d %H:%M") if str(answer) != "" else None

            self.fields[field_name] = forms.DateTimeField(
                widget=TempusDominusV6Widget(
                    max_date=datetime.today(),
                    attrs={
                        "title": question.tooltip,
                        "data-bs-toggle": "tooltip",
                        "append": "fa fa-calendar",
                        "icon_toggle": True,
                        "class": "answer-modified" if answer_modified else "",
                        "data-previous-answer": str(previous_answer) if answer_modified else "",
                    },
                ),
                required=question_option.is_mandatory,
                initial=initial_data,
                help_text=_("Date format yyyy-mm-dd hh:mm"),
            )
            self.fields[field_name].label = question.label
        elif question_type == "FREETEXT":
            if answer_queryset.exists():
                answer = answer_queryset.first()
                if last_historic_changes.exists():
                    last_historic = last_historic_changes.first()
                    if last_historic.timestamp > answer.timestamp and last_historic.question != question_option.question:
                        answer = ""
                answer_modified = str(answer) != str(previous_answer) if previous_answer else False
                initial_data = str(answer) if str(answer) != "" else None

            classes = "empty_field " if not initial_data else ""
            classes += "answer-modified " if answer_modified else ""

            self.fields[field_name] = FreeTextField(
                required=question_option.is_mandatory,
                widget=forms.Textarea(
                    attrs={
                        "rows": 3,
                        "title": question.tooltip,
                        "data-bs-toggle": "tooltip",
                        "class": classes,
                        "data-previous-answer": str(previous_answer) if answer_modified else "",
                    }
                ),
                initial=str(initial_data or ""),
                label=question.label,
            )
        elif question_type in ["CL", "RL"]:
            if answer_queryset.exists():
                answer = answer_queryset.first()
                if last_historic_changes.exists():
                    last_historic = last_historic_changes.first()
                    if last_historic.timestamp > answer.timestamp and last_historic.question != question_option.question:
                        answer = ""
                answer_modified = str(answer) != str(previous_answer) if previous_answer else False
                initial_data = list(filter(None, str(answer).split(",")))

            self.fields[field_name] = forms.MultipleChoiceField(
                required=question_option.is_mandatory,
                choices=countries if question_type == "CL" else REGIONAL_AREA,
                widget=DropdownCheckboxSelectMultiple(
                    attrs={
                        "class": "answer-modified",
                        "data-previous-answer": get_previous_answer_display(previous_answer, question_type),
                    }
                    if answer_modified
                    else None
                ),
                label=question.label,
                initial=initial_data or [],
            )

        # Conditional Questions
        self.fields[field_name].is_conditional = question_option.is_conditional
        if question_option.is_conditional:
            self.fields[field_name].widget.use_required_attribute = never_use_required_attribute

        # The "Add details" field of an ST/MT question is displayed and dropped with the question it
        # belongs to, so it carries the flag the template reads to fold that question away.
        details_field = self.fields.get(field_name + self.suffix_freetext)
        if details_field is not None:
            details_field.is_conditional = question_option.is_conditional

    def clean(self):
        cleaned_data = super().clean()

        # this loop checks if there is a freetext answer value for a MT/ST question
        for field_name in list(cleaned_data.keys()):
            if self.suffix_freetext in field_name:
                main_question_field = field_name.removesuffix(self.suffix_freetext)
                freetext_value = cleaned_data.get(field_name)
                main_value = cleaned_data.get(main_question_field)

                if freetext_value and main_value in (None, "", []):
                    cleaned_data[main_question_field] = []

                    if self.has_error(main_question_field, code="required"):
                        self._errors.pop(main_question_field, None)

        self._drop_untriggered_conditional_answers(cleaned_data)

        return cleaned_data

    def _drop_untriggered_conditional_answers(self, cleaned_data: dict) -> None:
        """Release a conditional question from its mandatory flag while its trigger answer is unselected.

        The question is hidden in that state, so a "This field is required" error would be rendered
        inside a ``d-none`` wrapper and the wizard would refuse to advance with nothing on screen to act
        on. ``save_answers()`` discards the answers of untriggered questions as well, so they are
        dropped from ``cleaned_data`` rather than blanked.
        """
        for field_name, field in self.fields.items():
            # an "Add details" field is dropped by the question it belongs to, which owns the triggers
            if field_name.endswith(self.suffix_freetext) or not getattr(field, "is_conditional", False):
                continue

            is_triggered = any(
                str(predefined_answer_id) in {str(value) for value in cleaned_data.get(trigger_field_name) or []}
                for trigger_field_name, predefined_answer_id in self.conditional_triggers.get(field_name, [])
            )
            if is_triggered:
                continue

            for name in (field_name, field_name + self.suffix_freetext):
                self._errors.pop(name, None)
                cleaned_data.pop(name, None)

    def __init__(self, *args, **kwargs):
        position = kwargs.pop("position", -1)
        workflow = kwargs.pop("workflow", None)
        incident_workflow = kwargs.pop("incident_workflow", None)
        categories = kwargs.pop("categories_workflow", None)
        incident = kwargs.pop("incident", None)
        is_new_incident_workflow = kwargs.pop("is_new_incident_workflow", False)
        super().__init__(*args, **kwargs)

        # {conditional question field name: [(trigger field name, predefined answer id), ...]}
        self.conditional_triggers: dict[str, list[tuple[str, int]]] = {}

        if incident_workflow:
            workflow = incident_workflow.workflow

        if position >= len(categories):
            raise ValueError("Position exceeds available categories.")

        category = categories[position]

        if is_new_incident_workflow:
            category_question_options = workflow.questionoptions_set.filter(
                category_option__question_category=category,
                deleted_date=None,
            ).order_by("position")
        else:
            category_question_options = (
                workflow.questionoptions_set.filter(
                    category_option__question_category=category,
                    updated_at__lte=incident_workflow.timestamp,
                )
                .filter(Q(deleted_date__isnull=True) | Q(deleted_date__gte=incident_workflow.timestamp))
                .order_by("position")
            )

            question_options_changed = workflow.questionoptions_set.filter(
                updated_at__gte=incident_workflow.timestamp,
                historic__isnull=False,
            )
            for question_option in question_options_changed:
                historic = question_option.historic.filter(
                    timestamp__gte=incident_workflow.timestamp,
                    category_option__question_category=category,
                ).first()
                if historic:
                    category_question_options = list(category_question_options)
                    old_question_option = {
                        "id": question_option.id,
                        "question": historic.question,
                        "is_mandatory": historic.is_mandatory,
                        "is_conditional": historic.is_conditional,
                        "position": historic.position,
                        "conditional_map": {c.predefined_answer_id: c.next_question_options_id for c in historic.conditional_maps.all()},
                    }
                    category_question_options.append(SimpleNamespace(**old_question_option))
                    category_question_options = sorted(category_question_options, key=lambda c: c.position)

        for question_option in category_question_options:
            self.create_question(question_option, incident_workflow, incident, is_new_incident_workflow)


# the first question for preliminary notification
class ContactForm(forms.Form):
    company_name = FreeTextField(
        required=True,
        label=_("Legal Entity Name"),
        max_length=100,
        widget=forms.TextInput(attrs={"class": "company_name"}),
    )
    # Set by the "I want to notify for another legal entity" button. Otherwise an operator user
    # notifies for the operator in use, whatever the company name field holds.
    notify_for_other_entity = forms.BooleanField(required=False, widget=forms.HiddenInput())

    contact_lastname = FreeTextField(
        required=True,
        max_length=100,
        widget=forms.TextInput(attrs={"class": "contact_lastname"}),
    )
    contact_firstname = FreeTextField(
        required=True,
        max_length=100,
        widget=forms.TextInput(attrs={"class": "contact_firstname"}),
    )
    contact_title = FreeTextField(
        required=False,
        max_length=100,
        widget=forms.TextInput(attrs={"class": "contact_title"}),
    )
    contact_email = FreeTextField(
        required=True,
        max_length=100,
        widget=forms.EmailInput(attrs={"class": "contact_email"}),
    )
    contact_telephone = FreeTextField(
        required=True,
        max_length=100,
        widget=forms.TextInput(attrs={"class": "contact_telephone"}),
    )

    is_technical_the_same = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(
            attrs={
                "class": "required checkbox is_technical_the_same",
            }
        ),
        initial=False,
    )
    technical_lastname = FreeTextField(
        required=True,
        max_length=100,
        widget=forms.TextInput(attrs={"class": "technical_lastname"}),
    )
    technical_firstname = FreeTextField(
        required=True,
        max_length=100,
        widget=forms.TextInput(attrs={"class": "technical_firstname"}),
    )
    technical_title = FreeTextField(
        required=False,
        max_length=100,
        widget=forms.TextInput(attrs={"class": "technical_title"}),
    )
    technical_email = FreeTextField(
        required=True,
        max_length=100,
        widget=forms.EmailInput(attrs={"class": "technical_email"}),
    )
    technical_telephone = FreeTextField(
        required=True,
        max_length=100,
        widget=forms.TextInput(attrs={"class": "technical_telephone"}),
    )

    incident_reference = FreeTextField(
        max_length=255,
        required=False,
        label=_("Incident reference"),
        widget=forms.TextInput(
            attrs={
                "title": _(
                    "Please include a reference "
                    "(e.g., an identifier, internal reference, CERT reference, etc.) "
                    "to facilitate incident tracking."
                ),
                "data-bs-toggle": "tooltip",
            }
        ),
    )
    complaint_reference = FreeTextField(
        max_length=255,
        required=False,
        label=_("Complaint reference"),
        widget=forms.TextInput(
            attrs={
                "title": _("Insert the file number of a criminal complaint that you have filed with the police."),
                "data-bs-toggle": "tooltip",
            }
        ),
    )

    def prepare_initial_value(self, **kwargs):
        request = kwargs.pop("request")
        user = request.user
        if user.is_authenticated:
            company_name = user.regulators.first() if is_user_regulator(user) else get_active_company_from_session(request)
            return {
                "company_name": company_name,
                "contact_lastname": user.last_name,
                "contact_firstname": user.first_name,
                "contact_email": user.email,
                "contact_telephone": user.phone_number,
            }
        return {}


# prepare an array of sector and services
def construct_services_array(root_sectors):
    categs = {}
    services = Service.objects.filter(Q(sector__in=root_sectors) | Q(sector__parent__in=root_sectors))

    final_categs = []
    for service in services:
        if not categs.get(service.sector):
            categs[service.sector] = [[service.id, service]]
        else:
            categs[service.sector].append([service.id, service])

    for sector, list_of_options in categs.items():
        name = sector.name
        current_sector = sector
        while current_sector.parent is not None:
            name = _(current_sector.parent.name) + " - " + _(name)
            current_sector = current_sector.parent
        final_categs.append([name, list_of_options])

    return final_categs


class RegulationForm(forms.Form):
    regulations = forms.MultipleChoiceField(
        required=True,
        widget=SortedCheckboxSelectMultiple(),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["regulations"].choices = [
            (regulation.id, str(regulation))
            for regulation in Regulation.objects.filter(regulators__isnull=False).distinct("id")
            if regulation.sectorregulation_set.filter(sectorregulationworkflow__isnull=False, active=True).exists()
        ]


class RegulatorForm(forms.Form):
    regulators = forms.MultipleChoiceField(
        required=True,
        choices=[],
        widget=SortedCheckboxSelectMultiple(),
        label=_("Send notification to"),
    )

    def __init__(self, *args, **kwargs):
        regulations = kwargs["initial"].get("regulations", [])
        super().__init__(*args, **kwargs)

        self.fields["regulators"].choices = [
            (
                regulator.id,
                format_html(
                    "<strong>{}</strong>{}",
                    str(regulator),
                    (
                        f" - {regulator.safe_translation_getter('full_name', any_language=True)}"
                        if regulator.safe_translation_getter("full_name", any_language=True)
                        else ""
                    ),
                ),
            )
            for regulator in Regulator.objects.filter(regulation__id__in=regulations).distinct("id")
            if regulator.sectorregulation_set.filter(
                regulation__id__in=regulations,
                sectorregulationworkflow__isnull=False,
                active=True,
            ).exists()
        ]


class DetectionDateForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Initialize the 'incident_timezone' field
        self.fields["incident_timezone"] = forms.ChoiceField(
            choices=[(tz, tz) for tz in pytz.common_timezones],
            widget=forms.Select(attrs={"class": "form-control"}),
            required=True,
            label=_("Select the incident time zone"),
            initial=kwargs.get("initial", {}).get("incident_timezone", None) or TIME_ZONE,
        )

        # Initialize the 'detection_date' field
        self.fields["detection_date"] = forms.DateTimeField(
            required=True,
            widget=TempusDominusV6Widget(
                max_date=datetime.today(),
            ),
            label=_("Select date and time"),
            help_text=_("Date format yyyy-mm-dd hh:mm"),
        )


class SectorForm(forms.Form):
    sectors = forms.MultipleChoiceField(
        required=True,
        widget=forms.CheckboxSelectMultiple(),
        label=_("Sectors"),
    )

    def __init__(self, *args, **kwargs):
        initial = kwargs.get("initial", {})
        regulations = initial.get("regulations", [])
        regulators = initial.get("regulators", [])
        super().__init__(*args, **kwargs)

        self.fields["sectors"].choices = construct_sectors_array(regulations, regulators)

        if len(self.fields["sectors"].choices) == 0:
            self.fields["sectors"].required = False


def construct_sectors_array(regulations, regulators):
    sector_regulations = SectorRegulation.objects.filter(regulation__id__in=regulations, regulator__id__in=regulators, active=True)
    all_sectors = Sector.objects.filter(sectorregulation__in=sector_regulations).distinct().order_by("parent")

    categs = {}

    for sector in all_sectors:
        sector_name = sector.get_safe_translation()

        if sector.parent:
            parent_name = sector.parent.get_safe_translation()
            categs.setdefault(parent_name, []).append([sector.id, sector_name])
        else:
            if not categs.get(sector_name):
                categs.setdefault(sector_name, []).append([sector.id, sector_name])

    final_categs = [[sector, sorted(options, key=lambda item: item[1])] for sector, options in categs.items()]

    return sorted(final_categs, key=lambda item: item[0])


def get_forms_list(
    incident=None,
    workflow=None,
    incident_workflow=None,
    is_regulator=False,
    is_regulator_incident=False,
    read_only=False,
):
    category_tree = []
    if incident is None:
        category_tree = [
            ContactForm,
            RegulationForm,
            RegulatorForm,
            SectorForm,
            DetectionDateForm,
        ]
    else:
        category_tree.append(IncidenteDateForm)
        if workflow is None:
            workflow = incident.get_next_step()

        is_new_incident_workflow = not read_only and (is_regulator == is_regulator_incident)

        categories = get_workflow_categories(
            workflow,
            incident_workflow,
            is_new_incident_workflow,
        )

        for _ in categories:
            category_tree.append(QuestionForm)

        if workflow.is_impact_needed:
            regulation_sector_has_impacts = Impact.objects.filter(
                regulations=incident.sector_regulation.regulation,
                sectors__in=incident.affected_sectors.all(),
            ).exists()
            if regulation_sector_has_impacts:
                category_tree.append(ImpactForm)

        if is_regulator and not is_regulator_incident:
            category_tree.append(RegulatorIncidentWorkflowCommentForm)
    return category_tree


class RegulatorIncidentEditForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.id = self.instance.id

    class Meta:
        model = Incident
        fields = [
            "id",
            "incident_id",
            "is_significative_impact",
            "review_status",
            "incident_status",
        ]


class RegulatorIncidentWorkflowCommentForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.id = self.instance.id

        self.fields["review_status"].choices = [
            ("", "-------------"),
            ("PASS", _("Passed")),
            ("FAIL", _("Revision required")),
        ]

        initial_review_status = self.initial.get("review_status")

        class_map = {
            "PASS": "fw-bold bg-passed text-white",
            "FAIL": "fw-bold bg-failed text-white",
        }

        select_class = class_map.get(initial_review_status, "")

        self.fields["review_status"].widget.attrs = {
            "class": f"w-25 {select_class} review_status_selector",
        }

        comment_class = "d-none summernote empty_field" if not self.initial["comment"] else "d-none summernote"

        self.fields["comment"].widget.attrs.update(
            {
                "rows": 3,
                "class": comment_class,
            }
        )

    class Meta:
        model = IncidentWorkflow
        fields = [
            "id",
            "comment",
            "review_status",
        ]
        field_classes = {"comment": FreeTextField}


class ImpactForm(forms.Form):
    impacts = forms.MultipleChoiceField(
        required=False,
        widget=ServicesListCheckboxSelectMultiple(initial=None),
    )

    # prepare an array of impacts from incident sectorized
    def construct_impact_array(self, incident):
        impacts_array = []
        regulation = incident.sector_regulation.regulation
        for sector in incident.affected_sectors.all():
            subgroup = []
            if sector.impact_set.filter(regulations=regulation).count() > 0:
                for impact in sector.impact_set.filter(regulations=regulation):
                    subgroup.append([impact.id, str(impact.label)])
                impacts_array.append(
                    [
                        sector.get_safe_translation(),
                        sorted(subgroup, key=lambda item: item[1]),
                    ]
                )

        return impacts_array

    def mark_modified_impacts(self, incident_workflow: IncidentWorkflow, current_ids: set[int]) -> None:
        """Flag the impacts as modified when they differ from the latest earlier report
        that disclosed impacts, and give the "View previous version" modal that selection."""
        previous_incident_workflow = (
            IncidentWorkflow.objects.filter(
                incident=incident_workflow.incident,
                workflow__is_impact_needed=True,
                timestamp__lt=incident_workflow.timestamp,
            )
            .order_by("-timestamp")
            .first()
        )
        if previous_incident_workflow is None:
            return
        previous_ids = set(previous_incident_workflow.impacts.values_list("id", flat=True))
        if previous_ids == current_ids:
            return

        widget = self.fields["impacts"].widget
        widget.attrs["class"] = "answer-modified"
        widget.attrs["data-previous-choices"] = json.dumps(
            {
                "kind": "group",
                "children": [
                    {
                        "question": str(sector_name),
                        "kind": "choice",
                        "type": "checkbox",
                        "options": [{"label": label, "checked": impact_id in previous_ids} for impact_id, label in impacts],
                    }
                    for sector_name, impacts in self.fields["impacts"].choices
                ],
            }
        )

    def __init__(self, *args, **kwargs):
        incident = None
        incident_workflow = None
        if "incident" in kwargs:
            incident = kwargs.pop("incident")
        if "incident_workflow" in kwargs:
            incident_workflow = kwargs.pop("incident_workflow")
        super().__init__(*args, **kwargs)

        if incident is not None:
            self.fields["impacts"].choices = self.construct_impact_array(incident)
        if incident_workflow is not None:
            current_ids = set(incident_workflow.impacts.values_list("id", flat=True))
            # only with ServicesListCheckboxSelectMultiple
            self.fields["impacts"].widget.initial_data = list(current_ids)
            self.mark_modified_impacts(incident_workflow, current_ids)
        else:
            previous_incident_workflow = incident.get_latest_incident_workflow()
            if previous_incident_workflow is not None:
                # only with ServicesListCheckboxSelectMultiple
                self.fields["impacts"].widget.initial_data = [i.id for i in previous_incident_workflow.impacts.all()]


# let the user change the date of his incident
class IncidenteDateForm(forms.ModelForm):
    incident_timezone = forms.ChoiceField(
        choices=[(tz, tz) for tz in pytz.common_timezones],
        widget=forms.Select(attrs={"class": "form-control"}),
        required=False,
        label=_("Select the incident time zone"),
        initial=TIME_ZONE,
    )

    incident_notification_date = forms.DateTimeField(
        widget=TempusDominusV6Widget(),
        required=False,
        label=_("Incident notification date"),
        help_text=_("Date format yyyy-mm-dd hh:mm"),
    )

    incident_detection_date = forms.DateTimeField(
        widget=TempusDominusV6Widget(),
        required=False,
        label=_("Incident detection date"),
        help_text=_("Date format yyyy-mm-dd hh:mm"),
    )

    incident_starting_date = forms.DateTimeField(
        widget=TempusDominusV6Widget(),
        required=False,
        label=_("Incident start date"),
        help_text=_("Date format yyyy-mm-dd hh:mm"),
    )

    incident_resolution_date = forms.DateTimeField(
        widget=TempusDominusV6Widget(),
        required=False,
        label=_("Incident resolution date"),
        help_text=_("Date format yyyy-mm-dd hh:mm"),
    )

    def __init__(self, *args, **kwargs):
        self.incident = kwargs.pop("incident", None)
        super().__init__(*args, **kwargs)
        self.report_timeline = self.instance

        self.fields["incident_notification_date"].disabled = True

        i_timezone = None
        i_detection_date = None
        i_resolution_date = None
        i_starting_date = None

        if self.report_timeline.pk:
            i_timezone = self.report_timeline.report_timeline_timezone
            i_detection_date = self.report_timeline.incident_detection_date
            i_starting_date = self.report_timeline.incident_starting_date
            i_resolution_date = self.report_timeline.incident_resolution_date

        if self.incident:
            i_notification_date = self.incident.incident_notification_date or None
            lastest_report = self.incident.get_latest_incident_workflow()
            previous_report = (
                self.incident.incidentworkflow_set.filter(timestamp__lt=lastest_report.timestamp).order_by("-timestamp").first()
                if lastest_report
                else None
            )
            if lastest_report and not self.report_timeline.pk:
                lastest_report_timeline = lastest_report.report_timeline
                i_timezone = lastest_report_timeline.report_timeline_timezone
                i_detection_date = lastest_report_timeline.incident_detection_date
                i_starting_date = i_starting_date or lastest_report_timeline.incident_starting_date
                i_resolution_date = i_resolution_date or lastest_report_timeline.incident_resolution_date

            if not i_detection_date and self.incident.sector_regulation.is_detection_date_needed:
                i_detection_date = self.incident.incident_detection_date or None

            i_timezone = i_timezone or self.incident.incident_timezone or TIME_ZONE
            timezone = pytz.timezone(i_timezone)

            if i_detection_date:
                limit_date = format_datetime_astimezone(i_detection_date, timezone)
                self.fields["incident_starting_date"].widget = TempusDominusV6Widget(
                    max_date=limit_date,
                )

                self.fields["incident_resolution_date"].widget = TempusDominusV6Widget(
                    min_date=limit_date,
                )

            if i_notification_date:
                maxDate_notification = format_datetime_astimezone(i_notification_date, timezone)
                self.fields["incident_detection_date"].widget = TempusDominusV6Widget(
                    max_date=maxDate_notification,
                )

            if self.incident.sector_regulation.is_detection_date_needed:
                self.fields["incident_detection_date"].disabled = True
                self.fields["incident_timezone"].disabled = True

            if i_timezone != TIME_ZONE:
                self.fields["incident_timezone"].disabled = True

            self.initial["incident_timezone"] = i_timezone

            set_initial_datetime(
                self,
                "incident_notification_date",
                i_notification_date,
                timezone,
            )

            set_initial_datetime(self, "incident_detection_date", i_detection_date, timezone, previous_report)
            set_initial_datetime(self, "incident_starting_date", i_starting_date, timezone, previous_report)
            set_initial_datetime(self, "incident_resolution_date", i_resolution_date, timezone, previous_report)

    def clean(self):
        cleaned_data = super().clean()
        starting_date = cleaned_data.get("incident_starting_date")
        detection_date = cleaned_data.get("incident_detection_date")
        resolution_date = cleaned_data.get("incident_resolution_date")

        if starting_date and detection_date and starting_date > detection_date:
            self.add_error(
                "incident_starting_date",
                ValidationError(_("Starting date cannot be after detection date.")),
            )

        if resolution_date and detection_date and resolution_date < detection_date:
            self.add_error(
                "incident_resolution_date",
                ValidationError(_("Resolution date cannot be before detection date.")),
            )

        return cleaned_data

    class Meta:
        model = ReportTimeline
        fields = [
            "id",
            "incident_timezone",
            "incident_notification_date",
            "incident_detection_date",
            "incident_starting_date",
            "incident_resolution_date",
        ]


class IncidentStatusForm(forms.ModelForm):
    def clean(self):
        cleaned_data = super().clean()
        if "is_significative_impact" not in self.data:
            cleaned_data["is_significative_impact"] = self.instance.is_significative_impact

        for field in ["incident_status", "is_significative_impact"]:
            if cleaned_data.get(field) in [None, ""]:
                cleaned_data[field] = getattr(self.instance, field)
        return cleaned_data

    def get_field_change(self, field_name):
        if field_name in self.changed_data:
            return self.initial.get(field_name), self.cleaned_data.get(field_name)
        return None, None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Set fields to not required
        self.fields["incident_status"].required = False
        self.fields["is_significative_impact"].required = False

        self.fields["is_significative_impact"].label = _("Set to significant impact")
        if self.initial.get("is_significative_impact"):
            self.fields["is_significative_impact"].label = _("Set to no significant impact")

        self.fields["incident_status"].label = _("Set to Active")
        if self.initial.get("incident_status") == "GOING":
            self.fields["incident_status"].label = _("Set to Inactive")

        self.fields["is_significative_impact"].widget.attrs = {
            "class": "large-checkbox incident-input-field is_significative_impact_checkbox",
            "data-incident-id": self.instance.public_id,
            "id": f"is_significative_impact_{self.instance.public_id}",
        }

        if self.instance.incident_status == "CLOSE":
            self.fields["is_significative_impact"].disabled = True

    class Meta:
        model = Incident
        fields = [
            "incident_status",
            "is_significative_impact",
        ]


def format_datetime_astimezone(datetime, timezone):
    return datetime.astimezone(timezone).strftime("%Y-%m-%d %H:%M")


def set_initial_datetime(form, field_name, datetime_value, timezone, previous_report=None):
    if datetime_value:
        form.initial[field_name] = format_datetime_astimezone(datetime_value, timezone)
    else:
        form.fields[field_name].widget.attrs["class"] = form.fields[field_name].widget.attrs.get("class", "") + " empty_field"

    if previous_report and previous_report.report_timeline:
        previous_value = getattr(previous_report.report_timeline, field_name)
        if previous_value != datetime_value:
            form.fields[field_name].widget.attrs["class"] = form.fields[field_name].widget.attrs.get("class", "") + " answer-modified"
            form.fields[field_name].widget.attrs["data-previous-answer"] = (
                format_datetime_astimezone(previous_value, timezone) if previous_value else ""
            )


class QuestionOptionsInlineForm(forms.ModelForm):
    class Meta:
        model = QuestionOptions
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["question"].label_from_instance = lambda obj: obj.get_question_label_with_reference()


class AssignIncidentForm(forms.Form):
    company = forms.ModelChoiceField(queryset=Company.objects.none(), label=_("Operator"))

    def __init__(self, *args, companies: QuerySet[Company], **kwargs):
        super().__init__(*args, **kwargs)
        cast("forms.ModelChoiceField", self.fields["company"]).queryset = companies


class ExportIncidentsForm(forms.Form):
    mode = forms.ChoiceField(
        choices=INCIDENT_EXPORT_MODES,
        initial=INCIDENT_EXPORT_MODES[0][0],
        widget=forms.RadioSelect,
        label=_("Export type"),
    )
    regulation = forms.ModelChoiceField(
        queryset=Regulation.objects.none(),
        required=False,
        empty_label=_("All"),
        label=_("Regulation"),
    )
    sectorregulations = forms.ModelMultipleChoiceField(
        queryset=SectorRegulation.objects.none(),
        required=False,
        widget=DropdownCheckboxSelectMultiple(),
        label=_("Workflow"),
    )
    workflows = forms.ModelMultipleChoiceField(
        queryset=Workflow.objects.none(),
        required=False,
        widget=DropdownCheckboxSelectMultiple(),
        label=_("Report"),
    )
    from_date = forms.DateField(label=_("From"))
    to_date = forms.DateField(label=_("To"))
    file_format = forms.ChoiceField(
        choices=[("xlsx", "Excel (.xlsx)"), ("csv", "CSV (.zip)")],
        required=True,
        label=_("File format"),
        initial="xlsx",
    )

    def __init__(self, *args, **kwargs):
        regulation_qs = kwargs.pop("regulation_qs", Regulation.objects.none())
        sectorregulation_qs = kwargs.pop("sectorregulation_qs", SectorRegulation.objects.none())
        workflow_qs = kwargs.pop("workflow_qs", Workflow.objects.none())
        super().__init__(*args, **kwargs)
        today = datetime.today().date()
        self.fields["from_date"].widget = TempusDominusV6Widget(max_date=today)
        self.fields["to_date"].widget = TempusDominusV6Widget(max_date=today)
        self.fields["regulation"].queryset = regulation_qs
        self.fields["sectorregulations"].queryset = sectorregulation_qs
        self.fields["workflows"].queryset = workflow_qs

    def clean(self):
        super().clean()
        from_date = self.cleaned_data.get("from_date")
        to_date = self.cleaned_data.get("to_date")
        if from_date and to_date and from_date > to_date:
            self.add_error("to_date", _("The end date must be on or after the start date."))
        return self.cleaned_data

    def get_filters(self) -> dict:
        """The submitted filters, in the form the Celery task receives them."""
        data = self.cleaned_data
        regulation = data["regulation"]
        return {
            "mode": data["mode"],
            "regulation": regulation.id if regulation else None,
            "sectorregulations": [sector_regulation.id for sector_regulation in data["sectorregulations"]],
            # A summary has one row per incident whatever its reports, so a report filter
            # would only hide incidents without saying so.
            "workflows": [workflow.id for workflow in data["workflows"]] if data["mode"] == "detailed" else [],
            "from_date": data["from_date"].isoformat(),
            "to_date": data["to_date"].isoformat(),
            "file_format": data["file_format"],
        }


class QuestionOptionsModelChoiceIterator(forms.models.ModelChoiceIterator):
    def __iter__(self):
        if self.field.empty_label is not None:
            yield ("", self.field.empty_label)

        last_key = None
        group = []
        group_label = None

        for obj in self.queryset:
            category = obj.category_option.question_category
            key = category.pk

            if key != last_key:
                if group:
                    yield (group_label, group)
                group = []
                last_key = key
                group_label = str(category)

            group.append(self.choice(obj))

        if group:
            yield (group_label, group)


class ReportModelChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return str(obj.name)


class QuestionOptionsModelChoiceField(forms.ModelChoiceField):
    iterator = QuestionOptionsModelChoiceIterator


class ConditionalQuestionOptionForm(forms.ModelForm):
    # Declared on the form, these fields miss the widgets Unfold gives model fields.
    report = ReportModelChoiceField(
        queryset=Workflow.objects.none(),
        label=_("Report"),
        widget=UnfoldAdminSelectWidget,
    )
    question_options = QuestionOptionsModelChoiceField(
        queryset=QuestionOptions.objects.none(),
        label=_("Question"),
        widget=UnfoldAdminSelectWidget,
    )
    predefined_answer = forms.ModelChoiceField(
        queryset=PredefinedAnswer.objects.none(),
        label=_("Selected answer"),
        widget=UnfoldAdminSelectWidget,
    )
    next_question_options = forms.ModelChoiceField(
        queryset=QuestionOptions.objects.none(),
        label=_("Next question"),
        widget=UnfoldAdminSelectWidget,
    )

    class Meta:
        model = ConditionalQuestionOption
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # pre-select report from the existing instance so the filter
        # field reflects the saved state when editing
        if self.instance and self.instance.pk and self.instance.question_options_id:
            self.fields["report"].initial = self.instance.question_options.report_id

        # narrow by report if one was submitted or pre-selected
        selected_report_id = self.data.get("report") or (
            self.instance.question_options.report_id if self.instance and self.instance.pk and self.instance.question_options_id else None
        )

        if selected_report_id:
            questions_qs = (
                QuestionOptions.objects.filter(
                    deleted_date=None,
                    report_id=selected_report_id,
                )
                .select_related("report", "category_option__question_category", "question")
                .order_by("category_option__question_category_id", "category_option__position", "position")
            )

            self.fields["question_options"].queryset = questions_qs.filter(
                question__question_type__in=CONDITIONAL_QUESTION_TYPES, is_conditional=False
            )
            self.fields["next_question_options"].queryset = questions_qs.filter(is_conditional=True)
            self.fields["predefined_answer"].queryset = PredefinedAnswer.objects.select_related("question").order_by(
                "question_id", "position"
            )
