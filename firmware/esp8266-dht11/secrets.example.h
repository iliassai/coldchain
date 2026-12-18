#pragma once

// Copy this file to secrets.h (gitignored) and fill in your local values.
// Do not commit secrets.h.

// Wi-Fi
#define WIFI_SSID "YourWifiName"
#define WIFI_PASSWORD "YourWifiPassword"

// MQTT broker (private, authenticated broker required)
#define MQTT_HOST "192.168.1.10"
#define MQTT_PORT 1883
#define MQTT_USERNAME "coldchain-device"
#define MQTT_PASSWORD "change-me"

// Refrigerator identity (UUID from Django admin / seed data). This is not a password.
#define REFRIGERATOR_UUID "00000000-0000-0000-0000-000000000000"
