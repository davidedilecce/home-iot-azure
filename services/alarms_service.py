import json

from pathlib import Path

from psycopg import AsyncConnection
from psycopg.rows import TupleRow, class_row
from psycopg.types.json import Jsonb

from domain.alarm import Alarm, TargetStatus
from alarm_detector.new_alarm_dto import NewAlarmDto
from decimal import Decimal


ALARM_COLUMNS = """
    id, gateway_id, sensor_key, alarm_type, observed_value, event_time,
    source_partition_id, source_sequence_number, source_received_at,
    opened_at, status, acknowledged_at, closed_at
"""

INSERT_ALARM = """
    INSERT INTO public.alarms
        (gateway_id, sensor_key, alarm_type, observed_value, event_time,
         source_partition_id, source_sequence_number, source_received_at)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT DO NOTHING
    RETURNING id
"""


class ClosedAlarmError(Exception):
    """A closed alarm cannot transition to acknowledged."""

def _dump_alarm_value(value: int | Decimal | str | bool) -> str:
    if isinstance(value, Decimal):
        return str(value)
    return json.dumps(value)


async def _connect(dsn: str) -> AsyncConnection[TupleRow]:
    return await AsyncConnection.connect(dsn, connect_timeout=10)


async def initialize_schema(dsn: str, schema_file: Path) -> None:
    async with await _connect(dsn) as connection:
        # Container Apps can start more than one worker against an empty database.
        await connection.execute(
            "SELECT pg_advisory_xact_lock(hashtext('alarm_detector'), hashtext('public.alarms'))"
        )
        cursor = await connection.execute(
            "SELECT to_regclass('public.alarms_one_active_per_gateway_type') IS NOT NULL "
            "AND to_regclass('public.alarms_one_per_source_event') IS NOT NULL"
        )
        result = await cursor.fetchone()
        if result is None:
            raise RuntimeError("Could not check the PostgreSQL alarm schema")
        if not result[0]:
            await connection.execute(schema_file.read_bytes())


async def save_alarms(dsn: str, alarms: list[NewAlarmDto]) -> list[tuple[int, NewAlarmDto]]:
    if not alarms:
        return []

    opened = []
    # A consistent lock order lets different partitions process overlapping keys.
    ordered_alarms = sorted(alarms, key=lambda alarm: (alarm.gateway_id, alarm.alarm_type))
    async with await _connect(dsn) as connection:
        async with connection.cursor() as cursor:
            for alarm in ordered_alarms:
                await cursor.execute(
                    INSERT_ALARM,
                    (
                        alarm.gateway_id,
                        alarm.sensor_key,
                        alarm.alarm_type,
                        Jsonb(alarm.value, dumps=_dump_alarm_value),
                        alarm.event_time,
                        alarm.partition_id,
                        alarm.sequence_number,
                        alarm.received_at,
                    ),
                )
                row = await cursor.fetchone()
                if row is not None:
                    opened.append((row[0], alarm))
    return opened


async def list_alarms(dsn: str, *, limit: int, offset: int) -> list[Alarm]:
    async with (
        await _connect(dsn) as connection,
        connection.cursor(row_factory=class_row(Alarm)) as cursor,
    ):
        await cursor.execute(
            f"""
            SELECT {ALARM_COLUMNS}
            FROM public.alarms
            ORDER BY event_time DESC, id DESC
            LIMIT %s OFFSET %s
            """,
            (limit, offset),
        )
        return await cursor.fetchall()


async def get_alarm(dsn: str, alarm_id: int) -> Alarm | None:
    async with (
        await _connect(dsn) as connection,
        connection.cursor(row_factory=class_row(Alarm)) as cursor,
    ):
        await cursor.execute(
            f"SELECT {ALARM_COLUMNS} FROM public.alarms WHERE id = %s",
            (alarm_id,),
        )
        return await cursor.fetchone()


async def update_alarm_status(dsn: str, alarm_id: int, status: TargetStatus) -> Alarm | None:
    async with (
        await _connect(dsn) as connection,
        connection.cursor(row_factory=class_row(Alarm)) as cursor,
    ):
        await cursor.execute(
            f"SELECT {ALARM_COLUMNS} FROM public.alarms WHERE id = %s FOR NO KEY UPDATE",
            (alarm_id,),
        )
        alarm = await cursor.fetchone()
        if alarm is None or alarm.status == status:
            return alarm
        if alarm.status == "closed":
            raise ClosedAlarmError

        await cursor.execute(
            f"""
            UPDATE public.alarms
            SET status = %(status)s,
                acknowledged_at = CASE WHEN %(status)s = 'acknowledged'
                    THEN statement_timestamp() ELSE acknowledged_at END,
                closed_at = CASE WHEN %(status)s = 'closed'
                    THEN statement_timestamp() ELSE closed_at END
            WHERE id = %(id)s
            RETURNING {ALARM_COLUMNS}
            """,
            {"status": status, "id": alarm_id},
        )
        return await cursor.fetchone()
