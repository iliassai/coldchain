from django.db import migrations, models
from django.db.models import Count, Q


def ensure_open_incidents_are_unique(apps, schema_editor):
    Incident = apps.get_model("monitoring", "Incident")
    duplicates = []
    for queryset, fields in (
        (Incident.objects.filter(status="OPEN", is_test=False), ("refrigerator_id",)),
        (
            Incident.objects.filter(status="OPEN", is_test=True, test_run_id__isnull=False),
            ("refrigerator_id", "test_run_id"),
        ),
        (
            Incident.objects.filter(status="OPEN", is_test=True, test_run_id__isnull=True),
            ("refrigerator_id",),
        ),
    ):
        duplicates.extend(
            list(queryset.values(*fields).annotate(total=Count("id")).filter(total__gt=1))
        )
    if duplicates:
        raise RuntimeError(
            "Cannot enforce one open incident per refrigerator: existing open incidents "
            f"need review first ({duplicates}). No incident data was changed."
        )


class Migration(migrations.Migration):
    dependencies = [("monitoring", "0007_remove_incident_one_open_incident_per_fridge_kind_and_more")]

    operations = [
        migrations.RunPython(ensure_open_incidents_are_unique, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name="incident",
            name="one_open_temperature_incident_per_fridge",
        ),
        migrations.RemoveConstraint(
            model_name="incident",
            name="one_open_silence_incident_per_sensor",
        ),
        migrations.AddConstraint(
            model_name="incident",
            constraint=models.UniqueConstraint(
                condition=Q(is_test=False, status="OPEN"),
                fields=("refrigerator",),
                name="one_open_live_incident_per_fridge",
            ),
        ),
        migrations.AddConstraint(
            model_name="incident",
            constraint=models.UniqueConstraint(
                condition=Q(is_test=True, status="OPEN", test_run_id__isnull=False),
                fields=("refrigerator", "test_run_id"),
                name="one_open_test_incident_per_run",
            ),
        ),
        migrations.AddConstraint(
            model_name="incident",
            constraint=models.UniqueConstraint(
                condition=Q(is_test=True, status="OPEN", test_run_id__isnull=True),
                fields=("refrigerator",),
                name="one_open_test_incident_without_run",
            ),
        ),
    ]
