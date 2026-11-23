# Azure infrastructure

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

## Container Apps and private networking

The deployed workers share the `cae-home-iot` Container Apps environment, which is attached to `vnet-home-iot-apps`. The PostgreSQL server uses a separate delegated subnet in the same VNet and a linked private DNS zone. Point the alarm worker at the Azure PostgreSQL hostname on TCP 5432. [Azure PostgreSQL private networking](https://learn.microsoft.com/azure/postgresql/network/concepts-networking-private)

ClickHouse runs on `home-iot-clickhouse` in the AKS VNet. Azure VNet peering connects the two networks. The telemetry worker reaches ClickHouse through a private load balancer on TCP 8443. Both workers reach the Event Hubs-compatible IoT Hub endpoint over AMQP/TLS on TCP 5671 and Blob Storage over HTTPS on TCP 443.

Use a separate consumer group and Blob checkpoint container for each worker. See the [telemetry deployment guide](../../telemetry_ingestion/README.md#deploy-in-azure-container-apps) and the [alarm detector deployment guide](../../alarm_detector/README.md#run-the-worker) for their settings.

## Recreate the AKS cluster for ClickHouse

[aks-clickhouse.json](aks-clickhouse.json) recreates the Azure infrastructure for `home-iot-clickhouse` in North Europe. It defaults to the AKS Free tier and uses one Ubuntu system node (`Standard_EC4as_v5`, manual scaling), Azure CNI Overlay, and Microsoft Entra authentication with Azure RBAC. Kubernetes patch and node image upgrades each have a Sunday 00:00–08:00 UTC maintenance window. The cluster uses AKS defaults for its virtual network and network address ranges. [AKS Free tier](https://learn.microsoft.com/azure/aks/free-standard-pricing-tiers) · [AKS planned maintenance](https://learn.microsoft.com/azure/aks/planned-maintenance)

From the repository root, validate the template in the target subscription and resource group. This command checks the template without deploying the cluster.

```bash
az deployment group validate \
  --resource-group rg-home-iot \
  --template-file infra/azure/aks-clickhouse.json
```

To recreate the cluster from the Azure portal, open **Deploy a custom template → Build your own template in the editor → Load file**, choose `aks-clickhouse.json`, and select the target subscription and resource group. The file defaults to Kubernetes `1.36.5`. Override **Kubernetes Version** if that patch version is unavailable in your target region. Use **Node Vm Size** if you need a different VM with available vCPU quota. Upgrades that temporarily add a second node require quota for both nodes. [Deploy a template from the Azure portal](https://learn.microsoft.com/azure/azure-resource-manager/templates/deploy-portal) · [AKS upgrade quota](https://learn.microsoft.com/troubleshoot/azure/azure-kubernetes/error-codes/quota-exceeded-error)

On a new cluster, you can supply your Microsoft Entra **user object ID** in **Aks Admin Principal Id** to assign **Azure Kubernetes Service RBAC Cluster Admin** at cluster scope. The deploying account needs permission to create role assignments. You can also leave the parameter blank and assign the role from the cluster’s **Access control (IAM)** page. [AKS role assignments](https://learn.microsoft.com/azure/aks/entra-id-authorization#create-role-assignments-for-cluster-access)

### Install ClickHouse Open Source on AKS

[clickhouse.yaml](../kubernetes/clickhouse.yaml) deploys one ClickHouse 26.8 LTS server using a StatefulSet. It provisions a 16 GiB Standard SSD Azure Disk through the `managed-csi` storage class. The service is reachable inside Kubernetes. [ClickHouse container image](https://github.com/docker-library/docs/tree/master/clickhouse) · [Azure Disk storage classes](https://learn.microsoft.com/azure/aks/create-volume-azure-disk) · [StatefulSet storage](https://kubernetes.io/docs/concepts/workloads/controllers/statefulset/#stable-storage)

Open **Cloud Shell** in the Azure portal and choose **Bash**. Connect to AKS and check that the node is `Ready`. Keep this shell open for the installation.

```bash
az aks get-credentials \
  --subscription "Azure subscription 1" \
  --resource-group rg-home-iot \
  --name home-iot-clickhouse

kubectl get nodes
kubectl get storageclass managed-csi
```

Upload [clickhouse.yaml](../kubernetes/clickhouse.yaml) and [schema.sql](../../telemetry_ingestion/schema.sql) to the current Cloud Shell directory using **Manage files → Upload**. Run the following block. It generates the administrator password in a Kubernetes Secret on first use and reuses that Secret on subsequent runs.

```bash
(
  set -euo pipefail
  kubectl create namespace clickhouse --dry-run=client -o yaml | kubectl apply -f -
  admin_secret=$(kubectl -n clickhouse get secret clickhouse-admin --ignore-not-found -o name)
  if [[ -z "$admin_secret" ]]; then
    openssl rand -hex 32 | tr -d '\n' | kubectl -n clickhouse create secret generic clickhouse-admin --from-file=password=/dev/stdin
  fi

  kubectl apply -f clickhouse.yaml
  kubectl -n clickhouse rollout status statefulset/clickhouse --timeout=10m
  kubectl -n clickhouse get pods,pvc

  kubectl -n clickhouse exec -i statefulset/clickhouse -- sh -c \
    'exec clickhouse-client --user "$CLICKHOUSE_USER" --password "$(cat "$CLICKHOUSE_PASSWORD_FILE")" --multiquery' \
    < schema.sql
  kubectl -n clickhouse exec statefulset/clickhouse -- sh -c \
    'exec clickhouse-client --user "$CLICKHOUSE_USER" --password "$(cat "$CLICKHOUSE_PASSWORD_FILE")" --query "SELECT count() FROM home_iot.telemetry"'
)
```

The pod should show `1/1 Ready`, the claim should show `Bound`, and the query should return `0` on a new database.

### Enable private HTTPS for ClickHouse

Upload [clickhouse-private-https.yaml](../kubernetes/clickhouse-private-https.yaml) and [clickhouse-private-https-patch.yaml](../kubernetes/clickhouse-private-https-patch.yaml) to Cloud Shell. Run these commands from the directory containing those files. AKS assigns a private IP to the new Service and displays it under `EXTERNAL-IP`. [Internal load balancer on AKS](https://learn.microsoft.com/azure/aks/internal-lb)

```bash
kubectl apply -f clickhouse-private-https.yaml
kubectl -n clickhouse get service clickhouse-https
```

Once the IP is available, run the following in Cloud Shell to request the same address on future updates to the Service.

```bash
clickhouse_private_ip=$(kubectl -n clickhouse get service clickhouse-https \
  -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
test -n "$clickhouse_private_ip" && kubectl -n clickhouse annotate service clickhouse-https \
  "service.beta.kubernetes.io/azure-load-balancer-ipv4=$clickhouse_private_ip" --overwrite
```

On your Mac, generate a CA and a server certificate with the private IP in its subject alternative name. Enter the IP from `EXTERNAL-IP` when prompted. The command prints the directory containing the files.

```bash
(
  set -e
  umask 077
  printf 'ClickHouse private IPv4 address: '
  read -r clickhouse_private_ip
  test -n "$clickhouse_private_ip"
  clickhouse_tls_dir=$(mktemp -d "$HOME/home-iot-clickhouse-tls.XXXXXX")
  cd "$clickhouse_tls_dir"
  openssl req -x509 -newkey rsa:3072 -nodes -sha256 -days 1825 \
    -subj '/CN=Home IoT ClickHouse CA' \
    -addext 'basicConstraints=critical,CA:TRUE' \
    -addext 'keyUsage=critical,keyCertSign,cRLSign' \
    -addext 'subjectKeyIdentifier=hash' \
    -keyout ca.key -out ca.crt
  openssl req -new -newkey rsa:2048 -nodes -subj '/CN=ClickHouse' \
    -keyout tls.key -out tls.csr
  printf '%s\n' "subjectAltName=IP:$clickhouse_private_ip" \
    'basicConstraints=critical,CA:FALSE' \
    'keyUsage=critical,digitalSignature,keyEncipherment' \
    'extendedKeyUsage=serverAuth' \
    'subjectKeyIdentifier=hash' \
    'authorityKeyIdentifier=keyid:always' \
    > tls.ext
  openssl x509 -req -in tls.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
    -sha256 -days 365 -extfile tls.ext -out tls.crt
  openssl verify -x509_strict -purpose sslserver -verify_ip "$clickhouse_private_ip" -CAfile ca.crt tls.crt
  printf 'Certificate files: %s\n' "$clickhouse_tls_dir"
)
```

Keep `ca.key` on your Mac in that protected directory. Upload `tls.crt`, `tls.key`, and `ca.crt` to the temporary Cloud Shell session. Store the server key and certificate in a Kubernetes Secret and apply the patch. The single ClickHouse pod restarts to load the TLS settings. [ClickHouse server TLS configuration](https://github.com/ClickHouse/ClickHouse/blob/v26.8.36.3-lts/programs/server/config.xml)

```bash
(
  set -euo pipefail
  kubectl -n clickhouse create secret tls clickhouse-tls --cert=tls.crt --key=tls.key \
    --dry-run=client -o yaml | kubectl apply --server-side -f -
  kubectl -n clickhouse patch statefulset clickhouse --type=strategic \
    --patch-file clickhouse-private-https-patch.yaml
  kubectl -n clickhouse rollout status statefulset/clickhouse --timeout=10m
)
```

Test the TLS listener and certificate from Cloud Shell with a temporary port forward. A successful response is `Ok.`. This test uses the pod directly. The deployed ingestion worker uses the private load balancer across the peered VNets.

```bash
(
  set -euo pipefail
  clickhouse_private_ip=$(kubectl -n clickhouse get service clickhouse-https \
    -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
  test -n "$clickhouse_private_ip"
  kubectl -n clickhouse port-forward statefulset/clickhouse 18443:8443 &
  forward_pid=$!
  trap 'kill "$forward_pid" 2>/dev/null || true' EXIT
  curl --fail --retry 5 --retry-connrefused --cacert ca.crt \
    --connect-to "$clickhouse_private_ip:8443:127.0.0.1:18443" \
    "https://$clickhouse_private_ip:8443/ping"
)
```

Copy the public `ca.crt` to `certs/clickhouse-ca.crt` in the repository root. Both the ingestion and inquiry images build from this local certificate, which Git ignores. In each app, set `CLICKHOUSE_HOST` to the private IP, `CLICKHOUSE_PORT` to `8443`, and `CLICKHOUSE_CA_CERT` to `clickhouse-ca.crt` to use the bundled copy. See the [ingestion deployment guide](../../telemetry_ingestion/README.md#deploy-in-azure-container-apps) and the [inquiry deployment guide](../../telemetry_inquiry/README.md#configure-and-deploy). [ClickHouse Connect TLS settings](https://clickhouse.com/docs/integrations/language-clients/python/driver-api)
