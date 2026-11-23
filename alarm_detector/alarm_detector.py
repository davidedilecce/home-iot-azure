import asyncio
import logging
import os
import signal
import sys
from datetime import UTC
from decimal import Decimal, InvalidOperation
from pathlib import Path

from azure.eventhub.aio import EventHubConsumerClient
from azure.eventhub.extensions.checkpointstoreblobaio import BlobCheckpointStore

if __name__ == "__main__" and not __package__:
    # VS Code's Run Python File starts here without the repository on the import path.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alarm_detector.postgres import Alarm, initialize_schema, save_alarms
from utils.air_quality_values import AirQualityValues
from utils.sensors import Sensor
from utils.telemetry_payload_utils import get_event_time, parse_json_with_decimal, scalar_fields

THRESHOLDS_FILE = Path(__file__).with_name("air_quality_thresholds.json")
MONITORED_SENSORS = {
    Sensor.AIR_QUALITY_SENSOR.value,
    Sensor.SMOKE_SENSOR.value,
    Sensor.WATER_LEAK_SENSOR.value,
}


def load_thresholds(path):
    config = parse_json_with_decimal(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError(f"{path}: expected a JSON object")

    min_values = config.get("min_values", {})
    max_values = config.get("max_values", {})
    for name, limits in (("min_values", min_values), ("max_values", max_values)):
        if not isinstance(limits, dict) or any(
            not field.startswith("/") or type(limit) not in (int, Decimal)
            for field, limit in limits.items()
        ):
            raise ValueError(f"{path}: {name} must map field paths such as /voc to numbers")

    ranges = {}
    for field in min_values.keys() | max_values.keys():
        minimum = min_values.get(field)
        maximum = max_values.get(field)
        if minimum is not None and maximum is not None and minimum > maximum:
            raise ValueError(f"{path}: minimum for {field} exceeds its maximum")
        ranges[field] = (minimum, maximum)

    alert_statuses = config.get("alert_air_quality", [])
    valid_statuses = {status.value for status in AirQualityValues}
    if not isinstance(alert_statuses, list) or any(
        not isinstance(status, str) or status not in valid_statuses for status in alert_statuses
    ):
        raise ValueError(f"{path}: alert_air_quality must list valid air quality statuses")

    return ranges, set(alert_statuses)


def detect_air_quality_alerts(payload, ranges, alert_statuses):
    """Return one field and value record for each alert in the payload."""
    alerts = []
    for path, value in scalar_fields(payload):
        field = path.removeprefix("/")
        if path == "/air_quality" and isinstance(value, str) and value in alert_statuses:
            alerts.append({"field": field, "value": value})

        if path not in ranges or type(value) not in (int, Decimal):
            continue
        minimum, maximum = ranges[path]
        if (minimum is not None and value < minimum) or (maximum is not None and value > maximum):
            alerts.append({"field": field, "value": value})

    return alerts


def detect_smoke_alert(payload):
    return payload.get("alarm") is True


def detect_water_leak_alert(payload):
    return payload.get("water_leak") is True


def detect_alarms(sensor_key, payload, ranges, alert_statuses):
    if sensor_key == Sensor.AIR_QUALITY_SENSOR.value:
        return [
            (f"air_quality/{alert['field']}", alert["value"])
            for alert in detect_air_quality_alerts(payload, ranges, alert_statuses)
        ]
    if sensor_key == Sensor.SMOKE_SENSOR.value and detect_smoke_alert(payload):
        return [("smoke", True)]
    if sensor_key == Sensor.WATER_LEAK_SENSOR.value and detect_water_leak_alert(payload):
        return [("water_leak", True)]
    return []


async def process_batch(partition, events, ranges, alert_statuses, postgres_dsn):
    if not events:
        return

    logging.info("Received %d events from partition %s", len(events), partition.partition_id)
    alarms = []
    for event in events:
        try:
            message = parse_json_with_decimal(event.body_as_str())
            if not isinstance(message, dict) or "value" not in message:
                raise ValueError("expected a JSON object with a value field")

            sensor_key = message.get("key")
            if not isinstance(sensor_key, str) or not sensor_key.strip():
                raise ValueError("expected a non-empty sensor key")
            if sensor_key not in MONITORED_SENSORS:
                continue
            payload = message["value"]
            if not isinstance(payload, dict):
                raise ValueError("expected a sensor value object")

            detected = detect_alarms(sensor_key, payload, ranges, alert_statuses)
            if not detected:
                continue

            gateway_id = (event.system_properties or {}).get(b"iothub-connection-device-id")
            if isinstance(gateway_id, bytes):
                gateway_id = gateway_id.decode("utf-8")
            received_at = event.enqueued_time
            sequence_number = event.sequence_number
            if not gateway_id or received_at is None or sequence_number is None:
                raise ValueError("event is missing device ID, enqueue time or sequence number")
            if received_at.tzinfo is None:
                received_at = received_at.replace(tzinfo=UTC)
            received_at = received_at.astimezone(UTC)

            source_timestamp = message.get("timestamp")
            if not isinstance(source_timestamp, str):
                source_timestamp = ""
            event_time = get_event_time(source_timestamp, received_at)

            for alarm_type, value in detected:
                alarms.append(
                    Alarm(
                        gateway_id=gateway_id,
                        sensor_key=sensor_key,
                        alarm_type=alarm_type,
                        value=value,
                        event_time=event_time,
                        partition_id=partition.partition_id,
                        sequence_number=sequence_number,
                        received_at=received_at,
                    )
                )

        except (ValueError, RecursionError, InvalidOperation) as error:
            logging.warning(
                "Skipping malformed telemetry in partition %s at sequence %s (%s)",
                partition.partition_id,
                event.sequence_number,
                error,
            )

    for alarm_id, alarm in await save_alarms(postgres_dsn, alarms):
        logging.warning(
            "Opened alarm %s (%s) from sensor %s on gateway %s at %s with value %s",
            alarm_id,
            alarm.alarm_type,
            alarm.sensor_key,
            alarm.gateway_id,
            alarm.event_time.isoformat(),
            alarm.value,
        )

    # Replay the batch if the database transaction fails.
    await partition.update_checkpoint(events[-1])


async def main():
    ranges, alert_statuses = load_thresholds(THRESHOLDS_FILE)
    postgres_dsn = os.getenv("POSTGRES_DSN", "")
    if not postgres_dsn.strip():
        raise ValueError("POSTGRES_DSN must contain the PostgreSQL connection settings")
    await initialize_schema(postgres_dsn)

    checkpoint_store = BlobCheckpointStore.from_connection_string(
        os.environ["CHECKPOINT_STORAGE_CONNECTION_STRING"],
        container_name=os.getenv("CHECKPOINT_CONTAINER", "alarms-checkpoints"),
    )
    consumer = EventHubConsumerClient.from_connection_string(
        os.environ["IOT_HUB_EVENTS"],
        consumer_group=os.getenv("IOT_HUB_CONSUMER_GROUP", "alarms-detector"),
        eventhub_name=os.getenv("IOT_HUB_EVENT_HUB_NAME") or None,
        checkpoint_store=checkpoint_store,
    )

    loop = asyncio.get_running_loop()
    stop = loop.create_future()

    def request_stop(error=None):
        if not stop.done():
            stop.set_result(error)

    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, request_stop)

    async def on_error(partition, error):
        logging.warning(
            "IoT Hub receiver error in partition %s (%s)",
            partition.partition_id if partition else "unknown",
            type(error).__name__,
        )

    async def on_batch(partition, events):
        if stop.done():
            return
        try:
            await process_batch(partition, events, ranges, alert_statuses, postgres_dsn)
        except Exception as error:
            request_stop(error)

    async with consumer:
        receiver = asyncio.create_task(
            consumer.receive_batch(
                on_batch,
                on_error=on_error,
                max_batch_size=100,
                max_wait_time=5,
                starting_position="-1",
            )
        )
        logging.info("Listening to IoT Hub events")
        try:
            await asyncio.wait((receiver, stop), return_when=asyncio.FIRST_COMPLETED)
            if stop.done():
                error = stop.result()
                if error is not None:
                    raise error
            else:
                await receiver
                raise RuntimeError("IoT Hub receiver stopped unexpectedly")
        finally:
            receiver.cancel()
            await asyncio.gather(receiver, return_exceptions=True)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("azure").setLevel(logging.WARNING)
    asyncio.run(main())
