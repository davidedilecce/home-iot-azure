# Set up Azure IoT Hub

Use this guide to create an IoT Hub, connect your Raspberry Pi, and save the hub settings in Git.

## Create the IoT Hub in the Azure portal

1. In the Azure portal, search for **IoT Hub** and select **Create**.
2. Under **Basics**, choose your subscription and the `rg-home-iot` resource group. Enter `home-iot-hub` if the name is available, choose **North Europe**, and select **Free (F1)**. Azure allows one free hub per subscription.
3. Under **Networking**, select **Public access** so the Raspberry Pi can connect from home. Choose **TLS 1.2** if you see the minimum TLS version field.
4. Under **Management**, set **Device-to-cloud partitions** to **2**. Select **Shared access policies + role-based access control** if you plan to check incoming messages with `az iot hub monitor-events`.
5. Leave the optional services off. Select **Review + create**, check the pricing tier, and select **Create**. When Azure finishes, open **Go to resource → Overview** and copy the hub hostname. [Azure portal guide](https://learn.microsoft.com/azure/iot-hub/create-hub) · [IoT Hub pricing](https://azure.microsoft.com/pricing/details/iot-hub/)

## Register the Raspberry Pi

Add the Raspberry Pi to Azure as a device called `gateway-01`. Azure uses two certificate fingerprints to recognize the device. The Raspberry Pi connects using the primary certificate and its private key. Keep the secondary pair as a backup.

### 1. Create the certificates on your Mac

If you already created both certificates, go to step 2. For a new gateway, paste the whole block into Terminal. It creates a folder called `gateway-01-certs` in your home folder. If that folder already exists, the command stops to protect your files.

If you want a different device ID, change the `CN` line below and use the same ID in Azure and Home Assistant.

```bash
(
  set -e
  umask 077
  mkdir "$HOME/gateway-01-certs"
  cd "$HOME/gateway-01-certs"

  for slot in primary secondary; do
    openssl req -new -x509 -newkey rsa:2048 -sha256 -days 365 -nodes \
      -keyout "gateway-${slot}-key.pem" -out "gateway-${slot}.pem" \
      -config /dev/stdin <<'OPENSSL'
[req]
prompt = no
distinguished_name = subject
x509_extensions = client
[subject]
CN = gateway-01
[client]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature
extendedKeyUsage = clientAuth
OPENSSL
  done
)
```

OpenSSL prints `+` signs while it makes the keys. When the Terminal prompt returns, list the files.

```bash
ls -1 "$HOME/gateway-01-certs"
```

You should see both certificates and both private keys. Keep a secure copy of all four files outside Git. These certificates are valid for 365 days.

```text
gateway-primary-key.pem
gateway-primary.pem
gateway-secondary-key.pem
gateway-secondary.pem
```

### 2. Read both certificate fingerprints

Paste this into Terminal. It prints one fingerprint per certificate with the colons already removed. If you saved the certificates in a different folder, update the path in the command.

```bash
(
  set -e
  set -o pipefail
  for slot in primary secondary; do
    fingerprint=$(openssl x509 -in "$HOME/gateway-01-certs/gateway-${slot}.pem" \
      -noout -sha1 -fingerprint | cut -d= -f2 | tr -d ':')
    printf '%s: %s\n' "$slot" "$fingerprint"
  done
)
```

The output has one line starting with `primary:` and one starting with `secondary:`. Copy the 40 characters after each label.

### 3. Add the device in Azure

Open **home-iot-hub → Device management → Devices → Add Device**. Fill in these fields and select **Save**.

| Azure field | What to enter |
| --- | --- |
| **Device ID** | `gateway-01` |
| **Authentication type** | **X.509 Self-Signed** |
| **Primary thumbprint** | The fingerprint from the `primary:` line |
| **Secondary thumbprint** | The fingerprint from the `secondary:` line |

Azure calls the fingerprints *thumbprints*. Paste the fingerprints only and keep the private keys in your own storage. [Azure device registration guide](https://learn.microsoft.com/azure/iot-hub/create-connect-device)

## Configure Home Assistant

On your Mac, open the Home Assistant Samba share named `app_configs` or `addon_configs`. In `local_zigbee2mqtt_forwarder`, copy `gateway-primary.pem` and `gateway-primary-key.pem`. The add-on reads this folder as `/config`.

Open the forwarder's **Configuration** tab and set the options below. Use the hostname from **Overview** in Azure. Keep your existing local broker and test broker settings.

```yaml
PRODUCTION_BROKER: home-iot-hub.azure-devices.net
IOTHUB_DEVICE_ID: gateway-01
PRODUCTION_CERT_FILE: /config/gateway-primary.pem
PRODUCTION_KEY_FILE: /config/gateway-primary-key.pem
```

Leave `PRODUCTION_KEY_PASSWORD` blank if you used the command above to create the key. Save the settings and restart the add-on. Open its **Log** tab and look for `[PRODUCTION] Connected to Azure IoT Hub`. [Check that telemetry arrives](../../zigbee2mqtt_forwarder/README.md#5-start-and-verify-forwarding)

## Save the hub settings in Git

1. In Azure, open your hub and go to **Automation → Export template**. Choose **ARM template** and download it. [Azure export guide](https://learn.microsoft.com/azure/azure-resource-manager/resource-manager-export-template#export-template-from-a-resource)
2. Review the export and copy any settings you want to keep into [iot-hub.json](iot-hub.json). The file in this repository already contains the settings for `home-iot-hub`. It leaves out the Azure Storage settings for file uploads, which the forwarder does not use.
3. Commit the reviewed template. Keep keys and connection strings outside Git. Keep a record of the device ID and a secure copy of the certificates so you can register the device again.

## Recreate the hub from Git

Select the correct Azure subscription, then run these commands from the repository root. The template uses `home-iot-hub`, North Europe, and one F1 unit. If Azure says the name is taken, add `--parameters hubName=YOUR_UNIQUE_NAME` to both deployment commands.

```bash
az group create --name rg-home-iot --location northeurope

az deployment group validate \
  --resource-group rg-home-iot \
  --template-file infra/azure/iot-hub.json

az deployment group create \
  --name home-iot-hub \
  --resource-group rg-home-iot \
  --template-file infra/azure/iot-hub.json \
  --query properties.outputs
```

After the deployment, register the Raspberry Pi again with the same device ID and certificates. If the hostname changed, update it in Home Assistant. Use a separate backup if you need to recover earlier telemetry or device state.
