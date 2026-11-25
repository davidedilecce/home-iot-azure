import logging
import os
from hmac import compare_digest
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse
from psycopg import Error

from alarms_api.alarm_page_dto import AlarmPage
from alarms_api.alarm_response_dto import AlarmResponse
from domain.alarm import TargetStatus
from services import alarms_service

from utils.constants import API_HEADER_NAME

PAGE_SIZE = 20
MAX_BIGINT = 2**63 - 1
AlarmId = Annotated[int, Path(ge=1, le=MAX_BIGINT)]



async def require_api_key(
    api_key: Annotated[str | None, Header(alias=API_HEADER_NAME)] = None,
) -> None:
    expected_key = os.getenv("ALARMS_API_KEY")
    if not expected_key:
        logging.error("ALARMS_API_KEY is not configured")
        raise HTTPException(503, "Alarms are unavailable")
    if api_key is None or not compare_digest(api_key.encode(), expected_key.encode()):
        raise HTTPException(401, "Unauthorized")


app = FastAPI(
    dependencies=[Depends(require_api_key)],
    openapi_url=None,
    docs_url=None,
    redoc_url=None,
    redirect_slashes=False,
)
router = APIRouter(prefix="/api/v1/alarms", tags=["Alarms"])


def postgres_dsn() -> str:
    dsn = os.getenv("POSTGRES_DSN", "")
    if not dsn.strip():
        logging.error("POSTGRES_DSN is not configured")
        raise HTTPException(503, "Alarms are unavailable")
    return dsn


@app.exception_handler(Error)
async def postgres_error(_request: Request, error: Error) -> JSONResponse:
    logging.error("PostgreSQL alarm request failed (%s)", type(error).__name__)
    return JSONResponse({"detail": "Alarms are unavailable"}, status_code=503)


@router.get("")
async def list_alarms(
    page: Annotated[int, Query(ge=1, le=MAX_BIGINT // PAGE_SIZE + 1)] = 1,
) -> AlarmPage:
    alarms = await alarms_service.list_alarms(
        postgres_dsn(), limit=PAGE_SIZE + 1, offset=(page - 1) * PAGE_SIZE
    )
    return AlarmPage(
        alarms=[AlarmResponse.model_validate(alarm) for alarm in alarms[:PAGE_SIZE]],
        page=page,
        next_page=page + 1 if len(alarms) > PAGE_SIZE else None,
    )


@router.get("/{alarm_id}")
async def get_alarm(alarm_id: AlarmId) -> AlarmResponse:
    alarm = await alarms_service.get_alarm(postgres_dsn(), alarm_id)
    if alarm is None:
        raise HTTPException(404, "Alarm not found")
    return AlarmResponse.model_validate(alarm)


async def update_alarm_status(alarm_id: int, status: TargetStatus) -> AlarmResponse:
    try:
        alarm = await alarms_service.update_alarm_status(postgres_dsn(), alarm_id, status)
    except alarms_service.ClosedAlarmError as error:
        raise HTTPException(409, "A closed alarm cannot be acknowledged") from error
    if alarm is None:
        raise HTTPException(404, "Alarm not found")
    return AlarmResponse.model_validate(alarm)


@router.patch("/{alarm_id}/acknowledge")
async def acknowledge_alarm(alarm_id: AlarmId) -> AlarmResponse:
    return await update_alarm_status(alarm_id, "acknowledged")


@router.patch("/{alarm_id}/close")
async def close_alarm(alarm_id: AlarmId) -> AlarmResponse:
    return await update_alarm_status(alarm_id, "closed")


app.include_router(router)
