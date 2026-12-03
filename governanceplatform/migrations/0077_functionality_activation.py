from django.db import migrations, models

# Frozen here: the roles reaching incident notification when it became a functionality.
INCIDENTS_ROLES = ["RegulatorAdmin", "RegulatorUser", "OperatorAdmin", "OperatorUser", "IncidentUser", "ObserverAdmin", "ObserverUser"]
INCIDENTS_NAMES = {
    "en": "Incident notification",
    "fr": "Notification d'incident",
    "nl": "Incidentmelding",
    "de": "Vorfallmeldung",
}

# Frozen here: the texts the homepage cards showed before the description moved to the database.
DESCRIPTIONS = {
    "incidents": {
        "en": "Report cybersecurity incidents to the competent authority",
        "fr": "Signaler les incidents de cybersécurité à l'autorité compétente",
        "nl": "Cyberbeveiligingsincidenten melden aan de bevoegde autoriteit",
        "de": "Melden Sie Cybersicherheitsvorfälle der zuständigen Behörde",
    },
    "securityobjectives": {
        "en": "A self-assessment module to fulfill security objectives evaluation and provide evidences for security measures in place",
        "fr": "Un module d'auto-évaluation pour évaluer les objectifs de sécurité et fournir les évidences concernant les mesures en place",
        "nl": "Een zelfbeoordelingsmodule om te voldoen aan de evaluatie van de beveiligingsdoelstellingen en bewijs te leveren "
        "voor de genomen beveiligingsmaatregelen",
        "de": "Ein Modul für die Selbstbewertung der Sicherheitsziele zu erfüllen und die Nachweise für die getroffenen "
        "Sicherheitsmaßnahmen zu liefern",
    },
    "reporting": {
        "en": "Generate annual reports from the security objectives and risk analysis towards informed governance.",
        "fr": "Générer les rapports annuels à partir des objectifs de sécurité et des analyses de risques dans l'optique d'une "
        "gouvernance éclairée.",
        "nl": "Jaarlijkse rapporten opstellen op basis van de beveiligingsdoelstellingen en risicoanalyse, voor een weloverwogen bestuur.",
        "de": "Erstellen Sie Jahresberichte auf der Grundlage der Sicherheitsziele und Risikoanalysen, um eine informierte "
        "Sicherheitsführung zu erreichen.",
    },
    "selfregistration": {
        "en": "Submit self-registration, notification or authorisation requests to a regulator.",
    },
}


def create_incidents_functionality(apps, schema_editor):
    """Incident notification was reachable by every role; keep it so after it becomes a functionality."""
    Functionality = apps.get_model("governanceplatform", "Functionality")
    FunctionalityTranslation = apps.get_model("governanceplatform", "FunctionalityTranslation")
    Group = apps.get_model("auth", "Group")

    functionality, created = Functionality.objects.get_or_create(type="incidents", defaults={"is_active": True})
    if created:
        FunctionalityTranslation.objects.bulk_create(
            FunctionalityTranslation(master=functionality, language_code=language, name=name) for language, name in INCIDENTS_NAMES.items()
        )
    # A fresh database has no groups yet; the application creates them on demand the same way.
    functionality.roles.add(*(Group.objects.get_or_create(name=role)[0] for role in INCIDENTS_ROLES))


def delete_incidents_functionality(apps, schema_editor):
    apps.get_model("governanceplatform", "Functionality").objects.filter(type="incidents").delete()
    # The delete leaves deferred foreign-key checks pending, and PostgreSQL refuses the column drops
    # that follow in this same transaction until they have run.
    schema_editor.execute("SET CONSTRAINTS ALL IMMEDIATE")


def fill_descriptions(apps, schema_editor):
    """Only the languages a functionality already has a name in: a translation without a name would show an empty label."""
    FunctionalityTranslation = apps.get_model("governanceplatform", "FunctionalityTranslation")
    for translation in FunctionalityTranslation.objects.filter(master__type__in=DESCRIPTIONS, description="").select_related("master"):
        description = DESCRIPTIONS[translation.master.type].get(translation.language_code)
        if description:
            translation.description = description
            translation.save(update_fields=["description"])


class Migration(migrations.Migration):
    dependencies = [
        ("governanceplatform", "0076_userpreference"),
    ]

    operations = [
        migrations.AddField(
            model_name="functionality",
            name="is_active",
            field=models.BooleanField(default=True, verbose_name="Active"),
        ),
        migrations.AlterField(
            model_name="observer",
            name="functionalities",
            field=models.ManyToManyField(
                blank=True,
                limit_choices_to=models.Q(("type__in", {"incidents"}), _negated=True),
                to="governanceplatform.functionality",
                verbose_name="Functionalities",
            ),
        ),
        migrations.AlterField(
            model_name="regulator",
            name="functionalities",
            field=models.ManyToManyField(
                blank=True,
                limit_choices_to=models.Q(("type__in", {"incidents"}), _negated=True),
                to="governanceplatform.functionality",
                verbose_name="Functionalities",
            ),
        ),
        migrations.AddField(
            model_name="functionalitytranslation",
            name="description",
            field=models.TextField(blank=True, default="", verbose_name="Description"),
        ),
        migrations.RunPython(create_incidents_functionality, delete_incidents_functionality),
        # Going back drops the description column, and the texts with it.
        migrations.RunPython(fill_descriptions, migrations.RunPython.noop),
    ]
