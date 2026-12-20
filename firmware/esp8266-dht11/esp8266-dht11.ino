#include <ESP8266WiFi.h>
#include <PubSubClient.h>
#include <DHT.h>

#include "secrets.h"

// Wiring/type can be overridden from secrets.h. Defaults: DATA on D4/GPIO2.
// Useful ESP8266 pins: 4 = D2, 5 = D1, 12 = D6, 13 = D7, 14 = D5.
#ifndef DHT_PIN
#define DHT_PIN 2
#endif
#ifndef DHT_TYPE
#define DHT_TYPE DHT11
#endif
// Set DHT_DEBUG to 1 to only print readings every 2 s (no Wi-Fi, no MQTT).
// Use it to validate the wiring before running the full test.
#ifndef DHT_DEBUG
#define DHT_DEBUG 0
#endif

#if DHT_TYPE == DHT11
#define DHT_TYPE_NAME "DHT11"
#elif DHT_TYPE == DHT22
#define DHT_TYPE_NAME "DHT22"
#elif DHT_TYPE == DHT21
#define DHT_TYPE_NAME "DHT21"
#else
#define DHT_TYPE_NAME "DHT (unknown type)"
#endif

DHT dht(DHT_PIN, DHT_TYPE);
WiFiClient wifiClient;
PubSubClient mqttClient(wifiClient);

const unsigned long SAMPLE_INTERVAL_MS = 20UL * 60UL * 1000UL;
const unsigned long WIFI_CONNECT_TIMEOUT_MS = 20000UL;
const unsigned long MQTT_RETRY_MS = 5000UL;
const unsigned long DHT_RETRY_MS = 2000UL;
const size_t MAX_MQTT_PAYLOAD_BYTES = 512;

unsigned long lastSampleAt = 0;
bool hasSampled = false;
bool wifiAttemptActive = false;
bool wifiWasConnected = false;
unsigned long wifiAttemptStartedAt = 0;
unsigned long nextMqttAttemptAt = 0;
unsigned long nextDhtAttemptAt = 0;
unsigned long dhtFailureCount = 0;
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

bool readDht(float &temperature, float &humidity) {
  humidity = dht.readHumidity();
  temperature = dht.readTemperature();
  return !isnan(temperature) && !isnan(humidity);
}

void printDhtHelp() {
  Serial.println("  Check the wiring: DATA on the configured pin, VCC on 3V3 (5V for a module),");
  Serial.println("  common GND, a 10k pull-up between VCC and DATA for a bare sensor,");
  Serial.println("  and that DHT_TYPE matches the sensor (DHT11 vs DHT22).");
}

void printDhtSample(const char *prefix, float temperature, float humidity) {
  Serial.print(prefix);
  Serial.print(temperature, 1);
  Serial.print(" C, ");
  Serial.print(humidity, 1);
  Serial.println(" %RH");
}

const char *wifiStatusName(int status) {
  switch (status) {
    case WL_IDLE_STATUS:
      return "idle";
    case WL_NO_SSID_AVAIL:
      return "SSID not found";
    case WL_SCAN_COMPLETED:
      return "scan completed";
    case WL_CONNECTED:
      return "connected";
    case WL_CONNECT_FAILED:
      return "connect failed";
    case WL_CONNECTION_LOST:
      return "connection lost";
    case WL_DISCONNECTED:
      return "disconnected";
    default:
      return "unknown";
  }
}

void configureWifi() {
  // Avoid rewriting the credentials to flash on every WiFi.begin().
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.setSleepMode(WIFI_NONE_SLEEP);
}

void connectWifi() {
  if (WiFi.status() == WL_CONNECTED) {
    return;
  }

  const unsigned long now = millis();
  // Do not restart an attempt that is still in progress: calling WiFi.begin()
  // again aborts the association and makes the connection never complete.
  if (wifiAttemptActive && now - wifiAttemptStartedAt < WIFI_CONNECT_TIMEOUT_MS) {
    return;
  }

  wifiAttemptActive = true;
  wifiAttemptStartedAt = now;
  Serial.print("Wi-Fi connecting to ");
  Serial.print(WIFI_SSID);
  Serial.print(" (status: ");
  Serial.print(wifiStatusName(WiFi.status()));
  Serial.println(")");
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
}

void reportWifiState() {
  const bool connected = WiFi.status() == WL_CONNECTED;
  if (connected && !wifiWasConnected) {
    wifiAttemptActive = false;
    Serial.print("Wi-Fi connected: IP=");
    Serial.print(WiFi.localIP());
    Serial.print(" RSSI=");
    Serial.print(WiFi.RSSI());
    Serial.println(" dBm");
  } else if (!connected && wifiWasConnected) {
    mqttClient.disconnect();
    Serial.print("Wi-Fi lost (status: ");
    Serial.print(wifiStatusName(WiFi.status()));
    Serial.println("); waiting before reconnecting.");
  }
  wifiWasConnected = connected;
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
  float temperature = 0;
  float humidity = 0;

  if (!readDht(temperature, humidity)) {
    dhtFailureCount += 1;
    Serial.print("DHT read failed (attempt ");
    Serial.print(dhtFailureCount);
    Serial.print(", ");
    Serial.print(DHT_TYPE_NAME);
    Serial.print(" on GPIO");
    Serial.print(DHT_PIN);
    Serial.println("); skipping publish.");
    if (dhtFailureCount == 3) {
      printDhtHelp();
    }
    return false;
  }

  dhtFailureCount = 0;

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
  delay(1000);

  Serial.println();
  Serial.print("DHT sensor: ");
  Serial.print(DHT_TYPE_NAME);
  Serial.print(" on GPIO");
  Serial.println(DHT_PIN);

#if DHT_DEBUG
  Serial.println("DHT_DEBUG=1: printing readings every 2 s (Wi-Fi/MQTT disabled).");
  while (true) {
    float debugTemperature = 0;
    float debugHumidity = 0;
    if (readDht(debugTemperature, debugHumidity)) {
      printDhtSample("DHT ok: ", debugTemperature, debugHumidity);
    } else {
      Serial.println("DHT read failed.");
      printDhtHelp();
    }
    delay(2000);
  }
#else
  float bootTemperature = 0;
  float bootHumidity = 0;
  if (readDht(bootTemperature, bootHumidity)) {
    printDhtSample("DHT ok at boot: ", bootTemperature, bootHumidity);
  } else {
    Serial.println("DHT read failed at boot; retrying every 2 s once MQTT is connected.");
    printDhtHelp();
  }
  nextDhtAttemptAt = millis() + DHT_RETRY_MS;
#endif

  if (!isValidConfig()) {
    Serial.println("Fix secrets.h and reset the board.");
    while (true) {
      delay(1000);
    }
  }

  measurementTopic = String("coldchain/v1/refrigerators/") + REFRIGERATOR_UUID + "/measurements";
  mqttClient.setServer(MQTT_HOST, MQTT_PORT);
  mqttClient.setBufferSize(MAX_MQTT_PAYLOAD_BYTES + 64);

  configureWifi();
  connectWifi();
}

void loop() {
  reportWifiState();
  if (WiFi.status() != WL_CONNECTED) {
    connectWifi();
  } else {
    connectMqtt();
  }

  mqttClient.loop();

  const unsigned long now = millis();
  const bool sampleDue = !hasSampled || (now - lastSampleAt >= SAMPLE_INTERVAL_MS);
  if (sampleDue && mqttClient.connected() && now >= nextDhtAttemptAt) {
    if (publishMeasurement()) {
      lastSampleAt = now;
      hasSampled = true;
    } else {
      nextDhtAttemptAt = now + DHT_RETRY_MS;
    }
  }

  delay(250);
}
