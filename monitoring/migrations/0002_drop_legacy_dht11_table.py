from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("monitoring", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL('DROP TABLE IF EXISTS "DHT_dht11"'),
    ]
