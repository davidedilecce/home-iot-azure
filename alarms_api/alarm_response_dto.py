from datetime import datetime

from pydantic import BaseModel, ConfigDict, JsonValue
from pydantic.alias_generators import to_camel

from domain.alarm import AlarmStatus


class AlarmResponse(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, validate_by_name=True, from_attributes=True
    )

    id: int
    gateway_id: str
    sensor_key: str
    alarm_type: str
    observed_value: JsonValue
    event_time: datetime
    opened_at: datetime
    status: AlarmStatus
    acknowledged_at: datetime | None
    closed_at: datetime | None
