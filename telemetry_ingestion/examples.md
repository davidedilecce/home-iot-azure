# Telemetry payload examples from Raspberry Pi to ClickHouse

A smart plug publishes its state, power, and energy. A water leak sensor publishes its leak status and battery level. If both messages arrive in the same batch, the worker writes five rows to `home_iot.telemetry` in one insert.

## MQTT messages on the Raspberry Pi

Zigbee2MQTT publishes these example readings to Mosquitto. The forwarder takes the sensor name from the final segment of each topic. [Forwarder code](../zigbee2mqtt_forwarder/zigbee2mqtt_forwarder.py#L230)

| MQTT topic | Message body |
| --- | --- |
| `/config/zigbee2mqtt/smart_plug_sensor` | `{"state":"ON","power":37.6,"energy":1.24}` |
| `/config/zigbee2mqtt/water_leak_sensor` | `{"water_leak":false,"battery":92}` |

## Device messages sent to IoT Hub

The forwarder puts the sensor name in `key`, the MQTT message body in `value`, and its current time in `timestamp`. It sends this JSON over MQTT with TLS to IoT Hub. The example clock uses Europe/Rome time. [Forwarder code](../zigbee2mqtt_forwarder/zigbee2mqtt_forwarder.py#L109)

```json
{
  "key": "smart_plug_sensor",
  "value": {
    "state": "ON",
    "power": 37.6,
    "energy": 1.24
  },
  "timestamp": "2026-11-20T12:46:10.125000"
}
```

```json
{
  "key": "water_leak_sensor",
  "value": {
    "water_leak": false,
    "battery": 92
  },
  "timestamp": "2026-11-20T12:46:11.250000"
}
```

## Events received by the worker

The [worker](telemetry_ingestion.py) reads from `messages/events`, the Event Hubs-compatible endpoint built into IoT Hub. It takes `gateway_id` from the connected device identity and reads the enqueue time and sequence number from the event metadata.

| `gateway_id` | `sensor_key` | `sequence_number` | `received_at` (UTC) |
| --- | --- | ---: | --- |
| `gateway-01` | `smart_plug_sensor` | 1201 | `2026-11-20 11:46:10.280000` |
| `gateway-01` | `water_leak_sensor` | 1202 | `2026-11-20 11:46:11.420000` |

The worker keeps the message's `timestamp` in `source_timestamp`. The forwarder sends that timestamp without a UTC offset, so the worker uses the IoT Hub enqueue time for `event_time` as well as `received_at`.

## Rows written to ClickHouse

The worker creates one row per scalar field in `value` and sends the batch to ClickHouse over HTTPS on port `8443`. Each row carries its original message's gateway ID, sequence number, and timestamps. The `value_json` column stores JSON text, so the string `"ON"` includes its JSON quotation marks. [ClickHouse schema](schema.sql)

| `sequence_number` | `sensor_key` | `field_path` | `value_type` | `value_json` |
| ---: | --- | --- | --- | --- |
| 1201 | `smart_plug_sensor` | `/state` | `string` | `"ON"` |
| 1201 | `smart_plug_sensor` | `/power` | `number` | `37.6` |
| 1201 | `smart_plug_sensor` | `/energy` | `number` | `1.24` |
| 1202 | `water_leak_sensor` | `/water_leak` | `boolean` | `false` |
| 1202 | `water_leak_sensor` | `/battery` | `number` | `92` |

## Querying the power reading

Use `toFloat64OrNull` to read the example's power value as the number `37.6`.

```sql
SELECT event_time, toFloat64OrNull(value_json) AS power
FROM home_iot.telemetry FINAL
WHERE sensor_key = 'smart_plug_sensor'
  AND field_path = '/power'
  AND value_type = 'number'
ORDER BY event_time DESC;
```
