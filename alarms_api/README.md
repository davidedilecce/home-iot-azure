# Alarms API

This API reads and updates alarms opened by the [alarm detector](../alarm_detector/README.md). Send `ALARMS_API_KEY` as the `x-functions-key` header.

| Method and path | Result |
| --- | --- |
| `GET /api/v1/alarms?page=1` | Lists up to 20 alarms, newest first. Follow `nextPage` until it is `null`. |
| `GET /api/v1/alarms/{id}` | Gets one alarm. |
| `PATCH /api/v1/alarms/{id}/acknowledge` | Marks an open alarm acknowledged. |
| `PATCH /api/v1/alarms/{id}/close` | Closes an open or acknowledged alarm. |

Both PATCH requests take an empty body and return the alarm. Repeating a transition preserves its original timestamp. Acknowledging a closed alarm returns 409. Missing or invalid credentials return 401, an unknown ID returns 404, invalid IDs or pages return 422, and PostgreSQL failures return 503.

```sh
curl 'https://YOUR_APP_HOST/api/v1/alarms' -H "x-functions-key: $ALARMS_API_KEY"
curl -X PATCH 'https://YOUR_APP_HOST/api/v1/alarms/123/acknowledge' \
  -H "x-functions-key: $ALARMS_API_KEY"
```

## Run

Use [.env.example](.env.example) for the settings. Store the API key and `POSTGRES_DSN` as secrets. Use the PostgreSQL hostname for TLS verification. The API user needs `SELECT` on `public.alarms` and `UPDATE` on `status`, `acknowledged_at`, and `closed_at`.

Enable HTTP ingress on target port `8000` when [deploying to Azure](../infra/azure/README.md#deploy-the-container-apps). The app needs network access to PostgreSQL.

For local development, install [requirements.txt](requirements.txt), export the settings, and run from the repository root.

```sh
python -m uvicorn alarms_api.alarms_api:app --port 8000
```
