import logging
import signal
import time

from django.core.management.base import BaseCommand, CommandError

from monitoring.mqtt import MqttConfig, handle_message

logger = logging.getLogger("coldchain.mqtt")


class Command(BaseCommand):
    help = "Run the long-lived MQTT subscriber that ingests refrigerator measurements."

    def handle(self, *args, **options):
        import paho.mqtt.client as mqtt

        try:
            config = MqttConfig.from_env()
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        self._configure_logging()
        stats = {"accepted": 0, "duplicate": 0, "rejected": 0}
        running = True

        def stop(signum, frame):
            nonlocal running
            running = False

        signal.signal(signal.SIGINT, stop)
        signal.signal(signal.SIGTERM, stop)

        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=config.client_id)
        if config.username:
            client.username_pw_set(config.username, config.password)
        if config.use_tls:
            client.tls_set()
        client.reconnect_delay_set(
            min_delay=config.reconnect_min_delay, max_delay=config.reconnect_max_delay
        )

        def on_connect(client, userdata, flags, reason_code, properties):
            if reason_code.is_failure:
                logger.error("MQTT connection refused: %s", reason_code)
                return
            logger.info(
                "Connected to %s:%s; subscribing to %s",
                config.host,
                config.port,
                config.subscription_topic,
            )
            client.subscribe(config.subscription_topic, qos=1)

        def on_disconnect(client, userdata, disconnect_flags, reason_code, properties):
            logger.warning("MQTT disconnected (%s); reconnecting with backoff.", reason_code)

        def on_message(client, userdata, message):
            result = handle_message(
                message.topic, message.payload, topic_prefix=config.topic_prefix
            )
            if result.status == "rejected":
                stats["rejected"] += 1
                logger.warning(
                    "Rejected MQTT message on %s: %s (%s)",
                    message.topic,
                    result.code,
                    result.detail,
                )
                return
            stats[result.status] += 1
            logger.info(
                "MQTT %s on %s: measurement=%s",
                result.status,
                message.topic,
                result.measurement_id,
            )

        client.on_connect = on_connect
        client.on_disconnect = on_disconnect
        client.on_message = on_message

        logger.info(
            "Starting MQTT ingestion adapter for %s:%s (tls=%s, anonymous=%s)",
            config.host,
            config.port,
            config.use_tls,
            config.allow_anonymous,
        )
        client.connect_async(config.host, config.port, keepalive=60)
        client.loop_start()
        last_heartbeat = time.monotonic()
        try:
            while running:
                time.sleep(1)
                now = time.monotonic()
                if now - last_heartbeat >= config.heartbeat_seconds:
                    logger.info(
                        "MQTT heartbeat: connected=%s accepted=%s duplicate=%s rejected=%s",
                        client.is_connected(),
                        stats["accepted"],
                        stats["duplicate"],
                        stats["rejected"],
                    )
                    last_heartbeat = now
        finally:
            client.disconnect()
            client.loop_stop()
            logger.info("MQTT ingestion adapter stopped.")

    def _configure_logging(self):
        logger.setLevel(logging.INFO)
        if not logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            logger.addHandler(handler)
            logger.propagate = False
