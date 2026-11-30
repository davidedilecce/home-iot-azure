# Telemetry inquiry

`GET /api/v1/telemetry` returns the latest ClickHouse reading for each requested measurement on one gateway.

```sh
curl -G 'https://YOUR_APP_HOST/api/v1/telemetry' \
  -H "x-functions-key: $TELEMETRY_INQUIRY_API_KEY" \
  --data-urlencode 'gatewayId=YOUR_TEST_DEVICE_ID' \
  --data-urlencode 'measurement=temperature'
```

`gatewayId` is the IoT Hub device ID. Omit `measurement` for all [supported measurements](../domain/measurement_enum.py). Each reading includes `sensorKey`, `value`, `eventTime`, and `receivedAt`. An unknown gateway returns an empty `measurements` list. Missing or invalid credentials return 401, missing or invalid query values return 400, and ClickHouse failures return 503.

## Run

Copy [.env.example](.env.example) for the settings. Grant the ClickHouse user `SELECT` on `home_iot.telemetry`. Use [the same CA configuration as ingestion](../telemetry_ingestion/README.md#setup). Store the password and API key as secrets.

Enable HTTP ingress on target port `8000` when [deploying to Azure](../infra/azure/README.md#deploy-the-container-apps). The app needs network access to the ClickHouse HTTPS endpoint.

For local development, install [requirements.txt](requirements.txt), export the settings, and run from the repository root.

```sh
python -m uvicorn telemetry_inquiry.telemetry_inquiry:app --port 8000
```
