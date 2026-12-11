import django.db.models.deletion
from django.db import migrations, models
from django.db.models import OuterRef, Subquery


def populate_log_group(apps, schema_editor):
    LogStandardAnswer = apps.get_model("securityobjectives", "LogStandardAnswer")
    StandardAnswer = apps.get_model("securityobjectives", "StandardAnswer")
    LogStandardAnswer.objects.filter(group__isnull=True, standard_answer__isnull=False).update(
        group=Subquery(StandardAnswer.objects.filter(pk=OuterRef("standard_answer_id")).values("group_id")[:1])
    )


class Migration(migrations.Migration):
    dependencies = [
        ("securityobjectives", "0051_alter_public_id_unique"),
    ]

    operations = [
        migrations.AddField(
            model_name="logstandardanswer",
            name="group",
            field=models.ForeignKey(
                default=None,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="logs",
                to="securityobjectives.standardanswergroup",
            ),
        ),
        # Reversing the AddField drops the column, so there is nothing to undo here.
        migrations.RunPython(populate_log_group, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="logstandardanswer",
            name="standard_answer",
            field=models.ForeignKey(
                default=None,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                to="securityobjectives.standardanswer",
            ),
        ),
    ]
