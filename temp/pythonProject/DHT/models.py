from django.db import models


class Dht11(models.Model):
    temp = models.FloatField(null=True, blank=True)
    hum = models.FloatField(null=True, blank=True)
    dt = models.DateTimeField(auto_now_add=True, null=True)

    class Meta:
        ordering = ["-dt"]

    def __str__(self):
        return f"{self.dt} -> T={self.temp}°C, H={self.hum}%"


class Incident(models.Model):
    """Incident de température hors plage (2-8°C)."""

    start_at = models.DateTimeField(auto_now_add=True)
    end_at = models.DateTimeField(null=True, blank=True)
    is_open = models.BooleanField(default=True)

    counter = models.IntegerField(default=0)
    max_temp = models.FloatField(null=True, blank=True)

    # Opérateur 1
    op1_ack = models.BooleanField(default=False)
    op1_comment = models.TextField(blank=True, default="")
    op1_saved_at = models.DateTimeField(null=True, blank=True)

    # Opérateur 2
    op2_ack = models.BooleanField(default=False)
    op2_comment = models.TextField(blank=True, default="")
    op2_saved_at = models.DateTimeField(null=True, blank=True)

    # Opérateur 3
    op3_ack = models.BooleanField(default=False)
    op3_comment = models.TextField(blank=True, default="")
    op3_saved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-start_at"]

    def __str__(self):
        status = "OUVERT" if self.is_open else "FERMÉ"
        return f"Incident #{self.id} ({status}) counter={self.counter}"
