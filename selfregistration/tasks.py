from celery import shared_task
from django.utils import translation

from governanceplatform.tasks import store_async_pdf

from .pdf_generation import get_pdf_report


@shared_task(bind=True)
def generate_selfregistration_pdf_task(self, answer_ids: list[int], version: int | None, language: str) -> None:
    with translation.override(language):
        report = get_pdf_report(answer_ids, version)
    store_async_pdf(self.request.id, report)
