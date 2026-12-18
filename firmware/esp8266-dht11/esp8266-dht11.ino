#include <ESP8266WiFi.h>
#include <PubSubClient.h>
#include <DHT.h>

#include "secrets.h"

#define DHTPIN 2
#define DHTTYPE DHT11

DHT dht(DHTPIN, DHTTYPE);
WiFiClient wifiClient;
PubSubClient mqttClient(wifiClient);

const unsigned long SAMPLE_INTERVAL_MS = 20UL * 60UL * 1000UL;
const unsigned long WIFI_RETRY_MS = 5000UL;
const unsigned long MQTT_RETRY_MS = 5000UL;
const size_t MAX_MQTT_PAYLOAD_BYTES = 512;

unsigned long lastSampleAt = 0;
bool hasSampled = false;
unsigned long nextWifiAttemptAt = 0;
unsigned long nextMqttAttemptAt = 0;
String measurementTopic;
unsigned long sequence = 0;

String jsonEscape(const String &value) {
  String escaped;
  escaped.reserve(value.length() + 8);
  for (size_t index = 0; index < value.length(); index += 1) {
    const char character = value[index];
    switch (character) {
      case '\\':
        escaped += "\\\\";
        break;
      case '"':
        escaped += "\\\"";
        break;
      case '\n':
        escaped += "\\n";
        break;
      case '\r':
        escaped += "\\r";
        break;
      case '\t':
        escaped += "\\t";
        break;
      default:
        escaped += character;
        break;
    }
  }
  return escaped;
}

bool isValidUuid(const char *value) {
  if (strlen(value) != 36) {
    return false;
  }
  for (size_t index = 0; index < 36; index += 1) {
    const char character = value[index];
    const bool dashPosition = index == 8 || index == 13 || index == 18 || index == 23;
    if (dashPosition) {
      if (character != '-') {
        return false;
      }
      continue;
    }
    const bool isHex =
      (character >= '0' && character <= '9') ||
      (character >= 'a' && character <= 'f') ||
      (character >= 'A' && character <= 'F');
    if (!isHex) {
      return false;
    }
  }
  return true;
}

bool isValidConfig() {
  bool valid = true;
  if (strlen(WIFI_SSID) == 0) {
    Serial.println("Config error: WIFI_SSID is required.");
    valid = false;
  }
  if (strlen(MQTT_HOST) == 0) {
    Serial.println("Config error: MQTT_HOST is required.");
    valid = false;
  }
  if (MQTT_PORT <= 0 || MQTT_PORT > 65535) {
    Serial.println("Config error: MQTT_PORT must be between 1 and 65535.");
    valid = false;
  }
  if (strlen(MQTT_USERNAME) == 0) {
    Serial.println("Config error: MQTT_USERNAME is required for the private broker.");
    valid = false;
  }
  if (strlen(MQTT_PASSWORD) == 0) {
    Serial.println("Config error: MQTT_PASSWORD is required for the private broker.");
    valid = false;
  }
  if (!isValidUuid(REFRIGERATOR_UUID)) {
    Serial.println("Config error: REFRIGERATOR_UUID must be a UUID from Django.");
    valid = false;
  }
  return valid;
}

void connectWifi() {
  if (WiFi.status() == WL_CONNECTED || millis() < nextWifiAttemptAt) {
    return;
  }

  Serial.print("Connecting to Wi-Fi: ");
  Serial.println(WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  nextWifiAttemptAt = millis() + WIFI_RETRY_MS;
}

void connectMqtt() {
  if (WiFi.status() != WL_CONNECTED || mqttClient.connected() || millis() < nextMqttAttemptAt) {
    return;
  }

  String clientId = String("coldchain-") + String(ESP.getChipId(), HEX);
  Serial.print("Connecting to MQTT broker as ");
  Serial.println(clientId);

  const bool connected = mqttClient.connect(
    clientId.c_str(),
    MQTT_USERNAME,
    MQTT_PASSWORD
  );
  if (connected) {
    Serial.println("MQTT connected.");
    return;
  }

  Serial.print("MQTT connect failed, rc=");
  Serial.println(mqttClient.state());
  nextMqttAttemptAt = millis() + MQTT_RETRY_MS;
}

bool publishMeasurement() {
  const float humidity = dht.readHumidity();
  const float temperature = dht.readTemperature();

  if (isnan(humidity) || isnan(temperature)) {
    Serial.println("DHT read failed; skipping publish.");
    return false;
  }

  sequence += 1;
  const unsigned long uptimeSeconds = millis() / 1000UL;

  // ISO measured_at is added by the backend when omitted; the idempotency key
  // keeps retries/restarts from creating duplicate measurements.
  String payload = "{";
  payload += "\"schema_version\":1,";
  payload += "\"idempotency_key\":\"esp8266-";
  payload += String(ESP.getChipId(), HEX);
  payload += "-";
  payload += String(sequence);
  payload += "-";
  payload += String(uptimeSeconds);
  payload += "\",";
  payload += "\"temperature\":";
  payload += String(temperature, 2);
  payload += ",";
  payload += "\"humidity\":";
  payload += String(humidity, 2);
  payload += "}";

  if (payload.length() > MAX_MQTT_PAYLOAD_BYTES) {
    Serial.println("Payload too large; skipping publish.");
    return false;
  }

  Serial.print("Publishing to ");
  Serial.print(measurementTopic);
  Serial.print(": ");
  Serial.println(payload);

  const bool published = mqttClient.publish(measurementTopic.c_str(), payload.c_str(), false);
  if (!published) {
    Serial.println("MQTT publish failed.");
  }
  return published;
}

void setup() {
  Serial.begin(115200);
  delay(200);
  dht.begin();

  if (!isValidConfig()) {
    Serial.println("Fix secrets.h and reset the board.");
    while (true) {
      delay(1000);
    }
  }

  measurementTopic = String("coldchain/v1/refrigerators/") + REFRIGERATOR_UUID + "/measurements";
  mqttClient.setServer(MQTT_HOST, MQTT_PORT);
  mqttClient.setBufferSize(MAX_MQTT_PAYLOAD_BYTES + 64);

  connectWifi();
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    connectWifi();
  } else {
    connectMqtt();
  }

  mqttClient.loop();

  const unsigned long now = millis();
  const bool sampleDue = !hasSampled || (now - lastSampleAt >= SAMPLE_INTERVAL_MS);
  if (sampleDue && mqttClient.connected()) {
    if (publishMeasurement()) {
      lastSampleAt = now;
      hasSampled = true;
    }
  }

  delay(250);
}
