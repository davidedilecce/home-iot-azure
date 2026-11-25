from utils.clickhouse_client import create_clickhouse_client
import json
from functools import lru_cache
from datetime import UTC, datetime

from domain.measurement_enum import MeasurementEnum


@lru_cache(maxsize=1)
def clickhouse_client():
    return create_clickhouse_client()

LATEST_TELEMETRY = """
    SELECT field_path, sensor_key, value_json, event_time, received_at
    FROM telemetry FINAL
    WHERE gateway_id = {gateway_id:String}
      AND field_path IN {field_paths:Array(String)}
    ORDER BY event_time DESC, received_at DESC, sequence_number DESC, sensor_key, field_path
    LIMIT 1 BY field_path
"""

def utc_timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()

def read_latest(gateway_id: str, measurement: MeasurementEnum | None) -> list[dict]:
    selected = (measurement,) if measurement is not None else tuple(MeasurementEnum)
    result = clickhouse_client().query(
        LATEST_TELEMETRY,
        parameters={
            "gateway_id": gateway_id,
            "field_paths": [f"/{item.value}" for item in selected],
        },
    )
    return [
        {
            "measurement": field_path.removeprefix("/"),
            "sensorKey": sensor_key,
            "value": json.loads(value_json),
            "eventTime": utc_timestamp(event_time),
            "receivedAt": utc_timestamp(received_at),
        }
        for field_path, sensor_key, value_json, event_time, received_at in result.result_rows
    ]
