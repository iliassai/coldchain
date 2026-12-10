from django.db import models

class Dht11(models.Model):
    temp = models.FloatField(null=True)
    hum  = models.FloatField(null=True)
    dt   = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"T={self.temp}°C H={self.hum}%"
