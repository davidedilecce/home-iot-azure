import asyncio
import json
import logging
import os
import signal
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from azure.eventhub.aio import EventHubConsumerClient
from azure.eventhub.extensions.checkpointstoreblobaio import BlobCheckpointStore

from utils.clickhouse_client import create_clickhouse_client
from utils.telemetry_payload_utils import reject_json_constant, parse_json_with_decimal, get_event_time, scalar_fields

COLUMNS = (
    "gateway_id", "sensor_key", "field_path",
    "event_time", "received_at", "sequence_number",
    "source_timestamp", "value_type", "value_json",
)


def encode_value(value):
    if isinstance(value, (int, Decimal)) and not isinstance(value, bool):
        return "number", str(value)

    if value is None:
        value_type = "null"
    elif isinstance(value, bool):
        value_type = "boolean"
    else:
        value_type = "string"
    return value_type, json.dumps(value)



def telemetry_rows(event):
    message = parse_json_with_decimal(event.body_as_str())
    if not isinstance(message, dict) or "value" not in message:
        raise ValueError("expected a JSON object with a value field")
    sensor_key = message.get("key")
    if not isinstance(sensor_key, str) or not sensor_key.strip():
        raise ValueError("expected a non-empty sensor key")

    gateway_id = (event.system_properties or {}).get(b"iothub-connection-device-id")
    if isinstance(gateway_id, bytes):
        gateway_id = gateway_id.decode("utf-8")
    received_at = event.enqueued_time
    sequence_number = event.sequence_number
    if not gateway_id or received_at is None or sequence_number is None:
        raise RuntimeError(
            "IoT Hub event is missing device ID, enqueue time or sequence number"
        )
    if received_at.tzinfo is None:
        received_at = received_at.replace(tzinfo=UTC)
    received_at = received_at.astimezone(UTC)

    source_timestamp = message.get("timestamp")
    if not isinstance(source_timestamp, str):
        source_timestamp = ""
    event_time = get_event_time(source_timestamp, received_at)

    return [
        (
            gateway_id, sensor_key, path,
            event_time, received_at, sequence_number,
            source_timestamp, *encode_value(value),
        )
        for path, value in scalar_fields(message["value"])
    ]


def clickhouse_client():
    return create_clickhouse_client(Path(__file__).resolve().parent)


async def persist_batch(client, partition, events):
    if not events:
        return

    rows = []
    for event in events:
        try:
            rows.extend(telemetry_rows(event))
        except (ValueError, RecursionError, InvalidOperation) as error:
            logging.warning(
                "Skipping malformed telemetry in partition %s at sequence %s (%s)",
                partition.partition_id,
                event.sequence_number,
                type(error).__name__,
            )

    if rows:
        await asyncio.to_thread(
            client.insert,
            "telemetry",
            rows,
            column_names=COLUMNS,
            settings={"async_insert": 0},
        )
        logging.info("Inserted %d telemetry values into ClickHouse", len(rows))

    # A failed insert must leave the last durable checkpoint in place.
    await partition.update_checkpoint(events[-1])


async def main(client):
    checkpoint_store = BlobCheckpointStore.from_connection_string(
        os.environ["CHECKPOINT_STORAGE_CONNECTION_STRING"],
        container_name=os.getenv("CHECKPOINT_CONTAINER", "telemetry-checkpoints"),
    )
    consumer = EventHubConsumerClient.from_connection_string(
        os.environ["IOT_HUB_EVENTS"],
        consumer_group=os.getenv("IOT_HUB_CONSUMER_GROUP", "clickhouse"),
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

    async def on_batch(partition, events):
        if stop.done():
            return
        try:
            await persist_batch(client, partition, events)
        except Exception as error:
            # SDK callbacks can report errors and continue. Restart from Blob Storage instead.
            request_stop(error)

    async def on_error(partition, error):
        logging.warning(
            "IoT Hub receiver error in partition %s (%s)",
            partition.partition_id if partition else "unknown",
            type(error).__name__,
        )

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
        logging.info("Listening to IoT Hub telemetry")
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
    logging.getLogger("azure").setLevel(logging.INFO)
    client = clickhouse_client()
    try:
        asyncio.run(main(client))
    finally:
        client.close()
