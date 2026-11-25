# Telemetry ingestion

The [Python worker](telemetry_ingestion.py) reads the `messages/events` endpoint built into IoT Hub. It expands each `value` payload into one ClickHouse row per scalar and inserts the rows in a batch. The deployed worker runs in Azure Container Apps. ClickHouse runs on AKS and exposes a private HTTPS endpoint.

See the [telemetry payload examples](examples.md) for two MQTT messages traced from the Raspberry Pi to the ClickHouse rows.

For example, `{"key":"air_quality_sensor","value":{"temperature":21.4,"battery":88,"alarm":false},"timestamp":"2026-11-19T15:42:00+01:00"}` produces three rows.

| `sensor_key` | `field_path` | `value_type` | `value_json` |
| --- | --- | --- | --- |
| `air_quality_sensor` | `/temperature` | `number` | `21.4` |
| `air_quality_sensor` | `/battery` | `number` | `88` |
| `air_quality_sensor` | `/alarm` | `boolean` | `false` |

Paths use JSON Pointer. A nested field can appear as `/zones/0/humidity`, and a scalar used as the entire `value` has an empty path. Explicit JSON `null` gets its own row. Empty arrays and objects have no scalar rows. `value_json` retains the JSON scalar, including text and booleans.

`gateway_id` is the IoT Hub device ID. `received_at` is when IoT Hub enqueued the message. `event_time` uses the gateway timestamp if it includes a UTC offset and fits the ClickHouse timestamp range. With the current forwarder, the timestamp has no offset, so `event_time` uses `received_at` and `source_timestamp` preserves the original string.

## Prepare ClickHouse and IoT Hub

1. Run [schema.sql](schema.sql) as a ClickHouse administrator. Create a dedicated writer such as `iot_ingest` and grant it `INSERT` and `SHOW COLUMNS` on `home_iot.telemetry`. Enable the [private HTTPS endpoint](../infra/azure/README.md#enable-private-https-for-clickhouse) and place its public CA certificate at `utils/clickhouse-ca.crt` in the repository root. Both ClickHouse containers build from this local certificate, which Git ignores.
2. In Azure, open the existing **IoT Hub → Built-in endpoints**. Create a consumer group called `clickhouse`. Select a shared access policy with **Service Connect** permissions and copy the **Event Hub-compatible endpoint** connection string and **Event Hub-compatible name**. [IoT Hub built-in endpoint](https://learn.microsoft.com/en-us/azure/iot-hub/iot-hub-devguide-messages-read-builtin)
3. In an Azure Storage account reachable from the worker, create a private blob container named `telemetry-checkpoints`. The worker uses it to store offsets and partition ownership. [Event Hubs checkpoint store](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-python-get-started-send)

## Build and publish the worker image

Run these commands from the repository root. Use a new tag for each release. [Azure Container Registry](https://learn.microsoft.com/en-us/azure/container-registry/container-registry-get-started-docker-cli)

```bash
registry_name='YOUR_ACR_NAME'
login_server=$(az acr show --name "$registry_name" --query loginServer -o tsv)
image="$login_server/telemetry-ingestion:YOUR_RELEASE_TAG"

test -s utils/clickhouse-ca.crt &&
  az acr login --name "$registry_name" &&
  docker build --platform linux/amd64 -f telemetry_ingestion/Dockerfile -t "$image" . &&
  docker push "$image"
```

## Environment variables

Use [.env.example](.env.example) as the template. Give each consumer its own group and checkpoint container. Store `IOT_HUB_EVENTS`, `CHECKPOINT_STORAGE_CONNECTION_STRING`, and `CLICKHOUSE_PASSWORD` as secrets.

| Setting | Value |
| --- | --- |
| `IOT_HUB_EVENTS` | Event Hub-compatible connection string |
| `IOT_HUB_EVENT_HUB_NAME` | Event Hub-compatible name. Optional if the string includes `EntityPath`. |
| `IOT_HUB_CONSUMER_GROUP` | `clickhouse` |
| `CHECKPOINT_STORAGE_CONNECTION_STRING` | Connection string for the checkpoint storage account |
| `CHECKPOINT_CONTAINER` | `telemetry-checkpoints` |
| `CLICKHOUSE_HOST` | Private ClickHouse IP matching the server certificate |
| `CLICKHOUSE_PORT` | `8443` |
| `CLICKHOUSE_CA_CERT` | Optional CA override. Defaults to `clickhouse-ca.crt`, resolved relative to `utils/`. |
| `CLICKHOUSE_DATABASE` | `home_iot` |
| `CLICKHOUSE_USER` | Dedicated ClickHouse writer |
| `CLICKHOUSE_PASSWORD` | Password for that writer |

## Deploy in Azure Container Apps

1. Use an environment with access to the private ClickHouse load balancer on TCP 8443. The project uses `cae-home-iot` and reaches ClickHouse through VNet peering. See [Azure networking](../infra/azure/README.md#container-apps-and-private-networking).
2. Update the deployed telemetry app to use the new image tag. For a fresh deployment, create a Container App named `telemetry-ingestion` with ingress disabled and at least one replica. [Container Apps scale settings](https://learn.microsoft.com/azure/container-apps/scale-app)
3. Assign the environment variables above. Open **Monitoring → Log stream** and look for `Listening to IoT Hub telemetry` followed by an insert message.

## Deploy the worker on AKS

The Kubernetes manifest can run the worker in the ClickHouse cluster. When replacing a worker that uses the same consumer group and checkpoint container, stop that worker before deploying `telemetry-ingestion` so it can resume from the existing checkpoint.

Grant the AKS kubelet identity access to pull the image. For a registry with **RBAC Registry Permissions**, run the following once. For an ABAC-enabled registry, assign **Container Registry Repository Reader** to the kubelet identity. [AKS and ACR integration](https://learn.microsoft.com/en-us/azure/aks/cluster-container-registry-integration)

```bash
az aks update --resource-group rg-home-iot --name home-iot-clickhouse \
  --attach-acr "$registry_name"
```

Use the [AKS connection steps](../infra/azure/README.md#install-clickhouse-open-source-on-aks) to select the cluster. Copy [.env.example](.env.example) to `telemetry_ingestion/worker.env` and fill in the values. Enter one setting per line without shell quotes.

Create the Kubernetes Secret and deploy one replica from the [deployment manifest](../infra/kubernetes/telemetry-ingestion.yaml).

```bash
kubectl -n clickhouse create secret generic telemetry-ingestion \
  --from-env-file=telemetry_ingestion/worker.env \
  --dry-run=client -o yaml | kubectl apply -f -

kubectl set image --local -f infra/kubernetes/telemetry-ingestion.yaml \
  worker="$image" -o yaml | kubectl apply -f -

kubectl -n clickhouse rollout status deployment/telemetry-ingestion
kubectl -n clickhouse logs -f deployment/telemetry-ingestion
```

After changing the Secret, run `kubectl -n clickhouse rollout restart deployment/telemetry-ingestion` to reload the environment variables.

## Verify the rows

Trigger a sensor update and check the worker log for `Inserted … telemetry values into ClickHouse`. Then query ClickHouse.

```sql
SELECT gateway_id, sensor_key, field_path, event_time, value_type, value_json
FROM home_iot.telemetry FINAL
ORDER BY received_at DESC
LIMIT 20;
```

For a numeric query, convert the stored value with `toFloat64OrNull`.

```sql
SELECT avg(toFloat64OrNull(value_json)) AS mean_temperature
FROM home_iot.telemetry FINAL
WHERE sensor_key = 'air_quality_sensor'
  AND field_path = '/temperature'
  AND value_type = 'number';
```

With no checkpoint in the configured blob container, the worker starts with the oldest messages still retained in IoT Hub. A failed insert leaves the checkpoint in place, so the worker resumes from the last saved offset at restart. A failed checkpoint after a successful insert can replay rows. Malformed payloads are logged by sequence number and skipped.

`ReplacingMergeTree` uses the same sorting key when Azure delivers the same stream event again. `FINAL` collapses those copies at query time before background merges finish. Separate publications to IoT Hub get distinct stream sequence numbers and are stored as separate readings. [ReplacingMergeTree](https://clickhouse.com/docs/engines/table-engines/mergetree-family/replacingmergetree)
