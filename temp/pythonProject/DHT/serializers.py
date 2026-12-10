from rest_framework import serializers

from .models import Dht11, Incident


class Dht11Serializer(serializers.ModelSerializer):
    class Meta:
        model = Dht11
        fields = ["id", "temp", "hum", "dt"]


# Compatibilité avec l'ancien nom utilisé dans le projet de départ
DHT11serialize = Dht11Serializer


class IncidentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Incident
        fields = "__all__"
