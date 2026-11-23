import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

SCHEMA_FILE = Path(__file__).with_name("schema.sql")

INSERT_ALARM = """
    INSERT INTO public.alarms
        (gateway_id, sensor_key, alarm_type, observed_value, event_time,
         source_partition_id, source_sequence_number, source_received_at)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT DO NOTHING
    RETURNING id
"""


@dataclass(frozen=True)
class Alarm:
    gateway_id: str
    sensor_key: str
    alarm_type: str
    value: int | Decimal | str | bool
    event_time: datetime
    partition_id: str
    sequence_number: int
    received_at: datetime


def dump_alarm_value(value):
    if isinstance(value, Decimal):
        return str(value)
    return json.dumps(value)


async def initialize_schema(dsn):
    async with await AsyncConnection.connect(dsn, connect_timeout=10) as connection:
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
            await connection.execute(SCHEMA_FILE.read_bytes())


async def save_alarms(dsn, alarms):
    if not alarms:
        return []

    opened = []
    # A consistent lock order lets different partitions process overlapping keys.
    ordered_alarms = sorted(alarms, key=lambda alarm: (alarm.gateway_id, alarm.alarm_type))
    async with await AsyncConnection.connect(dsn, connect_timeout=10) as connection:
        async with connection.cursor() as cursor:
            for alarm in ordered_alarms:
                await cursor.execute(
                    INSERT_ALARM,
                    (
                        alarm.gateway_id,
                        alarm.sensor_key,
                        alarm.alarm_type,
                        Jsonb(alarm.value, dumps=dump_alarm_value),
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
