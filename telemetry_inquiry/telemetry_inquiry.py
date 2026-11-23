import json
import logging
import os
from datetime import UTC, datetime
from enum import StrEnum
from functools import lru_cache
from hmac import compare_digest
from pathlib import Path
from typing import Annotated

from clickhouse_connect.driver.exceptions import ClickHouseError
from fastapi import FastAPI, Header, Query
from fastapi.responses import JSONResponse

from utils.clickhouse_client import create_clickhouse_client

app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)


class Measurement(StrEnum):
    AC_FREQUENCY = "ac_frequency"
    AIR_QUALITY = "air_quality"
    ALARM = "alarm"
    BATTERY = "battery"
    BATTERY_LOW = "battery_low"
    CURRENT = "current"
    DEVICE_TEMPERATURE = "device_temperature"
    FAULT = "fault"
    HUMIDITY = "humidity"
    LINKQUALITY = "linkquality"
    POWER = "power"
    RELIABILITY = "reliability"
    SMOKE = "smoke"
    STATE = "state"
    TAMPER = "tamper"
    TEMPERATURE = "temperature"
    VOC = "voc"
    VOLTAGE = "voltage"
    WATER_LEAK = "water_leak"


LATEST_TELEMETRY = """
    SELECT field_path, sensor_key, value_json, event_time, received_at
    FROM telemetry FINAL
    WHERE gateway_id = {gateway_id:String}
      AND field_path IN {field_paths:Array(String)}
    ORDER BY event_time DESC, received_at DESC, sequence_number DESC, sensor_key, field_path
    LIMIT 1 BY field_path
"""


@lru_cache(maxsize=1)
def clickhouse_client():
    return create_clickhouse_client(Path(__file__).resolve().parent)


def utc_timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


def read_latest(gateway_id: str, measurement: Measurement | None) -> list[dict]:
    selected = (measurement,) if measurement is not None else tuple(Measurement)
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


@app.get("/api/telemetry-inquiry")
def telemetry_inquiry(
    gateway_id: Annotated[str, Query(alias="gatewayId")] = "",
    measurement: str | None = None,
    api_key: Annotated[str | None, Header(alias="x-functions-key")] = None,
) -> JSONResponse:
    expected_key = os.getenv("TELEMETRY_INQUIRY_API_KEY")
    if not expected_key:
        logging.error("TELEMETRY_INQUIRY_API_KEY is not configured")
        return JSONResponse({"error": "Telemetry is unavailable"}, status_code=503)
    if api_key is None or not compare_digest(api_key.encode(), expected_key.encode()):
        return JSONResponse({"error": "Unauthorized"}, status_code=401)

    gateway_id = gateway_id.strip()
    if not gateway_id:
        return JSONResponse({"error": "gatewayId is required"}, status_code=400)

    try:
        selected = Measurement(measurement) if measurement is not None else None
    except ValueError:
        return JSONResponse(
            {
                "error": "Invalid measurement",
                "allowedMeasurements": [item.value for item in Measurement],
            },
            status_code=400,
        )

    try:
        measurements = read_latest(gateway_id, selected)
        return JSONResponse({"gatewayId": gateway_id, "measurements": measurements})
    except (ClickHouseError, KeyError, OSError, ValueError):
        logging.exception("Could not read the latest telemetry from ClickHouse")
        return JSONResponse({"error": "Telemetry is unavailable"}, status_code=503)
