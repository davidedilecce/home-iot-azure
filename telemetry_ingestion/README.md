# Telemetry ingestion

This worker reads the built-in endpoint of Azure IoT Hub and writes one row per scalar in the payload's `value` to ClickHouse. Field paths use JSON Pointer, such as `/temperature` or `/zones/0/humidity`. The gateway ID comes from the connection metadata. If a message has no usable timestamp with a UTC offset, the worker uses the IoT Hub enqueue time.

[MQTT-to-ClickHouse examples](examples.md)

## Setup

1. Apply [schema.sql](schema.sql). Grant the worker's ClickHouse user `INSERT` and `SHOW COLUMNS` on `home_iot.telemetry`.
2. Create an IoT Hub consumer group named `clickhouse` and a private Blob Storage container named `telemetry-checkpoints`.
3. Use [.env.example](.env.example) to configure the worker. Set `IOT_HUB_EVENTS` to the Event Hubs-compatible connection string with Service Connect permissions. Set `IOT_HUB_EVENT_HUB_NAME` if the string has no `EntityPath`. Store the connection strings and password as secrets.
4. For a private CA, bundle `utils/clickhouse-ca.crt` at build time or mount the PEM file and set `CLICKHOUSE_CA_CERT` to its path. A relative path resolves from `utils/`. The client uses its default trust bundle when neither option is set.

## Run and verify

See the [Azure deployment guide](../infra/azure/README.md#deploy-the-container-apps) for the image and app settings. The worker needs at least one replica, no ingress, and network access to ClickHouse over HTTPS.

For local development, install [requirements.txt](requirements.txt), export the environment settings, and run from the repository root.

```sh
python -m telemetry_ingestion.telemetry_ingestion
```

Send a reading with the [gateway simulator](../zigbee2mqtt_forwarder/README.md#simulate-a-gateway). Look for `Inserted … telemetry values into ClickHouse` in the worker log and query the rows.

```sql
SELECT gateway_id, sensor_key, field_path, event_time, value_json
FROM home_iot.telemetry FINAL
WHERE gateway_id = 'YOUR_TEST_DEVICE_ID'
ORDER BY received_at DESC
LIMIT 20;
```

The worker saves a checkpoint after a successful batch. Without a checkpoint it reads the oldest retained events. Use `FINAL` to collapse duplicate rows if a committed batch is replayed.

An [optional AKS manifest](../infra/kubernetes/telemetry-ingestion.yaml) uses the same image. Set its image to your registry tag and create the `telemetry-ingestion` Kubernetes Secret from the worker environment. Stop the Container App worker before switching to the AKS worker with the same consumer group and checkpoint container.
