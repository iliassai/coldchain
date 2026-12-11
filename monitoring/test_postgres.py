from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.db import IntegrityError, close_old_connections, connection, connections, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from .models import Incident, Measurement, Sensor
from .services import record_measurement
from .tests import MonitoringFactoryMixin


@skipUnless(connection.vendor == "postgresql", "PostgreSQL integration tests")
class PostgreSQLIngestionTests(MonitoringFactoryMixin, TransactionTestCase):
    reset_sequences = True

    def test_concurrent_abnormal_readings_open_only_one_incident(self):
        refrigerator, sensor, policy = self.make_sensor()
        second_sensor = Sensor.objects.create(refrigerator=refrigerator, name="DHT12")
        barrier = Barrier(2)

        def ingest(sensor_id, external_id):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                record_measurement(
                    sensor_id=sensor_id,
                    external_id=external_id,
                    temperature=12,
                    measured_at=timezone.now(),
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(ingest, sensor.pk, "simultaneous-1"),
                pool.submit(ingest, second_sensor.pk, "simultaneous-2"),
            ]
            for future in futures:
                future.result(timeout=30)

        self.assertEqual(Measurement.objects.count(), 2)
        self.assertEqual(
            Incident.objects.filter(
                refrigerator=refrigerator,
                kind=Incident.Kind.TEMPERATURE_OUT_OF_RANGE,
                status=Incident.Status.OPEN,
            ).count(),
            1,
        )

    def test_database_rejects_measurement_outside_humidity_range(self):
        _, sensor, policy = self.make_sensor()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Measurement.objects.create(
                    sensor=sensor,
                    threshold_policy=policy,
                    external_id="invalid-humidity",
                    temperature=4,
                    humidity=101,
                )
