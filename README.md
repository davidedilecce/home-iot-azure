# home-iot-azure

An end-to-end home IoT pipeline that sends Zigbee readings from a Raspberry Pi to Azure. ClickHouse stores the telemetry history, while PostgreSQL stores alarms and their current state.

## Architecture

![Home IoT architecture diagram showing Zigbee sensors, Home Assistant on a Raspberry Pi, Azure IoT Hub, the two containerized consumers, Blob Storage, PostgreSQL, and ClickHouse on AKS](docs/architecture.png)

1. **Home Assistant on Raspberry Pi** receives air-quality, smoke, leak, and smart-plug readings through Zigbee2MQTT. Mosquitto carries the local MQTT traffic on TCP 1883. The forwarder publishes the readings to Azure IoT Hub using MQTT over TLS on TCP 8883 with X.509 device authentication. It can also send a copy to a local test broker.
2. **Azure IoT Hub** exposes the telemetry stream through its built-in Event Hubs-compatible endpoint. The two consumers read the same stream independently using AMQP over TLS on TCP 5671. Each consumer saves its position in its own Azure Blob Storage container over HTTPS.
3. **Telemetry ingestion** writes one row per scalar reading to `home_iot.telemetry` in ClickHouse over HTTPS on TCP 8443. The deployed ingestion service runs in the Container Apps environment, and ClickHouse runs on AKS. The two virtual networks are connected through Azure VNet peering.
4. **Alarm detection** checks air-quality limits and sensor alarm flags. It records alarms in `public.alarms` in Azure PostgreSQL over TLS on TCP 5432 using private networking. An alarm can be `open`, `acknowledged`, or `closed`. The database permits one active alarm per gateway and type.
5. **Telemetry inquiry** exposes a GET endpoint that reads the latest stored measurements for a gateway from ClickHouse over HTTPS.
6. **Alarms API** lists alarms from PostgreSQL and lets operators acknowledge or close them over HTTPS.

## Components

| Component | What it does |
| --- | --- |
| Zigbee2MQTT Forwarder | Bridges Home Assistant's Mosquitto broker to IoT Hub and an optional test broker |
| Telemetry ingestion | Reads consumer group `clickhouse` and updates checkpoints in `telemetry-checkpoints` |
| Alarm detector | Reads consumer group `alarms-detector` and updates checkpoints in `alarms-checkpoints` |
| [Telemetry inquiry](telemetry_inquiry/README.md) | Returns the latest reading per measurement for a gateway |
| [Alarms API](alarms_api/README.md) | Lists, retrieves, acknowledges, and closes PostgreSQL alarms |
| Azure infrastructure | Provisions IoT Hub and AKS, with Kubernetes manifests for ClickHouse |


## Verify the pipeline

- **Gateway** — Trigger a sensor update and look for `[PRODUCTION] [PUBLISH]` in the Home Assistant add-on log.
- **Telemetry** — Look for `Inserted … telemetry values into ClickHouse` and run the [telemetry query](telemetry_ingestion/README.md#verify-the-rows).
- **Alarms** — Send an out-of-range reading from a test device. Check for `Opened alarm` and query [the corresponding PostgreSQL row](alarm_detector/README.md#verify-the-deployment). A repeated reading leaves one active alarm for that gateway and type.

The [example sensor payloads](docs/payload_examples/) show the JSON received by both consumers. The [ClickHouse examples](telemetry_ingestion/examples.md) trace individual MQTT messages through to database rows.

## License

[MIT](LICENSE)
