from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("monitoring", "0010_incident_temperature_extrema")]

    operations = [
        migrations.AlterField(
            model_name="incidentnotification",
            name="escalation_level",
            field=models.PositiveSmallIntegerField(
                choices=[(1, "Technicien"), (2, "Responsable"), (3, "Direction")]
            ),
        ),
    ]
