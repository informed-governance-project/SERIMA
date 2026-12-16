from collections import defaultdict
from pathlib import Path

from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import CSS, HTML
from weasyprint.text.fonts import FontConfiguration

from governanceplatform.utils.weasyprint_fetcher import RestrictedURLFetcher

from .access_control import SUBMISSION_ORDER
from .models import ProcedureQuestionResponse, ProcedureTemplateAnswer
from .register import format_payload


def get_pdf_report(answer_ids: list[int], version: int | None) -> bytes:
    answers = list(
        ProcedureTemplateAnswer.objects.filter(pk__in=answer_ids)
        .exclude(status=ProcedureTemplateAnswer.Status.UNSUBMITTED)
        .select_related("company", "procedure_template__regulator", "procedure_template__regulation")
        .prefetch_related("deregistrations")
        .order_by(*SUBMISSION_ORDER)
    )
    if len(answers) != len(answer_ids) or len({answer.reference_group for answer in answers}) != 1:
        raise ProcedureTemplateAnswer.DoesNotExist

    template = answers[0].procedure_template
    pages = list(template.pages.select_related("category").prefetch_related("category__translations"))
    responses = (
        ProcedureQuestionResponse.objects.filter(procedure_answer__in=answers)
        .select_related("placement__question", "placement__parent_group__placement__parent_group__placement")
        .prefetch_related(
            "placement__question__translations",
            "placement__question__choices__translations",
            "placement__parent_group__translations",
            "placement__parent_group__placement__parent_group__translations",
        )
    )
    # Only visible, answered questions are persisted. Interleave the questions of each
    # repeated entry in questionnaire order, including entries inside a parent group.
    rows = defaultdict(list)
    for response in responses:
        placement = response.placement
        assert placement.question is not None
        group = placement.group_placement
        root = placement.root_group_placement
        page_id = root.page_id if root else placement.page_id
        for index, entry in enumerate(response.payload.get("occurrences", [response.payload]), start=1):
            order: list[int] = []
            labels = []
            if group:
                if root and root != group:
                    order.extend((root.position, entry["parent_position"]))
                    labels.append(f"{root.question_group} {entry['parent_position']}")
                position = entry.get("position", index)
                order.extend((group.position, position))
                labels.append(f"{group.question_group} {position}")
            order.append(placement.position)
            labels.append(str(placement.question))
            rows[response.procedure_answer_id, page_id].append((order, " — ".join(labels), format_payload(placement.question, entry)))

    versions = [
        (version or len(answers) - index, answer, [(page, sorted(rows[answer.public_id, page.pk])) for page in pages])
        for index, answer in enumerate(answers)
    ]
    content = render_to_string(
        "report/selfregistration/template.html",
        {
            "procedure": template,
            "answer": answers[0],
            "versions": versions,
            "history": version is None,
            "generated": timezone.now(),
        },
    )
    static = Path(settings.STATIC_THEME_DIR)
    fonts = FontConfiguration()
    fetcher = RestrictedURLFetcher()
    document = HTML(string=content, base_url=static, url_fetcher=fetcher)
    stylesheets = [CSS(static / "css" / name, font_config=fonts, url_fetcher=fetcher) for name in ("custom.css", "report.css")]
    return document.write_pdf(stylesheets=stylesheets, pdf_variant="pdf/ua-1", font_config=fonts)
