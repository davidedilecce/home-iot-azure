# IoT Hub telemetry in ClickHouse

The Python Azure Function reads the `messages/events` endpoint built into IoT Hub. It expands every `value` payload into one ClickHouse row per scalar and inserts the rows together in a batch.

For example, `{"key":"air_quality_sensor","value":{"temperature":21.4,"battery":88,"alarm":false},"timestamp":"2026-11-19T15:42:00+01:00"}` produces three rows.

| `sensor_key` | `field_path` | `value_type` | `value_json` | `value_number` |
| --- | --- | --- | --- | --- |
| `air_quality_sensor` | `/temperature` | `number` | `21.4` | `21.4` |
| `air_quality_sensor` | `/battery` | `number` | `88` | `88` |
| `air_quality_sensor` | `/alarm` | `boolean` | `false` | `NULL` |

Paths use JSON Pointer. A nested field can appear as `/zones/0/humidity`, and a scalar used as the entire `value` has an empty path. Explicit JSON `null` gets its own row. Empty arrays and objects have no scalar rows. `value_json` retains the JSON scalar, including text and booleans. `value_number` converts numbers to `Float64` for charting.

`gateway_id` is the IoT Hub device ID. `received_at` is when IoT Hub enqueued the message. `event_time` uses the gateway timestamp if it includes a UTC offset and fits the ClickHouse timestamp range. With the current forwarder, the timestamp has no offset, so `event_time` uses `received_at` and `source_timestamp` preserves the original string.

## Prepare ClickHouse and IoT Hub

1. Run [schema.sql](schema.sql) as a ClickHouse administrator. Create a dedicated writer such as `iot_ingest` and grant it `INSERT` and `SHOW COLUMNS` on `home_iot.telemetry`. The Function connects to the secure ClickHouse HTTP endpoint, normally port `8443` on ClickHouse Cloud. [ClickHouse Python client](https://clickhouse.com/integrations/python)
2. In Azure, open the existing **IoT Hub → Built-in endpoints**. Create a consumer group called `clickhouse`. Select a shared access policy with **Service Connect** permissions and copy the **Event Hub-compatible endpoint** connection string and **Event Hub-compatible name**. [IoT Hub built-in endpoint](https://learn.microsoft.com/en-us/azure/iot-hub/iot-hub-devguide-messages-read-builtin)

## Deploy the Function

1. In the Azure portal, create a **Function App** on **Flex Consumption** with **Python 3.12**, or use an existing Python Function App dedicated to this project. Choose a supported region near the hub. The app's storage account also holds the Event Hubs checkpoints. [Create a Flex Consumption app](https://learn.microsoft.com/en-us/azure/azure-functions/flex-consumption-how-to)
2. In the Function App, open **Settings → Environment variables** and set these application settings. Enter the connection string and password in Azure or use Key Vault references. [Configure Azure Function app settings](https://learn.microsoft.com/en-us/azure/azure-functions/functions-how-to-use-azure-function-app-settings)

   | Setting | Value |
   | --- | --- |
   | `IOT_HUB_EVENTS` | IoT Hub's Event Hub-compatible connection string from **Built-in endpoints** |
   | `IOT_HUB_EVENT_HUB_NAME` | IoT Hub's Event Hub-compatible name from the same pane |
   | `IOT_HUB_CONSUMER_GROUP` | `clickhouse` |
   | `CLICKHOUSE_HOST` | ClickHouse hostname without a scheme or port |
   | `CLICKHOUSE_PORT` | `8443` by default |
   | `CLICKHOUSE_DATABASE` | `home_iot` by default |
   | `CLICKHOUSE_USER` | Dedicated ClickHouse writer username |
   | `CLICKHOUSE_PASSWORD` | Password for that writer |

3. Install Azure Functions Core Tools v4 and publish from the repository root after signing in with `az login`. Replace `YOUR_FUNCTION_APP` with the name you created. [Publish a Flex Consumption app](https://learn.microsoft.com/en-us/azure/azure-functions/flex-consumption-how-to)

   ```bash
   cd telemetry_to_clickhouse
   func azure functionapp publish YOUR_FUNCTION_APP
   ```

For a local run, copy [local.settings.example.json](local.settings.example.json) to `local.settings.json`, fill in the same settings, and point `AzureWebJobsStorage` at running Azurite or a test storage account. From this folder, install `requirements.txt` into a Python 3.12 virtual environment, activate it, and run `func start`. Use a separate consumer group for a local run alongside the deployed Function.

## Verify the rows

Trigger a sensor update and check the Function log for `Inserted … telemetry values into ClickHouse`. Then query ClickHouse.

```sql
SELECT gateway_id, sensor_key, field_path, event_time, value_type, value_json
FROM home_iot.telemetry FINAL
ORDER BY received_at DESC
LIMIT 20;
```

With no checkpoint for the consumer group, the Function starts with the oldest messages still retained in IoT Hub. ClickHouse write errors fail the invocation and retry with backoff, so the trigger does not advance the partition's checkpoint while that invocation is retrying. Unread messages can still expire during an extended outage. Malformed payloads are logged by sequence number and skipped so they do not stall later readings. [Azure Functions retry behavior](https://learn.microsoft.com/en-us/azure/azure-functions/functions-bindings-error-pages)

`ReplacingMergeTree` uses the same sorting key when Azure delivers the same stream event again. `FINAL` collapses those copies at query time before background merges finish. Separate publications to IoT Hub get distinct stream sequence numbers and are stored as separate readings. [ReplacingMergeTree](https://clickhouse.com/docs/engines/table-engines/mergetree-family/replacingmergetree)
