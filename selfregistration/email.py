from dataclasses import dataclass
from typing import TYPE_CHECKING

from django.conf import settings
from django.utils import formats, translation
from django.utils.html import escape
from django.utils.translation import gettext_lazy as _

from governanceplatform.email import PUBLIC_URL_PLACEHOLDER, EmailPlaceholder, replace_placeholders
from governanceplatform.helpers import render_to_string_multi_languages

if TYPE_CHECKING:
    import datetime as dt

    from .models import ProcedureTemplateAnswer, SelfRegistrationEmail


@dataclass(frozen=True)
class ReminderContext:
    answer: ProcedureTemplateAnswer
    deadline: dt.date
    days_remaining: int


SR_EMAIL_PLACEHOLDERS = (
    EmailPlaceholder(
        "#PROCEDURE#",
        _("Procedure"),
        lambda c: c.answer.procedure_template.safe_translation_getter("name", language_code=translation.get_language(), any_language=True),
    ),
    EmailPlaceholder("#REFERENCE#", _("Reference"), lambda c: c.answer.reference),
    EmailPlaceholder("#OPERATOR#", _("Operator"), lambda c: c.answer.company_name or c.answer.company),
    EmailPlaceholder(
        "#REGULATOR#",
        _("Regulator"),
        lambda c: c.answer.procedure_template.regulator.safe_translation_getter(
            "name", language_code=translation.get_language(), any_language=True
        ),
    ),
    EmailPlaceholder(
        "#REGULATION#",
        _("Regulation"),
        lambda c: c.answer.procedure_template.regulation.safe_translation_getter(
            "label", language_code=translation.get_language(), any_language=True
        ),
    ),
    EmailPlaceholder("#DEADLINE#", _("Deadline"), lambda c: formats.date_format(c.deadline, "DATE_FORMAT")),
    EmailPlaceholder("#DAYS_REMAINING#", _("Days remaining"), lambda c: c.days_remaining),
    PUBLIC_URL_PLACEHOLDER,
)


def render_reminder(email: SelfRegistrationEmail, context: ReminderContext) -> tuple[str, str]:
    # The template contains HTML. Escape inserted values so an operator name cannot introduce markup.
    def render_content(content: str, data: ReminderContext) -> str:
        for placeholder in SR_EMAIL_PLACEHOLDERS:
            if placeholder.token in content:
                content = content.replace(placeholder.token, escape(placeholder.render(data)))
        return content

    # A single subject serves all translations in the body, regardless of the active language in the worker.
    language = settings.PARLER_DEFAULT_LANGUAGE_CODE
    with translation.override(language):
        subject = replace_placeholders(email.safe_translation_getter("subject", language_code=language), SR_EMAIL_PLACEHOLDERS, context)
    body = render_to_string_multi_languages("emails/notification.html", {}, render_content, content=email, object=context)
    return " ".join(subject.splitlines()), body
