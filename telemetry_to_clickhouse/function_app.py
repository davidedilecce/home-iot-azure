import json
import logging
import math
import os
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from typing import List

import azure.functions as func
import clickhouse_connect

app = func.FunctionApp()

COLUMNS = (
    "gateway_id", "sensor_key", "field_path", "event_time", "received_at",
    "sequence_number", "source_timestamp", "value_type", "value_json", "value_number",
)


def reject_json_constant(value):
    raise ValueError(f"{value} is not a JSON value")


def scalar_fields(value, path=""):
    if isinstance(value, dict):
        for key, item in value.items():
            token = key.replace("~", "~0").replace("/", "~1")
            yield from scalar_fields(item, f"{path}/{token}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from scalar_fields(item, f"{path}/{index}")
    else:
        yield path, value


def encode_value(value):
    if isinstance(value, (int, Decimal)) and not isinstance(value, bool):
        try:
            number = float(value)
        except OverflowError:
            number = math.inf
        return "number", str(value), number if math.isfinite(number) else None

    if value is None:
        value_type = "null"
    elif isinstance(value, bool):
        value_type = "boolean"
    else:
        value_type = "string"
    return value_type, json.dumps(value), None


def get_event_time(source_timestamp, received_at):
    try:
        timestamp = datetime.fromisoformat(source_timestamp)
        if timestamp.tzinfo is not None:
            timestamp = timestamp.astimezone(UTC)
            if 1900 <= timestamp.year <= 2299:
                return timestamp
    except (ValueError, OverflowError):
        pass
    return received_at


def telemetry_rows(event):
    message = json.loads(event.get_body(), parse_float=Decimal, parse_constant=reject_json_constant)
    if not isinstance(message, dict) or "value" not in message:
        raise ValueError("expected a JSON object with a value field")
    sensor_key = message.get("key")
    if not isinstance(sensor_key, str) or not sensor_key.strip():
        raise ValueError("expected a non-empty sensor key")

    gateway_id = (event.iothub_metadata or {}).get("connection-device-id")
    received_at = event.enqueued_time
    sequence_number = event.sequence_number
    if not gateway_id or received_at is None or sequence_number is None:
        raise RuntimeError("IoT Hub trigger did not provide device ID, enqueue time and sequence number")
    if received_at.tzinfo is None:
        received_at = received_at.replace(tzinfo=UTC)
    received_at = received_at.astimezone(UTC)

    source_timestamp = message.get("timestamp")
    if not isinstance(source_timestamp, str):
        source_timestamp = ""
    event_time = get_event_time(source_timestamp, received_at)

    return [
        (gateway_id, sensor_key, path, event_time, received_at, sequence_number,
         source_timestamp, *encode_value(value))
        for path, value in scalar_fields(message["value"])
    ]


@lru_cache(maxsize=1)
def clickhouse_client():
    return clickhouse_connect.get_client(
        host=os.environ["CLICKHOUSE_HOST"],
        port=int(os.getenv("CLICKHOUSE_PORT", "8443")),
        database=os.getenv("CLICKHOUSE_DATABASE", "home_iot"),
        username=os.environ["CLICKHOUSE_USER"],
        password=os.environ["CLICKHOUSE_PASSWORD"],
        secure=True,
        autogenerate_session_id=False,
        connect_timeout=10,
        send_receive_timeout=30,
    )


@app.function_name(name="iot_hub_to_clickhouse")
@app.retry(strategy="exponentialBackoff", max_retry_count="-1",
           minimum_interval="00:00:05", maximum_interval="00:01:00")
@app.event_hub_message_trigger(
    arg_name="events",
    event_hub_name="%IOT_HUB_EVENT_HUB_NAME%",
    connection="IOT_HUB_EVENTS",
    consumer_group="%IOT_HUB_CONSUMER_GROUP%",
    data_type="binary",
    cardinality="many",
)
def iot_hub_to_clickhouse(events: List[func.EventHubEvent]):
    rows = []
    for event in events:
        try:
            rows.extend(telemetry_rows(event))
        except (ValueError, RecursionError, InvalidOperation) as error:
            logging.warning("Skipping malformed telemetry at sequence %s (%s)",
                            event.sequence_number, type(error).__name__)

    if rows:
        clickhouse_client().insert("telemetry", rows, column_names=COLUMNS,
                                   settings={"async_insert": 0})
        logging.info("Inserted %d telemetry values into ClickHouse", len(rows))
