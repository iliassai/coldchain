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

// DHT sensor (optional: the sketch defaults to DHT11 on GPIO2 = D4).
// ESP8266 pin numbers: D1=5, D2=4, D5=14, D6=12, D7=13, D4=2.
// Use DHT22 if you have an AM2302/DHT22 module instead of a DHT11.
#define DHT_PIN 2
#define DHT_TYPE DHT11
// Set to 1 to only test the sensor: prints a reading every 2 s, no Wi-Fi/MQTT.
#define DHT_DEBUG 0

// Refrigerator identity (UUID from Django admin / seed data). This is not a password.
#define REFRIGERATOR_UUID "00000000-0000-0000-0000-000000000000"
