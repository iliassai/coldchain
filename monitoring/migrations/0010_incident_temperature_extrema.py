from django.db import migrations, models
from django.db.models import F, Max, Min, Q


def backfill_trigger_extrema(apps, schema_editor):
    Incident = apps.get_model("monitoring", "Incident")
    Measurement = apps.get_model("monitoring", "Measurement")
    alias = schema_editor.connection.alias
    for incident in Incident.objects.using(alias).filter(
        kind="TEMPERATURE_OUT_OF_RANGE", trigger_measurement__isnull=False
    ).iterator():
        samples = Measurement.objects.using(alias).filter(
            sensor__refrigerator_id=incident.refrigerator_id,
            is_test=incident.is_test,
            test_run_id=incident.test_run_id,
            measured_at__gte=incident.started_at,
        ).filter(
            Q(temperature__lt=F("threshold_policy__min_temperature"))
            | Q(temperature__gt=F("threshold_policy__max_temperature"))
        )
        if incident.resolved_at:
            samples = samples.filter(measured_at__lte=incident.resolved_at)
        extrema = samples.aggregate(minimum=Min("temperature"), maximum=Max("temperature"))
        Incident.objects.using(alias).filter(pk=incident.pk).update(
            minimum_temperature=extrema["minimum"], maximum_temperature=extrema["maximum"]
        )


class Migration(migrations.Migration):
    dependencies = [("monitoring", "0009_allow_silence_incident_without_threshold")]

    operations = [
        migrations.AddField(
            model_name="incident",
            name="minimum_temperature",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=6, null=True),
        ),
        migrations.AddField(
            model_name="incident",
            name="maximum_temperature",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=6, null=True),
        ),
        migrations.RunPython(backfill_trigger_extrema, migrations.RunPython.noop),
    ]
