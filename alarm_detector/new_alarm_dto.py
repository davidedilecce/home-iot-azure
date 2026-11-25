from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

@dataclass(frozen=True)
class NewAlarmDto:
    gateway_id: str
    sensor_key: str
    alarm_type: str
    value: int | Decimal | str | bool
    event_time: datetime
    partition_id: str
    sequence_number: int
    received_at: datetime