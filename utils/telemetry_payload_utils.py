import json
from decimal import Decimal, InvalidOperation
from datetime import UTC, datetime

def reject_json_constant(value):
    raise ValueError(f"{value} is not a JSON value")

def parse_json_with_decimal(json_string):
    return json.loads(
        json_string,
        # Keep the precision of incoming decimals when storing them as JSON.
        parse_float=Decimal,
        parse_constant=reject_json_constant,
    )

def get_event_time(source_timestamp, received_at):
    try:
        timestamp = datetime.fromisoformat(source_timestamp)
        if timestamp.tzinfo is not None:
            timestamp = timestamp.astimezone(UTC)
            if 1900 <= timestamp.year <= 2299:
                return timestamp
    except (ValueError, OverflowError):
        pass
    return received_at

def scalar_fields(value, path=""):
    if isinstance(value, dict):
        for key, item in value.items():
            token = key.replace("~", "~0").replace("/", "~1")
            yield from scalar_fields(item, f"{path}/{token}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from scalar_fields(item, f"{path}/{index}")
    else:
        yield path, value