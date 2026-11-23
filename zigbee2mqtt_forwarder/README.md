# Zigbee2MQTT Forwarder for Home Assistant OS

The Zigbee coordinator on the Raspberry Pi receives sensor readings. Zigbee2MQTT publishes them to Mosquitto over local MQTT, typically on TCP 1883. The forwarder can send the same event to Azure IoT Hub and to an MQTT test broker, such as shiftr.io Desktop on a Mac.

```text
Zigbee2MQTT → Mosquitto on Home Assistant → Zigbee2MQTT Forwarder
                                          ├─→ Test · shiftr.io Desktop on a Mac
                                          └─→ Production · Azure IoT Hub
```

The local add-on supports 64-bit ARM and x86 installations of Home Assistant OS. If you are migrating from the `zigbee2mqtt-forwarder` Docker container, keep it available until you have tested the add-on.

See the [project architecture](../README.md#architecture) for the Azure consumers and the [example payloads](../docs/payload_examples/) for the JSON sent by the forwarder.

## 1. Copy and install the add-on

1. In Home Assistant, open **Settings → Apps → Install app**. Find **Samba share**, install it if needed, and open **Configuration**. Set a Samba username and password, save, and start the app. [Samba on Home Assistant OS](https://www.home-assistant.io/common-tasks/os/#installing-and-using-the-samba-share-app)
2. In Finder on your Mac, press **⌘K** and enter `smb://homeassistant.local`. If you access Home Assistant by IP address, use `smb://RASPBERRY_PI_IP`. Sign in with the Samba credentials and open the **`local_apps`** or **`addons`** share, whichever is available.
3. Copy the `zigbee2mqtt_forwarder` folder from this repository into the share. If it already exists, update its files, including the `translations` subfolder. Check that `config.yaml` is directly under `local_apps/zigbee2mqtt_forwarder/`, or the equivalent path on the `addons` share.
4. In Home Assistant, open **Settings → Apps → Install app → ⋮ → Check for updates**. Under **Local apps**, open **Zigbee2MQTT Forwarder** and select **Install**, or **Update** if it is already installed. Supervisor builds the image from the source files. [Install or update a local app](https://contributors.home-assistant.io/apps/first-app/#5-install-the-update)

```text
local_apps/
└── zigbee2mqtt_forwarder/
    ├── config.yaml
    ├── Dockerfile
    ├── requirements.txt
    ├── start_addon.py
    ├── zigbee2mqtt_forwarder.py
    └── translations/
        ├── en.yaml
        └── it.yaml
```

If the app or update is missing, refresh the browser page and check **Settings → System → Logs → Supervisor** for entries about `zigbee2mqtt_forwarder`. [Troubleshoot local apps](https://contributors.home-assistant.io/apps/first-app/#my-app-does-not-show-up)

## 2. Create a local broker user

1. Check `mqtt.server` in the Zigbee2MQTT configuration. This guide uses `mqtt://core-mosquitto:1883`, the address of the Home Assistant **Mosquitto broker** app. [Zigbee2MQTT MQTT configuration](https://www.zigbee2mqtt.io/guide/configuration/mqtt.html)
2. In Home Assistant, open **Settings → People → Users** and add a user such as `mqtt_forwarder`. Set a password and leave **Administrator** off. If the **Users** tab is hidden, enable **Advanced mode** in your profile. Mosquitto accepts Home Assistant users and reserves the names `homeassistant` and `addons`. [Home Assistant Mosquitto authentication](https://github.com/home-assistant/apps/blob/master/mosquitto/DOCS.md#how-to-use)
3. Enter the credentials in the forwarder's `LOCAL_USER` and `LOCAL_PASS` fields. You can also use an existing MQTT account that the broker authorizes.

## 3. Set up the test broker on macOS

1. Download and open **shiftr.io Desktop**. On an Apple Silicon Mac, choose **macOS App → DMG ARM64**. The app shows clients, topics, and messages in real time. The default MQTT TCP port is `1883`. If another process is using it, check which port the app selected. [shiftr.io Desktop downloads](https://shiftr.io/desktop/) · [MQTT ports](https://shiftr.io/docs/broker/mqtt-interface/#ports)
2. Find the Mac's local hostname in **System Settings → General → Sharing**. You can also run `scutil --get LocalHostName` in Terminal and append `.local` to the result. Set `TEST_BROKER` to that full name, such as `my-mac.local`. The Mac and Raspberry Pi must be able to reach each other on the local network. [Mac hostname](https://support.apple.com/en-us/guide/mac-help/mchlp1177/mac) · [Home Assistant local DNS](https://contributors.home-assistant.io/os/supervisor/plugins/)
3. If the Raspberry Pi cannot resolve the `.local` name, reserve an IPv4 address for the Mac in your router's DHCP settings and use that address in `TEST_BROKER`. If the Mac uses a rotating private Wi-Fi address, choose **Fixed** for that network before making the reservation. [DHCP reservation](https://www.tp-link.com/us/support/faq/1101/) · [Private Wi-Fi addresses on Mac](https://support.apple.com/en-us/102509)

## 4. Configure the forwarder in Home Assistant

Open **Settings → Apps → Zigbee2MQTT Forwarder → Configuration**. The add-on provides English and Italian labels and field descriptions. The table uses the option keys shown under **⋮ → Edit in YAML**. For broker addresses, enter the hostname or IP address alone. Enter ports in their own fields. [Home Assistant app options](https://contributors.home-assistant.io/apps/guides/options/)

| Option | Value |
| --- | --- |
| `GATEWAY_ID` | Gateway identifier. Keep the existing ID when migrating from the old forwarder. |
| `LOCAL_BROKER` | `core-mosquitto` |
| `LOCAL_PORT` | `1883` |
| `LOCAL_USER` | For example, `mqtt_forwarder` |
| `LOCAL_PASS` | Password for the local MQTT user |
| `TEST_BROKER` | Any MQTT test broker hostname or IP address, such as your Mac's `.local` hostname |
| `TEST_PORT` | `1883`, or the MQTT TCP port shown in shiftr.io Desktop |
| `TEST_USER` | Test broker username, if required |
| `TEST_PASS` | Test broker password, if required |
| `PRODUCTION_BROKER` | Azure IoT Hub's classic or device hostname. Leave blank to disable Azure IoT Hub. |
| `IOTHUB_DEVICE_ID` | ID registered in IoT Hub. Defaults to `GATEWAY_ID`. |
| `PRODUCTION_CA_FILE` | Optional PEM CA file for server certificate verification. The system CAs are used by default. |
| `PRODUCTION_CERT_FILE` | Path to the PEM client certificate for mutual TLS. |
| `PRODUCTION_KEY_FILE` | Path to the corresponding PEM private key. |
| `PRODUCTION_KEY_PASSWORD` | Passphrase for an encrypted private key. |

Set both `TEST_BROKER` and `PRODUCTION_BROKER` to send to test and production at the same time. For a single destination, leave the other broker address blank. For an anonymous test broker, leave both `TEST_USER` and `TEST_PASS` blank. Select **Save** and restart the forwarder to apply the settings.

If a configuration field or the English help text is missing, check that you installed version **2.0.1** and copied the entire `translations` folder.

### Upgrade from 1.x

Keep your existing IoT Hub hostname, device ID and certificate paths. If Home Assistant still shows old options under **Edit in YAML**, remove `PRODUCTION_MODE`, `PRODUCTION_PORT`, `PRODUCTION_TLS`, `PRODUCTION_USER`, `PRODUCTION_PASS` and `PRODUCTION_CLIENT_ID`, then save. For an MQTT test broker, put its hostname and credentials in the corresponding `TEST_*` fields.

### Production on Azure IoT Hub with X.509

The add-on uses the official Azure IoT Device SDK to send JSON telemetry over MQTT with TLS on port 8883. Use the hub's classic hostname, such as `example.azure-devices.net`, or the device hostname, such as `example.device.azure-devices.net`. [Azure IoT Device SDK](https://github.com/Azure/azure-iot-sdk-python) · [IoT Hub endpoints](https://learn.microsoft.com/azure/iot-hub/iot-hub-devguide-endpoints)

1. In the Azure portal, open your IoT Hub and go to **Device management → Devices**. Register a device for the Raspberry Pi and choose **X.509** authentication. Use a certificate signed by a CA verified in the hub, or register the primary and secondary certificate thumbprints for a self-signed device. For a CA-signed certificate, set the device certificate's common name (`CN`) to the registered device ID. [Register a device](https://learn.microsoft.com/azure/iot-hub/create-connect-device) · [X.509 authentication](https://learn.microsoft.com/azure/iot-hub/authenticate-authorize-x509)
2. Copy the PEM client certificate and its private key to `app_configs/local_zigbee2mqtt_forwarder/` on the Raspberry Pi via Samba. Older installations use the `addon_configs` share. The add-on reads these files from `/config`. For a CA-signed certificate, include the required intermediate certificates after the client certificate in the PEM file. [App configuration files](https://contributors.home-assistant.io/apps/guides/options/#configuration-files-for-users) · [X.509 certificate chains](https://learn.microsoft.com/azure/iot-hub/authenticate-authorize-x509)
3. In the add-on's **Configuration** tab, enter the following settings with your actual hub hostname, device ID, and file paths.

   ```yaml
   PRODUCTION_BROKER: example.azure-devices.net
   IOTHUB_DEVICE_ID: gateway-01
   PRODUCTION_CERT_FILE: /config/mqtt-client.pem
   PRODUCTION_KEY_FILE: /config/mqtt-client-key.pem
   ```

4. If the private key is encrypted, set `PRODUCTION_KEY_PASSWORD` in **Configuration**. TLS uses the system CAs by default. Use `PRODUCTION_CA_FILE` if the server certificate requires an additional CA. [MQTT on IoT Hub](https://learn.microsoft.com/azure/iot-hub/iot-mqtt-connect-to-iot-hub)
5. Save and restart the forwarder. Run the command below and wait for a sensor update to verify telemetry. Use your hub name without `.azure-devices.net` and your registered device ID. [Azure IoT Hub event monitor](https://learn.microsoft.com/cli/azure/iot/hub#az-iot-hub-monitor-events)

   ```bash
   az iot hub monitor-events --hub-name example --device-id gateway-01
   ```

All sensors on the Raspberry Pi use the IoT Hub topic `devices/{deviceId}/messages/events/` with MQTT properties that identify the payload as UTF-8 JSON. The `key` field identifies the sensor. [Device-to-cloud telemetry](https://learn.microsoft.com/azure/iot-hub/iot-mqtt-connect-to-iot-hub#send-device-to-cloud-messages)

### Run the script directly

To run the script outside Home Assistant, use Python 3.11, the version used by the add-on. The pinned Azure SDK needs a TLS API that Python 3.14 and later removed. Install the dependencies from the repository root.

```bash
python3.11 -m pip install -r zigbee2mqtt_forwarder/requirements.txt
```

Use the option keys above as environment variables. The Python process must be able to read the PEM paths on its host. When using the add-on instead, set the options in **Configuration**. Docker installs the dependencies from the same [requirements file](requirements.txt).

## 5. Start and verify forwarding

1. If the old container is still running, stop it from the Raspberry Pi terminal with `docker stop CONTAINER_ID`. Keep it available in case you need to roll back.
2. Start **Zigbee2MQTT Forwarder** and open the **Log** tab. With both destinations configured, look for these three connection messages.

   ```text
   [LOCAL] Connected to the local broker at core-mosquitto:1883
   [TEST] Connected to the test broker at my-mac.local:1883
   [PRODUCTION] Connected to Azure IoT Hub at example.azure-devices.net:8883
   ```

3. Wait for a sensor update or trigger a test event. For the water leak sensor, Zigbee2MQTT publishes to `/config/zigbee2mqtt/water_leak_sensor`. Look for `[PUBLISH] water_leak_sensor` for each active destination. On the MQTT test broker, check `gateways/<GATEWAY_ID>/sensors/water_leak/get`. In IoT Hub, check that the gateway device's telemetry includes `key: water_leak_sensor`.
4. Once forwarding is verified, enable **Start on boot** on the add-on page.

Each destination uses a separate connection and reconnects automatically. The test broker receives QoS 0 messages. IoT Hub uses QoS 1 and can queue up to 1,000 messages in memory. A `[PRODUCTION] [PUBLISH]` entry means Azure acknowledged receipt. If the queue fills up, the forwarder drops new production messages and logs the drops. A restart clears the queue, and QoS 1 retries can produce duplicates. [Azure SDK send behavior](https://learn.microsoft.com/python/api/azure-iot-device/azure.iot.device.iothubdeviceclient#azure-iot-device-iothubdeviceclient-send-message)

### Topic mappings for the MQTT test broker

| Incoming topic | Destination topic |
| --- | --- |
| `/config/zigbee2mqtt/air_quality_sensor` | `gateways/<GATEWAY_ID>/sensors/air_quality/get` |
| `/config/zigbee2mqtt/smart_plug_sensor` | `gateways/<GATEWAY_ID>/sensors/smart_plug/get` |
| `/config/zigbee2mqtt/smoke_sensor` | `gateways/<GATEWAY_ID>/sensors/smoke/get` |
| `/config/zigbee2mqtt/water_leak_sensor` | `gateways/<GATEWAY_ID>/sensors/water_leak/get` |

### Troubleshoot connection and forwarding errors

- **`[LOCAL] ... not authorised`** means the broker refused the MQTT connection. Some versions report code `5`. Compare `LOCAL_BROKER` and `LOCAL_PORT` with Zigbee2MQTT's `mqtt.server`, check both credentials, and look for a corresponding entry in the **Mosquitto broker** log. Save changes and restart the forwarder. [MQTT 3.1.1 response codes](https://docs.oasis-open.org/mqtt/mqtt/v3.1.1/mqtt-v3.1.1.html)
- **`[TEST]` connection errors.** Check that shiftr.io Desktop is open, the Mac is reachable from the Raspberry Pi, and the port and credentials match the test broker.
- **`[PRODUCTION]` connection errors.** Check the IoT Hub hostname and the PEM paths. Verify that the device is enabled and that the certificate matches the registered identity. [IoT Hub troubleshooting](https://learn.microsoft.com/azure/iot-hub/iot-hub-troubleshoot-connectivity)
- **Brokers are connected but the log shows no `[PUBLISH]` entries.** Find the full topic in the Zigbee2MQTT log, including its leading `/`. Compare it with the incoming topics in the table and wait for one of those sensors to publish again.
