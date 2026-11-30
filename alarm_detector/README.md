# Alarm detector

This worker reads Azure IoT Hub events and opens alarms in PostgreSQL. It keeps one active alarm per gateway and type. Use the [Alarms API](../alarms_api/README.md) to acknowledge or close an alarm.

| Sensor | Opens an alarm when |
| --- | --- |
| Air quality | Humidity, temperature, or VOC is outside [the configured thresholds](air_quality_thresholds.json), or the sensor reports `poor`, `unhealthy`, or `out_of_range`. Values equal to the limits are in range. |
| Smoke | `value.alarm` is `true`. Check how your detector reports this field. The [sample](../docs/payload_examples/smoke.json) shows that it can differ from `value.smoke`. |
| Water leak | `value.water_leak` is `true`. |

## Setup

1. Create the `alarms-detector` IoT Hub consumer group, the private `alarms-checkpoints` Blob Storage container, and a PostgreSQL database.
2. Use [.env.example](.env.example) to configure the worker. Use the Event Hubs-compatible connection string with Service Connect permissions for `IOT_HUB_EVENTS`. Supply `IOT_HUB_EVENT_HUB_NAME` when the string has no `EntityPath`. Store the connection strings and `POSTGRES_DSN` as secrets.
3. Use the PostgreSQL hostname for TLS verification. The worker initializes [schema.sql](schema.sql) on startup, so its login needs permission to create the table and indexes on a new database.

## Run and verify

See the [Azure deployment guide](../infra/azure/README.md#deploy-the-container-apps). Run at least one replica with ingress disabled and network access to PostgreSQL.

For local development, install [requirements.txt](requirements.txt), export the environment settings, and run from the repository root.

```sh
python -m alarm_detector.alarm_detector
```

Run the [simulator](../zigbee2mqtt_forwarder/README.md#simulate-a-gateway) with `--scenario alarms`. Check for `Opened alarm` in the log and list the alarms through the API. Repeat the scenario while the alarms are active to verify deduplication. Closing an alarm lets a fresh event open another alarm of that type.
