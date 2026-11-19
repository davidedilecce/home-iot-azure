CREATE DATABASE IF NOT EXISTS home_iot;

CREATE TABLE IF NOT EXISTS home_iot.telemetry
(
    gateway_id LowCardinality(String),
    sensor_key LowCardinality(String),
    field_path String,
    event_time DateTime64(6, 'UTC'),
    received_at DateTime64(6, 'UTC'),
    sequence_number UInt64,
    source_timestamp String,
    value_type LowCardinality(String),
    value_json String,
    value_number Nullable(Float64)
)
ENGINE = ReplacingMergeTree
ORDER BY (gateway_id, sensor_key, field_path, event_time, received_at, sequence_number);
