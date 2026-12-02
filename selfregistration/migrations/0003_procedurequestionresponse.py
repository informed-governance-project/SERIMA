import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("selfregistration", "0002_proceduretemplateanswer"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ProcedureQuestionResponse",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("payload", models.JSONField(default=dict)),
                ("creation_date", models.DateTimeField(auto_now_add=True)),
                ("last_update", models.DateTimeField(auto_now=True)),
                ("creator_name", models.CharField(max_length=255)),
                ("company_name", models.CharField(max_length=64)),
                (
                    "created_by",
                    models.ForeignKey(
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="created_procedure_question_responses",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "placement",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="responses",
                        to="selfregistration.proceduretemplatequestionplacement",
                    ),
                ),
                (
                    "procedure_answer",
                    models.ForeignKey(
                        db_column="procedure_answer_public_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="question_responses",
                        to="selfregistration.proceduretemplateanswer",
                        to_field="public_id",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("procedure_answer", "placement"), name="sr_unique_response_per_placement"),
                ],
            },
        ),
    ]
