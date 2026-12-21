from django.db import migrations
from django.db.models import OuterRef, Subquery
from django.utils import timezone


def backfill(apps, schema_editor):
    Answer = apps.get_model("selfregistration", "ProcedureTemplateAnswer")
    Log = apps.get_model("selfregistration", "LogProcedureAnswer")
    # last_update can change independently of a decision. Only trust recorded approvals.
    approvals = Log.objects.filter(procedure_answer_id=OuterRef("pk"), action="REVIEW STATUS: PASSED").order_by("-timestamp")
    answers = Answer.objects.filter(status="PASSED", procedure_template__periodic_update__isnull=False).annotate(
        approved=Subquery(approvals.values("timestamp")[:1])
    ).select_related("procedure_template")
    for answer in answers.iterator():
        period = answer.procedure_template.periodic_update
        if answer.approved and period:
            answer.next_update_deadline = (timezone.localtime(answer.approved) + period).date()
            answer.save(update_fields=["next_update_deadline"])


class Migration(migrations.Migration):
    dependencies = [("selfregistration", "0010_reminders")]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
