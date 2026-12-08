import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from governanceplatform.globals import CROCKFORD_ALPHABET, REFERENCE_TOKEN_LENGTH
from governanceplatform.models import Company, Regulation, Regulator
from selfregistration.globals import REFERENCE_PREFIX
from selfregistration.models import (
    ProcedureTemplate,
    ProcedureTemplateChoice,
    ProcedureTemplatePage,
    ProcedureTemplateQuestion,
    ProcedureTemplateQuestionGroup,
)


@pytest.mark.parametrize(
    ("model", "field", "fields", "expected"),
    [
        (ProcedureTemplate, "name", {}, "Company details"),
        (ProcedureTemplatePage, "title", {}, "Company details"),
        (ProcedureTemplateQuestion, "label", {}, "Company details"),
        (ProcedureTemplateChoice, "label", {"position": 1}, "Company details"),
    ],
)
def test_translatable_procedure_models_use_a_label_instead_of_the_default_object_name(model, field, fields, expected):
    obj = model(**fields)
    obj.set_current_language("en")
    setattr(obj, field, "Company details")

    assert str(obj) == expected


@pytest.mark.django_db
def test_group_trigger_reveals_a_question_in_its_own_occurrence():
    regulator = Regulator.objects.create()
    version = ProcedureTemplate.objects.create(regulator=regulator, regulation=Regulation.objects.create())
    page = version.pages.create(category=ProcedureTemplatePage.objects.create(owner=regulator), position=1)
    group = ProcedureTemplateQuestionGroup.objects.create(owner=regulator)
    group_placement = page.placements.create(question_group=group, position=1)
    question = ProcedureTemplateQuestion.objects.create(owner=regulator, question_type=ProcedureTemplateQuestion.Kind.SINGLE_WITH_COMMENT)
    choice = question.choices.create(position=1)
    trigger = group.questions.create(question=question, position=1)
    detail = ProcedureTemplateQuestion.objects.create(owner=regulator)
    outside = page.placements.create(question=detail, position=2, is_conditional=True)
    target = group.questions.create(question=detail, position=2, is_conditional=True)

    with pytest.raises(ValidationError, match="that same group"):
        version.conditional_questions.create(trigger_question=trigger, trigger_choice=choice, target=outside)

    rule = version.conditional_questions.create(trigger_question=trigger, trigger_choice=choice, target=target)
    assert rule.group_placement == group_placement
    group_placement.delete()
    assert not version.conditional_questions.exists()
    assert group.questions.count() == 2


@pytest.mark.django_db
def test_conditional_rule_rejects_an_answer_from_a_different_question_and_a_non_choice_trigger():
    regulator = Regulator.objects.create()
    version = ProcedureTemplate.objects.create(regulator=regulator, regulation=Regulation.objects.create())
    page = version.pages.create(category=ProcedureTemplatePage.objects.create(owner=regulator), position=1)
    trigger_question = ProcedureTemplateQuestion.objects.create(owner=regulator, question_type=ProcedureTemplateQuestion.Kind.SINGLE_CHOICE)
    detail = ProcedureTemplateQuestion.objects.create(owner=regulator)
    choice = detail.choices.create(position=1)
    trigger = page.placements.create(question=trigger_question, position=1)
    target = page.placements.create(question=detail, position=2, is_conditional=True)

    with pytest.raises(ValidationError, match="must belong to the trigger question"):
        version.conditional_questions.create(trigger_question=trigger, trigger_choice=choice, target=target)

    trigger.question = detail
    trigger.save()
    with pytest.raises(ValidationError, match="question with predefined answer choices"):
        version.conditional_questions.create(trigger_question=trigger, trigger_choice=choice, target=target)


@pytest.mark.django_db
def test_grouped_response_is_loaded_by_procedure_version_and_question():
    regulator = Regulator.objects.create()
    template = ProcedureTemplate.objects.create(regulator=regulator, regulation=Regulation.objects.create())
    page = template.pages.create(category=ProcedureTemplatePage.objects.create(owner=regulator), position=1)
    group = ProcedureTemplateQuestionGroup.objects.create(owner=regulator)
    page.placements.create(question_group=group, position=1)
    question = ProcedureTemplateQuestion.objects.create(owner=regulator, question_type=ProcedureTemplateQuestion.Kind.INTEGER)
    placement = group.questions.create(question=question, position=1)
    version = template.procedure_answers.create()
    payload = {"occurrences": [{"occurrence_id": "51fb7db1-eb60-4325-a446-b3186e6127fb", "value": 2}]}
    version.question_responses.create(placement=placement, payload=payload, creator_name="Operator", company_name="Example")

    response = version.question_responses.get(placement__question__reference=question.reference)
    assert response.procedure_answer_id == version.public_id
    assert response.payload == payload
    assert response.creator_name == "Operator"
    assert response.company_name == "Example"
    assert response.creation_date <= response.last_update


@pytest.mark.django_db
def test_each_procedure_gets_a_crockford_reference_shared_by_its_versions_and_at_most_one_draft():
    template = ProcedureTemplate.objects.create(regulator=Regulator.objects.create(), regulation=Regulation.objects.create(label="NIS2"))
    company = Company.objects.create(identifier="OP", name="Operator")
    first = template.procedure_answers.create(company=company, status="PASSED")
    revision = template.procedure_answers.create(company=company, reference_group=first.reference_group)
    second = template.procedure_answers.create(company=company)

    assert first.reference.startswith(REFERENCE_PREFIX)
    token = first.reference.removeprefix(REFERENCE_PREFIX)
    assert len(token) == REFERENCE_TOKEN_LENGTH
    assert set(token) <= set(CROCKFORD_ALPHABET)
    assert revision.reference == first.reference
    assert second.reference != first.reference
    assert second.reference_group != first.reference_group
    with pytest.raises(IntegrityError, match="sr_answer_one_draft"), transaction.atomic():
        template.procedure_answers.create(company=company, reference_group=first.reference_group)
