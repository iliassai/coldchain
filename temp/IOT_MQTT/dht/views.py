from .serializers import Dht11Serializer
from .models import Dht11
from django.utils.timezone import localtime
from rest_framework.decorators import api_view
from rest_framework.response import Response
from django.shortcuts import render
import paho.mqtt.publish as publish
from django.conf import settings
from django.http import JsonResponse

@api_view(['GET'])
def dht_list(request):
    data = Dht11.objects.all().order_by('-dt')
    serializer = Dht11Serializer(data, many=True)
    return Response(serializer.data)

@api_view(['POST'])
def led_command(request, device_id):
    state = request.data.get("state", "").upper()
    if state not in ["ON", "OFF"]:
        return Response({"error": "state doit être ON ou OFF"}, status=400)

    topic = settings.MQTT_TOPIC_LED_FMT.format(device_id=device_id)

    publish.single(
        topic,
        payload=state,
        hostname=settings.MQTT_HOST,
        port=settings.MQTT_PORT,
        qos=1,
        retain=True
    )
    return Response({"device": device_id, "etat": state})


def dashboard(request):
    return render(request, "dht/dashboard.html")

@api_view(["GET"])
def dht_json(request):
    qs = Dht11.objects.all().order_by("-dt")
    latest = qs.first()
    last = qs[:50]

    def fmt(obj):
      return {
        "temp": obj.temp,
        "hum": obj.hum,
        "dt": localtime(obj.dt).strftime("%Y-%m-%d %H:%M:%S")
      }

    return Response({
      "latest": fmt(latest) if latest else None,
      "last": [fmt(x) for x in last]
    })


def led_on(request):
    publish.single(
        "devices/esp8266-001/cmd/led",
        payload="ON",
        hostname=settings.MQTT_HOST,
        port=settings.MQTT_PORT
    )
    return JsonResponse({"status": "LED ON envoyé"})

def led_off(request):
    publish.single(
        "devices/esp8266-001/cmd/led",
        payload="OFF",
        hostname=settings.MQTT_HOST,
        port=settings.MQTT_PORT
    )
    return JsonResponse({"status": "LED OFF envoyé"})
from django.http import JsonResponse
import paho.mqtt.publish as publish

def led_command(request):
    cmd = request.GET.get("cmd")

    if cmd in ["ON", "OFF"]:
        publish.single(
            topic="devices/esp8266-001/cmd/led",
            payload=cmd,
            hostname="127.0.0.1",
            port=1883
        )
        return JsonResponse({"status": "ok", "cmd": cmd})

    return JsonResponse({"status": "error"})
