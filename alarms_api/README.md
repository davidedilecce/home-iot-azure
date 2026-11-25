# Alarms API

`alarms-api` is an Azure Container App that reads and updates `public.alarms` in PostgreSQL. The [alarm detector](../alarm_detector/README.md#postgresql) creates the table and opens alarms.

## Endpoints

Send the configured `ALARMS_API_KEY` in the `x-functions-key` header on every request.

| Method and path | Result |
| --- | --- |
| `GET /api/v1/alarms?page=1` | Returns up to 20 alarms ordered by `eventTime` descending, then by ID descending. Omitting `page` returns the first page. The response contains `alarms`, `page`, and `nextPage`. Follow `nextPage` until it is `null`. |
| `GET /api/v1/alarms/{alarm_id}` | Returns one alarm by its PostgreSQL ID. |
| `PATCH /api/v1/alarms/{alarm_id}/acknowledge` | Sets `status` to `acknowledged` and records `acknowledgedAt` for an open alarm. |
| `PATCH /api/v1/alarms/{alarm_id}/close` | Sets `status` to `closed` and records `closedAt` for an open or acknowledged alarm. |

Both PATCH endpoints have an empty request body and return the resulting alarm. Repeating a completed transition preserves its original timestamp. Acknowledging a closed alarm returns HTTP 409. An unknown ID returns 404, an invalid ID or page returns 422, a missing or incorrect API key returns 401, and a PostgreSQL failure returns 503.

```sh
curl 'https://YOUR_CONTAINER_APP_HOST/api/v1/alarms' \
  -H "x-functions-key: $ALARMS_API_KEY"

curl -X PATCH 'https://YOUR_CONTAINER_APP_HOST/api/v1/alarms/123/acknowledge' \
  -H "x-functions-key: $ALARMS_API_KEY"
```

## Configure and deploy

Use [.env.example](.env.example) to set `POSTGRES_DSN` and `ALARMS_API_KEY` as Container App secrets. The PostgreSQL login needs `SELECT` on `public.alarms` and `UPDATE` on `status`, `acknowledged_at`, and `closed_at`. The DSN uses the PostgreSQL hostname for TLS verification.

Build the image from the repository root and push it to the project's Azure Container Registry.

```sh
registry_name='YOUR_ACR_NAME'
login_server=$(az acr show --name "$registry_name" --query loginServer -o tsv)
image="$login_server/alarms-api:YOUR_RELEASE_TAG"

az acr login --name "$registry_name" &&
  docker build --platform linux/amd64 -f alarms_api/Dockerfile -t "$image" . &&
  docker push "$image"
```

Create `alarms-api` in `cae-home-iot` so it can reach the same PostgreSQL server as the detector. Use registry authentication via the environment's managed identity and HTTP ingress targeting port `8000`. For clients outside the Container Apps environment, enable external ingress and use HTTPS. [Container Apps ingress](https://learn.microsoft.com/azure/container-apps/ingress) · [ACR image pulls with managed identity](https://learn.microsoft.com/azure/container-apps/managed-identity-image-pull)

For local development, install [requirements.txt](requirements.txt), export the settings from [.env.example](.env.example), and run this command from the repository root with access to PostgreSQL.

```sh
python -m uvicorn alarms_api.alarms_api:app --port 8000
```
