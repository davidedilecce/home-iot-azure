# ClickHouse on Azure Kubernetes Service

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

Copy the public `ca.crt` to `utils/clickhouse-ca.crt` in the repository root. Both the ingestion and inquiry images build from this local certificate, which Git ignores. In each app, set `CLICKHOUSE_HOST` to the private IP and `CLICKHOUSE_PORT` to `8443`. The ClickHouse client uses the bundled CA by default. See the [ingestion deployment guide](../../telemetry_ingestion/README.md) and the [inquiry deployment guide](../../telemetry_inquiry/README.md). [ClickHouse Connect TLS settings](https://clickhouse.com/docs/integrations/language-clients/python/driver-api)
