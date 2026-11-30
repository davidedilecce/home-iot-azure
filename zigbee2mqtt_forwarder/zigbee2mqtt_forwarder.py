import json
import os
import re
import signal
import ssl
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event, Thread

import paho.mqtt.client as mqtt
from azure.iot.device import IoTHubDeviceClient, Message, X509, exceptions as azure_errors

# Preserve the topic suffixes expected by existing MQTT consumers.
ZIGBEE_TOPIC_PREFIX = "/config/zigbee2mqtt"
TOPICS_TO_FORWARD = {
    "air_quality_sensor": "sensors/air_quality/get",
    "smart_plug_sensor": "sensors/smart_plug/get",
    "smoke_sensor": "sensors/smoke/get",
    "water_leak_sensor": "sensors/water_leak/get",
}

# Bound memory use while IoT Hub is offline.
PRODUCTION_QUEUE_SIZE = 1000
IOTHUB_HOST_PATTERN = re.compile(
    r"[a-z0-9][a-z0-9-]{1,48}[a-z0-9](?:\.device)?\.azure-devices\.(?:net|cn|us)",
    re.IGNORECASE | re.ASCII,
)
IOTHUB_DEVICE_PATTERN = re.compile(r"[A-Za-z0-9.%_*?!(),:=@$'-]{1,128}")
AZURE_RETRY_DELAY = 10
AZURE_CONNECTION_ERRORS = (azure_errors.ClientError, azure_errors.OperationTimeout)


@dataclass(frozen=True)
class MqttConnection:
    label: str
    client: mqtt.Client

    def start(self):
        result = self.client.loop_start()
        # Paho 1.x returns None when the thread starts successfully.
        if result is not None and result != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError(f"Failed to start the MQTT loop: {mqtt.error_string(result)}")

    def stop(self):
        self.client.disconnect()
        self.client.loop_stop()

    def publish(self, entity_id, topic, payload):
        try:
            result = self.client.publish(topic, payload, qos=0)
        except (ValueError, OSError) as error:
            log(self.label, f"Failed to publish to {topic}: {error}")
            return

        if result.rc == mqtt.MQTT_ERR_SUCCESS:
            log(self.label, f"[PUBLISH] {entity_id} -> {topic}")
        else:
            log(self.label, f"Message dropped for {topic}: {mqtt.error_string(result.rc)}")


class AzureDestination:
    def __init__(self, client, host):
        self.client = client
        self.host = host
        self.pending = Queue(maxsize=PRODUCTION_QUEUE_SIZE)
        self.stopping = Event()
        self.worker = Thread(target=self.run, name="azure-iot-telemetry", daemon=True)

    def start(self):
        self.worker.start()

    def stop(self):
        self.stopping.set()
        # A stalled Azure SDK call must not block container shutdown.
        self.worker.join(timeout=3)

    def publish(self, entity_id, _topic, payload):
        # The SDK waits for acknowledgement, so send from a worker outside the MQTT callback.
        try:
            self.pending.put_nowait((entity_id, payload))
        except Full:
            log("PRODUCTION", f"Azure IoT Hub queue is full. Dropped {entity_id}.")

    def run(self):
        try:
            while not self.stopping.is_set():
                try:
                    self.client.connect()
                except AZURE_CONNECTION_ERRORS as error:
                    log("PRODUCTION", f"Azure IoT Hub connection failed: {error}. Retrying.")
                    self.stopping.wait(AZURE_RETRY_DELAY)
                else:
                    log("PRODUCTION", f"Connected to Azure IoT Hub at {self.host}:8883")
                    break

            while not self.stopping.is_set():
                try:
                    entity_id, payload = self.pending.get(timeout=0.5)
                except Empty:
                    continue
                self.send(entity_id, payload)
        finally:
            try:
                self.client.shutdown()
            except AZURE_CONNECTION_ERRORS as error:
                log("PRODUCTION", f"Azure IoT Hub shutdown failed: {error}")

    def send(self, entity_id, payload):
        message = Message(payload, content_type="application/json;charset=utf-8", content_encoding="utf-8")
        # Retain the current event through reconnects to keep the queue in order.
        while not self.stopping.is_set():
            try:
                self.client.send_message(message)
            except AZURE_CONNECTION_ERRORS as error:
                log("PRODUCTION", f"Azure IoT Hub send failed for {entity_id}: {error}. Retrying.")
                self.stopping.wait(AZURE_RETRY_DELAY)
                continue
            except ValueError as error:
                log("PRODUCTION", f"Azure IoT Hub rejected {entity_id}: {error}")
                return
            log("PRODUCTION", f"[PUBLISH] {entity_id} -> Azure IoT Hub")
            return


def log(label, message):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] [{label}] {message}", flush=True)


def create_client(label, host, port, client_id, *, subscriptions=(), credentials_prefix=None):
    client = mqtt.Client(client_id=client_id, protocol=mqtt.MQTTv311)
    prefix = credentials_prefix or label
    username = os.environ.get(f"{prefix}_USER")
    password = os.environ.get(f"{prefix}_PASS")

    if bool(username) != bool(password):
        # Keep anonymous connection attempts working for existing setups with incomplete credentials.
        log(label, f"Set both {prefix}_USER and {prefix}_PASS for MQTT authentication.")

    if username and password:
        client.username_pw_set(username, password)

    def on_connect(client, _userdata, _flags, reason):
        if reason != 0:
            log(label, f"MQTT connection refused by {host}:{port}: {mqtt.connack_string(reason)}")
            return
        log(label, f"Connected to the {label.lower()} broker at {host}:{port}")

        # Clean MQTT sessions require resubscribing after each reconnect.
        for topic in subscriptions:
            result, _ = client.subscribe(topic)
            if result != mqtt.MQTT_ERR_SUCCESS:
                log(label, f"Failed to subscribe to {topic}: {mqtt.error_string(result)}")

    def on_connect_fail(_client, _userdata):
        log(label, f"Connection to {host}:{port} failed. Retrying automatically.")

    def on_disconnect(_client, _userdata, reason):
        if reason != 0:
            log(label, f"Disconnected from {host}:{port}: {mqtt.error_string(reason)} Reconnecting automatically.")

    client.on_connect = on_connect
    client.on_connect_fail = on_connect_fail
    client.on_disconnect = on_disconnect
    client.reconnect_delay_set(min_delay=1, max_delay=60)
    client.connect_async(host, port)
    return client


def create_production_destination(host, gateway_id):
    if not IOTHUB_HOST_PATTERN.fullmatch(host):
        raise ValueError("PRODUCTION_BROKER must be an Azure IoT Hub device hostname")
    if not hasattr(ssl, "PROTOCOL_TLSv1_2"):
        raise ValueError("The installed Azure IoT Device SDK needs Python 3.11 for this add-on")

    device_id = os.environ.get("IOTHUB_DEVICE_ID", "").strip() or gateway_id
    if not IOTHUB_DEVICE_PATTERN.fullmatch(device_id):
        raise ValueError("use a valid IOTHUB_DEVICE_ID registered in Azure IoT Hub")
    cert_file = os.environ.get("PRODUCTION_CERT_FILE")
    key_file = os.environ.get("PRODUCTION_KEY_FILE")
    for option, path in (("PRODUCTION_CERT_FILE", cert_file), ("PRODUCTION_KEY_FILE", key_file)):
        if not path:
            raise ValueError(f"Set {option} to enable Azure IoT Hub")
        if not Path(path).is_file():
            raise ValueError(f"{option} does not point to a file: {path}")

    server_certs = None
    ca_file = os.environ.get("PRODUCTION_CA_FILE")
    if ca_file:
        # The SDK replaces its default trust store when given a custom CA bundle.
        context = ssl.create_default_context()
        context.load_verify_locations(cafile=ca_file)
        server_certs = "".join(ssl.DER_cert_to_PEM_cert(cert) for cert in context.get_ca_certs(binary_form=True))
    certificate = X509(cert_file, key_file, pass_phrase=os.environ.get("PRODUCTION_KEY_PASSWORD") or "")
    client = IoTHubDeviceClient.create_from_x509_certificate(
        certificate, hostname=host, device_id=device_id, server_verification_cert=server_certs
    )
    return AzureDestination(client, host)


def configure_destinations(gateway_id):
    destinations = []
    # Keep legacy settings working and each set of credentials tied to its original host.
    test_prefix = "TEST" if os.environ.get("TEST_BROKER", "").strip() else "EXTERNAL"
    for label, prefix in (("TEST", test_prefix), ("PRODUCTION", "PRODUCTION")):
        host = os.environ.get(f"{prefix}_BROKER", "").strip()
        if not host:
            continue

        try:
            if label == "PRODUCTION":
                destination = create_production_destination(host, gateway_id)
            else:
                port = int(os.environ.get(f"{prefix}_PORT", 1883))
                client_id = f"{prefix.lower()}_{os.getpid()}"
                client = create_client(label, host, port, client_id, credentials_prefix=prefix)
                destination = MqttConnection(label, client)
        except (ValueError, OSError, azure_errors.ClientError) as error:
            # A configuration error on one broker should leave the other available.
            log(label, f"Destination disabled due to a configuration error: {error}")
            continue
        destinations.append(destination)

    if not destinations:
        raise SystemExit("Configure TEST_BROKER for MQTT testing or PRODUCTION_BROKER for Azure IoT Hub.")
    return destinations


def forward_message(gateway_id, destinations, message):
    entity_id = message.topic.rsplit("/", 1)[-1]
    topic_suffix = TOPICS_TO_FORWARD.get(entity_id)
    if topic_suffix is None:
        return

    # Serialize once so both destinations receive the same timestamp.
    try:
        payload = json.dumps(
            {
                "key": entity_id,
                "value": json.loads(message.payload),
                "timestamp": datetime.now(UTC).isoformat(),
            },
            allow_nan=False,
        )
    except (ValueError, RecursionError) as error:
        log("LOCAL", f"Invalid JSON message on {message.topic}: {error}")
        return

    gateway_topic = f"gateways/{gateway_id}/{topic_suffix}"
    for destination in destinations:
        destination.publish(entity_id, gateway_topic, payload)


def main():
    gateway_id = os.environ.get("GATEWAY_ID", "").strip()
    if not gateway_id:
        raise SystemExit("Set GATEWAY_ID before starting the forwarder.")

    destinations = configure_destinations(gateway_id)
    local_client = create_client(
        "LOCAL",
        os.environ.get("LOCAL_BROKER", "localhost"),
        int(os.environ.get("LOCAL_PORT", 1883)),
        f"local_{os.getpid()}",
        subscriptions=tuple(f"{ZIGBEE_TOPIC_PREFIX}/{entity}" for entity in TOPICS_TO_FORWARD),
    )

    def on_message(_client, _userdata, message):
        forward_message(gateway_id, destinations, message)

    local_client.on_message = on_message
    stopping = Event()

    def stop(_signum, _frame):
        stopping.set()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    # Start destinations first to reduce the chance of losing early test events.
    endpoints = [*destinations, MqttConnection("LOCAL", local_client)]
    started = []
    try:
        for endpoint in endpoints:
            endpoint.start()
            started.append(endpoint)
        stopping.wait()
    finally:
        # Close the source connection first to prevent new publishes during shutdown.
        for endpoint in reversed(started):
            endpoint.stop()


if __name__ == "__main__":
    main()
