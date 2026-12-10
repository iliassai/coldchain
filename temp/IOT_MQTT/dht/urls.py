from django.urls import path
from .views import dht_list, led_command, dashboard, dht_json,led_on, led_off

urlpatterns = [
    path('dht/', dht_list),
    path('led/<str:device_id>/', led_command),
    path("dashboard/", dashboard),
    path("dht/json/", dht_json),
    path("led/on/", led_on),
    path("led/off/", led_off),
    path("data/", dht_json),
    path("led/", led_command),
]
