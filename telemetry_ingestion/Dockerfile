FROM python:3.13-slim-bookworm

ENV PYTHONUNBUFFERED=1

WORKDIR /app
COPY telemetry_ingestion/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

RUN mkdir -p /app/telemetry_ingestion
COPY --chmod=0644 telemetry_ingestion/telemetry_ingestion.py certs/clickhouse-ca.crt ./telemetry_ingestion/
COPY utils/ ./utils/

USER 10001:10001
CMD ["python", "-m", "telemetry_ingestion.telemetry_ingestion"]
