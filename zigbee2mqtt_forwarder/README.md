# Zigbee2MQTT forwarder

The forwarder subscribes to four sensor topics on the local Mosquitto broker. It sends each reading to Azure IoT Hub over MQTT with TLS, to an MQTT test broker, or to both. The forwarded JSON includes `key`, `value`, and a UTC `timestamp`.

## Install on Home Assistant OS

1. Copy this directory into Home Assistant's local apps directory using the Samba app or another file transfer method.
2. Refresh the Home Assistant app store. Install **Zigbee2MQTT Forwarder** from **Local apps**. Supervisor builds the image for AMD64 or ARM64. [Local app installation](https://contributors.home-assistant.io/apps/first-app/#5-install-the-update)
3. Configure the app with the options below. Set the Zigbee2MQTT base topic to `/config/zigbee2mqtt` and use the sensor names in the topic table. [Zigbee2MQTT MQTT settings](https://www.zigbee2mqtt.io/guide/configuration/mqtt.html)
4. For Azure, [register the device and configure X.509](../infra/azure/gateway-x509.md). Put its PEM files in the app's configuration directory, available as `/config` inside the app.
5. Start the forwarder and [verify forwarding](#verify-forwarding) before enabling start on boot.

## Settings

| Option | Value |
| --- | --- |
| `GATEWAY_ID` | Gateway ID used in the test broker topic. |
| `LOCAL_BROKER`, `LOCAL_PORT` | Source broker, for example `core-mosquitto` and `1883`. |
| `LOCAL_USER`, `LOCAL_PASS` | Source broker credentials when required. |
| `TEST_BROKER`, `TEST_PORT` | Optional MQTT test broker. Defaults to port `1883`. |
| `TEST_USER`, `TEST_PASS` | Test broker credentials when required. |
| `PRODUCTION_BROKER` | Optional IoT Hub hostname, for example `example.azure-devices.net`. |
| `IOTHUB_DEVICE_ID` | Device ID registered in IoT Hub. Defaults to `GATEWAY_ID`. |
| `PRODUCTION_CERT_FILE`, `PRODUCTION_KEY_FILE` | Client X.509 certificate and key paths. |
| `PRODUCTION_KEY_PASSWORD`, `PRODUCTION_CA_FILE` | Optional key passphrase and PEM trust bundle. |

Set at least one destination and configure username and password together for each MQTT broker that requires them. Save and restart the app after changing its settings.

| Sensor | Incoming topic | Test broker topic |
| --- | --- | --- |
| Air quality | `/config/zigbee2mqtt/air_quality_sensor` | `gateways/<GATEWAY_ID>/sensors/air_quality/get` |
| Smart plug | `/config/zigbee2mqtt/smart_plug_sensor` | `gateways/<GATEWAY_ID>/sensors/smart_plug/get` |
| Smoke | `/config/zigbee2mqtt/smoke_sensor` | `gateways/<GATEWAY_ID>/sensors/smoke/get` |
| Water leak | `/config/zigbee2mqtt/water_leak_sensor` | `gateways/<GATEWAY_ID>/sensors/water_leak/get` |

## Simulate a gateway

Use an MQTT broker reachable from your computer and a dedicated test device registered in IoT Hub with X.509 authentication. To try the simulator locally, use the same isolated broker for the source and test destination and leave the Azure settings unset.

From the repository root, install the forwarder dependencies in a Python 3.11 virtual environment.

```sh
python3.11 -m venv .venv-gateway
. .venv-gateway/bin/activate
python -m pip install -r zigbee2mqtt_forwarder/requirements.txt
```

Start the real forwarder in the first terminal. Substitute the test device ID, broker and certificate paths.

```sh
export GATEWAY_ID=gateway-test
export LOCAL_BROKER=127.0.0.1
export LOCAL_PORT=1883
export TEST_BROKER=127.0.0.1
export PRODUCTION_BROKER=YOUR_HUB.azure-devices.net
export PRODUCTION_CERT_FILE=/path/to/device.pem
export PRODUCTION_KEY_FILE=/path/to/device-key.pem
python -m zigbee2mqtt_forwarder.zigbee2mqtt_forwarder
```

After the forwarder reports a broker connection, activate the same virtual environment in a second terminal and publish to the source broker. Set `LOCAL_USER` and `LOCAL_PASS` in both terminals when required.

```sh
. .venv-gateway/bin/activate
python -m zigbee2mqtt_forwarder.simulate_gateway --host 127.0.0.1 --scenario normal
python -m zigbee2mqtt_forwarder.simulate_gateway --host 127.0.0.1 --scenario alarms
```

The simulator uses the [example payloads](../docs/payload_examples/). The `normal` scenario stays within the alert limits. The `alarms` scenario triggers air quality, smoke, and leak alarms.

## Verify forwarding

Check the forwarder log for `[TEST] [PUBLISH]` and `[PRODUCTION] [PUBLISH]` for the destinations you enabled. The production entry means IoT Hub acknowledged the MQTT message. Monitor incoming events with the Azure CLI IoT extension or check the [telemetry API](../telemetry_inquiry/README.md) for the test device ID.

```sh
az iot hub monitor-events --hub-name YOUR_HUB --device-id gateway-test
```

If the source broker connects but nothing forwards, compare the published MQTT topic with the table, including the leading slash. If Azure rejects the connection, check the hostname, certificate, and registered device ID. The forwarder retains up to 1,000 pending Azure messages in memory while connected or retrying.

[Azure IoT Hub MQTT](https://learn.microsoft.com/azure/iot-hub/iot-mqtt-connect-to-iot-hub) · [Diagnose device connectivity](https://learn.microsoft.com/azure/iot-hub/iot-hub-troubleshoot-connectivity)
