import { readFile } from "node:fs/promises";
import { networkInterfaces } from "node:os";
import { join } from "node:path";

const root = join(import.meta.dir, "..");
const firmwareSecretsPath = join(root, "firmware/esp8266-dht11/secrets.h");
const envPath = join(root, ".env");
const port = Number(Bun.env.SIMULATOR_PORT ?? 4174);
const bootNonce = crypto.randomUUID().slice(0, 8);
let sequence = 0;
const startedAt = Date.now();

function parseEnv(text: string) {
  return Object.fromEntries(text.split(/\r?\n/).flatMap((line) => {
    const match = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$/);
    return match ? [[match[1], match[2].replace(/^(['"])(.*)\1$/, "$2")]] : [];
  }));
}

function firmwareValue(source: string, name: string) {
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = source.match(new RegExp(`^\\s*#define\\s+${escaped}\\s+(.+?)\\s*$`, "m"));
  if (!match) return undefined;
  return match[1].trim().replace(/^"(.*)"$/, "$1");
}

const [secretsSource, envSource] = await Promise.all([
  readFile(firmwareSecretsPath, "utf8"),
  readFile(envPath, "utf8").catch(() => ""),
]);
const projectEnv = parseEnv(envSource);
const config = {
  // The simulator runs beside Django, so use the backend's broker endpoint first.
  // Firmware may need the computer's LAN IP while local server processes use loopback.
  host: projectEnv.MQTT_BROKER_HOST ?? firmwareValue(secretsSource, "MQTT_HOST") ?? "127.0.0.1",
  port: Number(projectEnv.MQTT_BROKER_PORT ?? firmwareValue(secretsSource, "MQTT_PORT") ?? 1883),
  username: projectEnv.MQTT_USERNAME ?? firmwareValue(secretsSource, "MQTT_USERNAME") ?? "",
  password: projectEnv.MQTT_PASSWORD ?? firmwareValue(secretsSource, "MQTT_PASSWORD") ?? "",
  refrigeratorId: firmwareValue(secretsSource, "REFRIGERATOR_UUID") ?? "",
  topicPrefix: (projectEnv.MQTT_TOPIC_PREFIX ?? "coldchain/v1").replace(/^\/+|\/+$/g, ""),
};

if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(config.refrigeratorId)) {
  throw new Error("REFRIGERATOR_UUID in firmware/esp8266-dht11/secrets.h must be a valid UUID.");
}
if (!config.host || !Number.isInteger(config.port) || config.port < 1 || config.port > 65535) {
  throw new Error("MQTT broker host and port are missing or invalid.");
}
if (!config.username || !config.password) {
  throw new Error("MQTT_USERNAME and MQTT_PASSWORD must be configured in secrets.h or .env.");
}
const topic = `${config.topicPrefix}/refrigerators/${config.refrigeratorId}/measurements`;

const json = (data: unknown, status = 200) => Response.json(data, {
  status,
  headers: { "cache-control": "no-store" },
});

const server = Bun.serve({
  hostname: "0.0.0.0",
  port,
  async fetch(request) {
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/api/config") {
      return json({ refrigeratorId: config.refrigeratorId, topic, broker: `${config.host}:${config.port}` });
    }
    if (request.method === "POST" && url.pathname === "/api/publish") {
      let data: Record<string, unknown>;
      try {
        const raw = await request.text();
        if (raw.length > 2048) return json({ error: "Request too large." }, 413);
        data = JSON.parse(raw);
      } catch {
        return json({ error: "Send a valid JSON object." }, 400);
      }
      const temperature = Number(data.temperature);
      const humidity = Number(data.humidity);
      if (!Number.isFinite(temperature) || temperature < -40 || temperature > 80) {
        return json({ error: "Temperature must be between −40 and 80 °C." }, 400);
      }
      if (!Number.isFinite(humidity) || humidity < 0 || humidity > 100) {
        return json({ error: "Humidity must be between 0 and 100 %RH." }, 400);
      }
      sequence += 1;
      const uptime = Math.floor((Date.now() - startedAt) / 1000);
      const payload = JSON.stringify({
        schema_version: 1,
        idempotency_key: `esp8266-sim-${bootNonce}-${sequence}-${uptime}`,
        temperature: temperature.toFixed(2),
        humidity: humidity.toFixed(2),
      });
      const args = ["-h", config.host, "-p", String(config.port), "-u", config.username, "-P", config.password,
        "-t", topic, "-q", "0", "-m", payload];
      const child = Bun.spawn(["mosquitto_pub", ...args], { stdout: "ignore", stderr: "pipe" });
      const exitCode = await child.exited;
      if (exitCode !== 0) {
        const detail = await new Response(child.stderr).text();
        console.error(`MQTT publish failed (${exitCode}): ${detail.trim()}`);
        return json({ error: `MQTT publish failed: ${detail.trim().slice(0, 240) || "Check the broker connection and Bun server log."}` }, 502);
      }
      return json({ ok: true, temperature: temperature.toFixed(2), humidity: humidity.toFixed(2),
        idempotencyKey: JSON.parse(payload).idempotency_key, sentAt: new Date().toISOString() });
    }
    if (request.method === "GET" && (url.pathname === "/" || url.pathname === "/index.html")) {
      return new Response(Bun.file(join(import.meta.dir, "index.html")), { headers: { "content-type": "text/html; charset=utf-8" } });
    }
    return json({ error: "Not found." }, 404);
  },
});

const lanAddresses = Object.values(networkInterfaces()).flatMap((addresses) =>
  (addresses ?? []).filter((address) => address.family === "IPv4" && !address.internal).map((address) => address.address));
console.log(`Cold Chain sensor simulator listening on http://0.0.0.0:${server.port}`);
for (const address of lanAddresses) console.log(`Open on your phone: http://${address}:${server.port}`);
console.log(`Using MQTT broker ${config.host}:${config.port}`);
console.log(`Publishing to ${topic}`);
