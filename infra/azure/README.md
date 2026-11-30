# Deploy on Azure

## Prepare the resources

1. Create a resource group and deploy [iot-hub.json](iot-hub.json) with a globally unique hub name. [IoT Hub setup](https://learn.microsoft.com/azure/iot-hub/create-hub)
2. Create a storage account for the workers' private Blob checkpoint containers. Create the consumer groups listed in the [ingestion](../../telemetry_ingestion/README.md#setup) and [detector](../../alarm_detector/README.md#setup) guides.
3. Set up [ClickHouse on AKS](clickhouse.md) and a [private Azure PostgreSQL server](https://learn.microsoft.com/azure/postgresql/network/concepts-networking-private). Apply the ClickHouse schema and create the PostgreSQL database.
4. Create a Container Registry and a Container Apps environment with network access to both databases. In this project, VNet peering connects the Container Apps and AKS networks, and PostgreSQL uses a delegated subnet and private DNS. The apps reach ClickHouse on TCP 8443, PostgreSQL on TCP 5432, IoT Hub's Event Hubs endpoint on TCP 5671, and Blob Storage on TCP 443. [Container Apps networking](https://learn.microsoft.com/azure/container-apps/networking) · [ACR image pulls with managed identity](https://learn.microsoft.com/azure/container-apps/managed-identity-image-pull)

Deploy the hub from the repository root. Substitute your own resource group, region, and hub name. The template defaults to the F1 tier.

```sh
az group create --name YOUR_RESOURCE_GROUP --location northeurope
az deployment group create --resource-group YOUR_RESOURCE_GROUP \
  --template-file infra/azure/iot-hub.json \
  --parameters hubName=YOUR_UNIQUE_HUB_NAME
```

[Register a gateway with X.509 certificates](gateway-x509.md) when you are ready to send MQTT telemetry.

## Deploy the Container Apps

Build and push the images from the repository root. For a private CA, add the [public ClickHouse CA certificate](clickhouse.md#enable-private-https-for-clickhouse) to the build context or mount it in the telemetry apps at runtime.

```sh
set -eu
registry_name=YOUR_ACR_NAME
tag=YOUR_RELEASE_TAG
login_server=$(az acr show --name "$registry_name" --query loginServer -o tsv)
az acr login --name "$registry_name"

for pair in telemetry_ingestion:telemetry-ingestion alarm_detector:alarm-detector \
            telemetry_inquiry:telemetry-inquiry alarms_api:alarms-api; do
  directory=${pair%:*}
  image="$login_server/${pair#*:}:$tag"
  docker build --platform linux/amd64 -f "$directory/Dockerfile" -t "$image" .
  docker push "$image"
done
```

Create four Container Apps in the same environment. Use the component's `.env.example` and reference Container Apps secrets for credentials. Grant its identity permission to pull from the registry.

| App | Ingress | Minimum replicas | Settings |
| --- | --- | --- | --- |
| `telemetry-ingestion` | Disabled | 1 | [Ingestion worker](../../telemetry_ingestion/README.md#setup) |
| `alarm-detector` | Disabled | 1 | [Alarm worker](../../alarm_detector/README.md#setup) |
| `telemetry-inquiry` | HTTP, target port 8000 | 0 | [Telemetry API](../../telemetry_inquiry/README.md#run) |
| `alarms-api` | HTTP, target port 8000 | 0 | [Alarms API](../../alarms_api/README.md#run) |

Use external ingress only for APIs that clients need to reach outside the Container Apps environment. Call those APIs over HTTPS. [Ingress settings](https://learn.microsoft.com/azure/container-apps/ingress)

To change the image on an existing app, run the command below with its actual app and image names. The ingestion app's historical name is `telemetry-to-clickhouse-func`. Its `telemetry-to-clickhouse` image starts the Python worker directly on Azure Container Apps.

```sh
az containerapp update --resource-group YOUR_RESOURCE_GROUP --name YOUR_APP_NAME \
  --image "$login_server/YOUR_IMAGE_NAME:$tag"
```

Run the [MQTT simulator](../../zigbee2mqtt_forwarder/README.md#simulate-a-gateway) and check both workers' logs and the API responses.
