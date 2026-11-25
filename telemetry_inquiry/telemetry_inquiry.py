import logging
import os
from hmac import compare_digest
from typing import Annotated

from clickhouse_connect.driver.exceptions import ClickHouseError
from fastapi import APIRouter, FastAPI, Header, Query
from fastapi.responses import JSONResponse

from utils.constants import API_HEADER_NAME
from services.telemetry_service import read_latest
from domain.measurement_enum import MeasurementEnum

app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)
router = APIRouter(prefix="/api/v1")

@router.get("/telemetry")
def telemetry_inquiry(
    gateway_id: Annotated[str, Query(alias="gatewayId")] = "",
    measurement: str | None = None,
    api_key: Annotated[str | None, Header(alias=API_HEADER_NAME)] = None,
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
        selected = MeasurementEnum(measurement) if measurement is not None else None
    except ValueError:
        return JSONResponse(
            {
                "error": "Invalid measurement",
                "allowedMeasurements": [item.value for item in MeasurementEnum],
            },
            status_code=400,
        )

    try:
        measurements = read_latest(gateway_id, selected)
        return JSONResponse({"gatewayId": gateway_id, "measurements": measurements})
    except (ClickHouseError, KeyError, OSError, ValueError):
        logging.exception("Could not read the latest telemetry from ClickHouse")
        return JSONResponse({"error": "Telemetry is unavailable"}, status_code=503)


app.include_router(router)
