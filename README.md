# Home IoT on Azure

Send Zigbee sensor readings to Azure IoT Hub over MQTT. Store telemetry in ClickHouse, detect alarms in PostgreSQL, and read both through HTTP APIs.

![Home IoT pipeline architecture](docs/architecture.png)

| Component | Role |
| --- | --- |
| [Zigbee2MQTT forwarder](zigbee2mqtt_forwarder/README.md) | Forwards MQTT readings from Home Assistant or a simulated gateway. |
| [Telemetry ingestion](telemetry_ingestion/README.md) | Writes one ClickHouse row per reading field. |
| [Alarm detector](alarm_detector/README.md) | Opens PostgreSQL alarms when a reading violates a threshold or reports smoke or a leak. |
| [Telemetry inquiry](telemetry_inquiry/README.md) | Serves the latest readings by gateway. |
| [Alarms API](alarms_api/README.md) | Lists alarms and lets operators acknowledge or close them. |

## Hosting and free allowances

The project deploys its two workers and two APIs as Python containers on Azure Container Apps under the Consumption plan. Each image starts its own Python process independently of the Azure Functions runtime. The Container Apps environment connects to ClickHouse and PostgreSQL over private networking.

IoT Hub F1 and the Container Apps monthly free grant are separate allowances. Usage beyond those allowances and resources such as AKS and PostgreSQL can incur charges. [Container Apps billing](https://learn.microsoft.com/azure/container-apps/billing)

## Build the apps

Clone the repository and run these commands from its root. Docker builds the four Azure Container Apps for Linux AMD64. Use your own registry and an unused tag when [deploying to Azure](infra/azure/README.md).

```sh
docker build --platform linux/amd64 -f telemetry_ingestion/Dockerfile -t telemetry-ingestion .
docker build --platform linux/amd64 -f alarm_detector/Dockerfile -t alarm-detector .
docker build --platform linux/amd64 -f telemetry_inquiry/Dockerfile -t telemetry-inquiry .
docker build --platform linux/amd64 -f alarms_api/Dockerfile -t alarms-api .
```

Each app has an `.env.example` with its runtime settings. For a private ClickHouse CA, place the public CA certificate at `utils/clickhouse-ca.crt` before building both telemetry images, or mount it and set `CLICKHOUSE_CA_CERT` at runtime.

## Test without a Raspberry Pi

Follow the [gateway simulation guide](zigbee2mqtt_forwarder/README.md#simulate-a-gateway) to publish four [example sensor payloads](docs/payload_examples/) through Mosquitto and the real forwarder. With Azure configured, check the test gateway in the [telemetry API](telemetry_inquiry/README.md) and run the `alarms` scenario to test the [alarm endpoints](alarms_api/README.md).

Run the local test suite from the repository root with Python 3.13 in a virtual environment.

```sh
python -m pip install -r telemetry_ingestion/requirements.txt \
  -r alarm_detector/requirements.txt -r zigbee2mqtt_forwarder/requirements.txt
python -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)
