# Alarm detector

The detector reads telemetry from Azure IoT Hub and writes alarms to PostgreSQL. The deployed worker is the `alarm-detector` Container App in `cae-home-iot`.

## Detection rules

Edit [air_quality_thresholds.json](air_quality_thresholds.json) and restart the worker to apply changes. Each field can have a minimum, a maximum, or both. Values equal to the limits are within range.

| Sensor | Reading that opens an alarm |
| --- | --- |
| Air quality | Humidity outside 30–60%, temperature outside 18–26 °C, VOC above 2970 µg/m³, or an air-quality classification of `poor`, `unhealthy`, or `out_of_range`. The worker tracks each field separately, for example `air_quality/temperature`. |
| Smoke sensor | The current worker checks `value.alarm` for `true`. Confirm the field on your detector before relying on this rule to distinguish detected smoke from a siren alarm. The [sample payload](../docs/payload_examples/smoke.json) shows that `alarm` and `smoke` can differ. |
| Water leak sensor | `value.water_leak` is `true`. |

The initial VOC limit matches the transition from `moderate` to `poor` in the Develco converter. [Zigbee2MQTT converter](https://github.com/Koenkk/zigbee-herdsman-converters/blob/master/src/lib/develco.ts)

## Environment variables

Create the `alarms-detector` consumer group on the IoT Hub built-in endpoint and the `alarms-checkpoints` container in Blob Storage. The worker reads the oldest retained event when a partition has no checkpoint.

| Variable | Value |
| --- | --- |
| `IOT_HUB_EVENTS` | Event Hubs-compatible IoT Hub connection string. Store as a secret. |
| `IOT_HUB_EVENT_HUB_NAME` | Event Hubs-compatible name. Optional when the connection string includes `EntityPath`. |
| `IOT_HUB_CONSUMER_GROUP` | `alarms-detector` |
| `CHECKPOINT_STORAGE_CONNECTION_STRING` | Storage connection string. Store as a secret. |
| `CHECKPOINT_CONTAINER` | `alarms-checkpoints` |
| `POSTGRES_DSN` | PostgreSQL connection string. Store as a secret. See [.env.example](.env.example). |

## PostgreSQL

Set `POSTGRES_DSN` using [.env.example](.env.example). Use the Azure PostgreSQL server hostname for TLS verification and store the connection string as a secret in Container Apps. The worker applies [schema.sql](schema.sql) on startup, before it starts reading IoT Hub events. The target database must exist, and the configured PostgreSQL user needs permission to create objects in its `public` schema, as the database owner can by default.

Each new alarm produces an `Opened alarm` warning with its database ID, gateway, timestamp, and measured value.

| Status | Meaning |
| --- | --- |
| `open` | Detected and awaiting review |
| `acknowledged` | Reviewed and still active |
| `closed` | Closed by an operator |

Only one alarm per gateway and type can be active. A normal measurement leaves the alarm in its current state. An operator can acknowledge or close it using its ID. Replace `123` with the alarm ID.

```sql
UPDATE public.alarms
SET status = 'acknowledged', acknowledged_at = now()
WHERE id = 123 AND status = 'open';

UPDATE public.alarms
SET status = 'closed', closed_at = now()
WHERE id = 123 AND status IN ('open', 'acknowledged');
```

After closure, a new event can open another alarm of that type. The worker stores the source event identity on each alarm it opens, which prevents the same event from reopening that alarm on replay. Events ignored while an alarm is active leave no row. The worker updates the Blob Storage checkpoint after the database transaction commits.

## Run the worker

Install [requirements.txt](requirements.txt), export the environment variables from [.env.example](.env.example), and run `python -m alarm_detector.alarm_detector` from the repository root.

To publish the image to Azure Container Registry, run these commands from the repository root. Use a new tag for each release.

```sh
registry_name='YOUR_ACR_NAME'
login_server=$(az acr show --name "$registry_name" --query loginServer -o tsv)
image="$login_server/alarm-detector:YOUR_RELEASE_TAG"

az acr login --name "$registry_name" &&
  docker build --platform linux/amd64 -f alarm_detector/Dockerfile -t "$image" . &&
  docker push "$image"
```

Deploy the image to a Container Apps environment that can reach PostgreSQL over its private endpoint or VNet integration. Set the environment variables above, disable ingress, and set the minimum replica count to one. The image starts the Python worker directly. [Container Apps scaling](https://learn.microsoft.com/azure/container-apps/scale-app)

## Verify the deployment

1. Open **Monitoring → Log stream** in the Container App and look for `Listening to IoT Hub events`. The worker logs this after initializing PostgreSQL.
2. From a dedicated IoT Hub test device, publish the same out-of-range reading twice, for example `{"key":"air_quality_sensor","value":{"temperature":55}}`. Look for one `Opened alarm` warning for that test gateway and type.
3. Run the query below from a PostgreSQL client with access to the private VNet. You can also open [the Container App console](https://learn.microsoft.com/azure/container-apps/container-console) and use the installed `psycopg` client with `POSTGRES_DSN`.

```sql
SELECT id, gateway_id, alarm_type, observed_value, status, event_time, opened_at
FROM public.alarms
WHERE gateway_id = 'YOUR_TEST_DEVICE_ID'
  AND alarm_type = 'air_quality/temperature'
ORDER BY id DESC;
```
