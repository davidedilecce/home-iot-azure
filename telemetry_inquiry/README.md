# Telemetry inquiry

`telemetry-inquiry` is an Azure Container App that serves the latest telemetry from ClickHouse using the [Python API](telemetry_inquiry.py).

## API

`GET /api/telemetry-inquiry`

| Query parameter | Required | Description |
| --- | --- | --- |
| `gatewayId` | Yes | The device ID registered in IoT Hub. |
| `measurement` | No | A case-sensitive value from the [measurement enum](telemetry_inquiry.py), for example `temperature`, `humidity`, `voc`, `voltage`, or `power`. |

Pass the configured `TELEMETRY_INQUIRY_API_KEY` value in the `x-functions-key` header. Missing or invalid keys return HTTP 401.

```sh
curl -G 'https://YOUR_CONTAINER_APP_HOST/api/telemetry-inquiry' \
  -H "x-functions-key: $TELEMETRY_INQUIRY_API_KEY" \
  --data-urlencode 'gatewayId=gateway-1' \
  --data-urlencode 'measurement=temperature'
```

The response contains the latest stored value for each requested measurement. If several sensors on the gateway report the same measurement, the read with the latest event time wins. The response identifies the source sensor and includes both the event time and the time IoT Hub received it. A stored JSON null is returned as null. Unknown gateways and measurements with no readings return an empty `measurements` array. Omitting `measurement` returns all supported measurements that have readings. A missing gateway ID or unsupported measurement returns HTTP 400. ClickHouse failures return HTTP 503.

```json
{
  "gatewayId": "gateway-1",
  "measurements": [
    {
      "measurement": "temperature",
      "sensorKey": "air_quality_sensor",
      "value": 22.3,
      "eventTime": "2026-11-23T10:30:00+00:00",
      "receivedAt": "2026-11-23T10:30:01+00:00"
    }
  ]
}
```

## Configure and deploy

The Container App needs access to the private ClickHouse HTTPS endpoint. Use a ClickHouse login with `SELECT` on `home_iot.telemetry`. Use [.env.example](.env.example) as the environment template. Configure `CLICKHOUSE_PASSWORD` and `TELEMETRY_INQUIRY_API_KEY` as Container App secrets, then reference them from their environment variables.

Place the public ClickHouse CA certificate at `certs/clickhouse-ca.crt` in the repository root. The image uses the same local certificate as the ingestion image. Git ignores the certificate. Build from the repository root.

```sh
docker build --platform linux/amd64 -f telemetry_inquiry/Dockerfile -t telemetry-inquiry .
```

Push the image to your registry and create a Container App named `telemetry-inquiry` in `cae-home-iot` or another environment that can reach ClickHouse. Leave **Optimize for Azure Functions** unchecked and enable HTTP ingress with target port **8000**. The image sets `CLICKHOUSE_CA_CERT=clickhouse-ca.crt`. [Container Apps ingress](https://learn.microsoft.com/azure/container-apps/ingress-how-to)

For local development, install [requirements.txt](requirements.txt) and export the settings from [.env.example](.env.example). From the repository root, point the API to the local copy of the CA and start it.

```sh
export CLICKHOUSE_CA_CERT=../certs/clickhouse-ca.crt
python -m uvicorn telemetry_inquiry.telemetry_inquiry:app --port 8000
```
