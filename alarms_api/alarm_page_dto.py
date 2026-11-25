from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from alarms_api.alarm_response_dto import AlarmResponse


class AlarmPage(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, validate_by_name=True)

    alarms: list[AlarmResponse]
    page: int
    next_page: int | None
