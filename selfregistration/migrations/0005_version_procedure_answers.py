from collections import Counter

from django.conf import settings
from django.db import migrations, models
from django.utils import timezone
from django.utils.text import slugify


def populate_references(apps, schema_editor):
    Answer = apps.get_model("selfregistration", "ProcedureTemplateAnswer")
    RegulationTranslation = apps.get_model("governanceplatform", "RegulationTranslation")
    db = schema_editor.connection.alias
    labels = {}
    for regulation_id, language, label in RegulationTranslation.objects.using(db).order_by("pk").values_list(
        "master_id", "language_code", "label"
    ):
        if label and (regulation_id not in labels or language == "en"):
            labels[regulation_id] = label

    indexes = Counter()
    references = {}
    answers = Answer.objects.using(db).select_related("company", "procedure_template").order_by("creation_date", "pk")
    for answer in answers.iterator():
        group = answer.reference_group
        if group not in references:
            regulation_id = answer.procedure_template.regulation_id
            regulation_code = (slugify(labels.get(regulation_id, "")) or f"REG-{regulation_id}")[:30].upper()
            company_code = (
                slugify(answer.company.identifier).upper() or f"ID-{answer.company_id}" if answer.company_id else "UNKNOWN"
            )
            year = timezone.localtime(answer.creation_date).year if settings.USE_TZ else answer.creation_date.year
            prefix = f"SR_{regulation_code}_{company_code}_{year}_"
            indexes[prefix] += 1
            references[group] = (answer.public_id, f"{prefix}{indexes[prefix]}")
        reference_group, reference = references[group]
        answers.filter(pk=answer.pk).update(reference=reference, reference_group=reference_group)


class Migration(migrations.Migration):
    dependencies = [("selfregistration", "0004_procedure_review")]
    operations = [
        migrations.RemoveIndex(model_name="proceduretemplateanswer", name="sr_answer_latest_idx"),
        migrations.RenameField(model_name="proceduretemplateanswer", old_name="reference", new_name="reference_group"),
        migrations.AddField(
            model_name="proceduretemplateanswer", name="reference", field=models.CharField(db_index=True, editable=False, max_length=64, null=True)
        ),
        migrations.RunPython(populate_references, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="proceduretemplateanswer", name="reference_group", field=models.UUIDField(editable=False)
        ),
        migrations.AlterField(
            model_name="proceduretemplateanswer", name="reference", field=models.CharField(db_index=True, editable=False, max_length=64)
        ),
        migrations.AddIndex(
            model_name="proceduretemplateanswer",
            index=models.Index(fields=["company", "reference_group", "-creation_date", "-id"], name="sr_answer_latest_idx"),
        ),
        migrations.AddConstraint(
            model_name="proceduretemplateanswer",
            constraint=models.UniqueConstraint(
                fields=["reference"], condition=models.Q(reference_group=models.F("public_id")), name="sr_answer_initial_reference_unique"
            ),
        ),
        migrations.AddConstraint(
            model_name="proceduretemplateanswer",
            constraint=models.UniqueConstraint(
                fields=["reference_group"], condition=models.Q(status="UNSUBMITTED"), name="sr_answer_one_draft"
            ),
        ),
    ]
