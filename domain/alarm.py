from dataclasses import dataclass
from datetime import datetime
from typing import Literal

__all__ = ["Alarm", "AlarmStatus", "JsonValue", "TargetStatus"]

AlarmStatus = Literal["open", "acknowledged", "closed"]
TargetStatus = Literal["acknowledged", "closed"]
JsonValue = str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]


@dataclass(frozen=True)
class Alarm:
    id: int
    gateway_id: str
    sensor_key: str
    alarm_type: str
    observed_value: JsonValue
    event_time: datetime
    source_partition_id: str | None
    source_sequence_number: int | None
    source_received_at: datetime | None
    opened_at: datetime
    status: AlarmStatus
    acknowledged_at: datetime | None
    closed_at: datetime | None
