import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("monitoring", "0008_refrigerator_wide_incidents")]

    operations = [
        migrations.AlterField(
            model_name="incident",
            name="threshold_policy",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="incidents",
                to="monitoring.thresholdpolicy",
            ),
        ),
    ]
