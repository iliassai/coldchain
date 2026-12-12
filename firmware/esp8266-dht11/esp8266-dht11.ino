#include <ESP8266WiFi.h>
#include <PubSubClient.h>
#include <DHT.h>
#include <time.h>

#include "secrets.h"

#define DHTPIN D2
#define DHTTYPE DHT11

DHT dht(DHTPIN, DHTTYPE);
WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);

// Production sampling interval from the project requirements.
// For short bench tests, temporarily change this to 10000UL.
const unsigned long SAMPLE_INTERVAL_MS = 20UL * 60UL * 1000UL;
const unsigned long RETRY_INTERVAL_MS = 15UL * 1000UL;
const unsigned long DHT_RETRY_INTERVAL_MS = 5UL * 1000UL;
const unsigned long WIFI_RETRY_MS = 15UL * 1000UL;
const unsigned long TIME_SYNC_RETRY_MS = 60UL * 1000UL;
const unsigned long MQTT_RETRY_MIN_MS = 2UL * 1000UL;
const unsigned long MQTT_RETRY_MAX_MS = 60UL * 1000UL;
const float TEMP_TEST_OFFSET = 10.0;
const bool ENABLE_TEMP_TEST_OFFSETS = false;

uint32_t bootNonce = 0;
uint32_t postCount = 0;

bool hasPendingReading = false;
String pendingPayload;
String pendingSampleId;
String measurementTopic;

bool hasSampled = false;
unsigned long lastSampleAt = 0;
unsigned long lastSampleAttemptAt = 0;
unsigned long lastPublishAttemptAt = 0;
unsigned long lastWifiAttemptAt = 0;
unsigned long lastMqttAttemptAt = 0;
unsigned long lastTimeSyncAttemptAt = 0;
unsigned long mqttRetryDelay = MQTT_RETRY_MIN_MS;
bool timeSyncStarted = false;

void connectToWiFi() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  Serial.print("\nConnecting to Wi-Fi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }

  Serial.println("\nWi-Fi connected");
  Serial.print("ESP8266 IP: ");
  Serial.println(WiFi.localIP());

  // ESP.random() is used after Wi-Fi is active to create a per-boot ID.
  bootNonce = ESP.random();
}

void maintainWiFi() {
  if (WiFi.status() == WL_CONNECTED) {
    return;
  }
  if (millis() - lastWifiAttemptAt < WIFI_RETRY_MS) {
    return;
  }

  lastWifiAttemptAt = millis();
  Serial.println("Wi-Fi disconnected; reconnecting");
  WiFi.reconnect();
}

bool timeIsValid() {
  return time(nullptr) > 1700000000;
}

void startTimeSync() {
  // NTP is required so measured_at is a real UTC timestamp, not 1970.
  configTime(0, 0, "pool.ntp.org", "time.nist.gov");
  lastTimeSyncAttemptAt = millis();
  timeSyncStarted = true;
}

void maintainTime() {
  if (timeIsValid()) {
    return;
  }
  if (!timeSyncStarted || millis() - lastTimeSyncAttemptAt >= TIME_SYNC_RETRY_MS) {
    startTimeSync();
  }
}

void maintainMqtt() {
  if (WiFi.status() != WL_CONNECTED) {
    return;
  }
  if (mqtt.connected()) {
    mqttRetryDelay = MQTT_RETRY_MIN_MS;
    return;
  }
  if (millis() - lastMqttAttemptAt < mqttRetryDelay) {
    return;
  }

  lastMqttAttemptAt = millis();
  String clientId = String("coldchain-esp8266-") + String(ESP.getChipId(), HEX);

  Serial.print("Connecting to MQTT... ");
  if (mqtt.connect(clientId.c_str(), MQTT_USERNAME, MQTT_PASSWORD)) {
    Serial.println("connected");
    mqttRetryDelay = MQTT_RETRY_MIN_MS;
  } else {
    Serial.print("failed, rc=");
    Serial.println(mqtt.state());
    mqttRetryDelay *= 2;
    if (mqttRetryDelay > MQTT_RETRY_MAX_MS) {
      mqttRetryDelay = MQTT_RETRY_MAX_MS;
    }
  }
}

void createPendingReading() {
  if (!timeIsValid()) {
    Serial.println("Time not synced; cannot timestamp the reading yet");
    return;
  }

  float temperature = dht.readTemperature();
  float humidity = dht.readHumidity();

  if (isnan(temperature) || isnan(humidity)) {
    Serial.println("DHT11 read failed");
    return;
  }

  postCount++;
  float postedTemperature = temperature;

  // Test-only values to exercise temperatures outside the configured range.
  if (ENABLE_TEMP_TEST_OFFSETS) {
    if (postCount % 5 == 0) {
      postedTemperature += TEMP_TEST_OFFSET;
      Serial.println("Test offset applied (+)");
    } else if (postCount % 3 == 0) {
      postedTemperature -= TEMP_TEST_OFFSET * 2;
      Serial.println("Test offset applied (-)");
    }
  }

  char timestamp[21];
  time_t now = time(nullptr);
  struct tm timeinfo;
  gmtime_r(&now, &timeinfo);
  strftime(timestamp, sizeof(timestamp), "%Y-%m-%dT%H:%M:%SZ", &timeinfo);

  // Keep the counter increasing; resetting it could reuse a key in this boot.
  pendingSampleId = String("esp8266-") + String(ESP.getChipId(), HEX) + "-" +
                    String(bootNonce, HEX) + "-" + String(postCount);
  pendingPayload = String("{\"schema_version\":1,\"idempotency_key\":\"") + pendingSampleId +
                   "\",\"measured_at\":\"" + timestamp +
                   "\",\"temperature\":" + String(postedTemperature, 1) +
                   ",\"humidity\":" + String(humidity, 1) + "}";
  hasPendingReading = true;

  Serial.println("Payload queued: " + pendingPayload);
  Serial.println("Idempotency key: " + pendingSampleId);
}

bool publishPendingReading() {
  if (!mqtt.connected()) {
    return false;
  }

  // shortcut: PubSubClient publishes QoS 0. The stable idempotency key makes
  // retries safe; move to a QoS 1 client if broker-level delivery proof is required.
  bool published = mqtt.publish(measurementTopic.c_str(), pendingPayload.c_str(), false);
  Serial.print("MQTT publish: ");
  Serial.println(published ? "sent" : "failed");
  return published;
}

void setup() {
  Serial.begin(115200);
  delay(200);

  dht.begin();
  connectToWiFi();

  measurementTopic = String("coldchain/v1/sensors/") + SENSOR_UUID + "/measurements";
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setBufferSize(512);
  mqtt.setKeepAlive(60);
  mqtt.setSocketTimeout(10);

  startTimeSync();
  Serial.print("Waiting for NTP time");
  for (int i = 0; i < 30 && !timeIsValid(); i++) {
    delay(500);
    Serial.print(".");
  }
  Serial.println();
  if (!timeIsValid()) {
    Serial.println("NTP time not ready; will retry before sampling");
  }

  Serial.println("Publish topic: " + measurementTopic);
}

void loop() {
  maintainWiFi();
  maintainTime();
  maintainMqtt();
  mqtt.loop();

  if (hasPendingReading) {
    if (lastPublishAttemptAt == 0 || millis() - lastPublishAttemptAt >= RETRY_INTERVAL_MS) {
      lastPublishAttemptAt = millis();
      if (publishPendingReading()) {
        hasPendingReading = false;
        hasSampled = true;
        lastSampleAt = millis();
        Serial.println("Reading accepted");
      }
    }
    return;
  }

  if (!timeIsValid() || !mqtt.connected()) {
    return;
  }
  if (hasSampled && millis() - lastSampleAt < SAMPLE_INTERVAL_MS) {
    return;
  }
  if (lastSampleAttemptAt != 0 && millis() - lastSampleAttemptAt < DHT_RETRY_INTERVAL_MS) {
    return;
  }

  lastSampleAttemptAt = millis();
  createPendingReading();
}
