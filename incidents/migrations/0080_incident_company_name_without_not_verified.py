from django.db import migrations

# "Not verified" as the locale files translated it when it was stored with the name. Frozen here:
# the migration must strip what was written then, whatever the translations become.
NOT_VERIFIED = ("Not verified", "Non vérifié", "Niet geverifieerd", "Nicht verifiziert")


def strip_not_verified(apps, schema_editor):
    """The mark is now added when the name is displayed, in the reader's language."""
    Incident = apps.get_model("incidents", "Incident")
    for label in NOT_VERIFIED:
        suffix = f" ({label})"
        for incident in Incident.objects.filter(company_name__endswith=suffix).only("pk", "company_name"):
            incident.company_name = incident.company_name.removesuffix(suffix)
            incident.save(update_fields=["company_name"])


def restore_not_verified(apps, schema_editor):
    Incident = apps.get_model("incidents", "Incident")
    for incident in Incident.objects.filter(is_awaiting_assignment=True).only("pk", "company_name"):
        incident.company_name = f"{incident.company_name} (Not verified)"[:100]
        incident.save(update_fields=["company_name"])


class Migration(migrations.Migration):
    dependencies = [
        ("incidents", "0079_incident_is_awaiting_assignment"),
    ]

    operations = [
        migrations.RunPython(strip_not_verified, restore_not_verified),
    ]
