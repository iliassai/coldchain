#pragma once

// Copy this file to secrets.h and replace every placeholder.
// Do not commit secrets.h.
const char* WIFI_SSID = "YOUR_WIFI_NAME";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// Private MQTT broker on the same trusted network as the ESP8266.
// Use the broker computer's LAN IP, never localhost/127.0.0.1.
const char* MQTT_HOST = "192.168.1.50";
const int MQTT_PORT = 1883;
const char* MQTT_USERNAME = "coldchain-device";
const char* MQTT_PASSWORD = "CHANGE_ME";

// Sensor UUID from Django admin. This is the topic identity, not a password.
const char* SENSOR_UUID = "PASTE_SENSOR_UUID_HERE";
