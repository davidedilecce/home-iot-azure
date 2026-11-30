FROM python:3.13-slim-bookworm

ENV PYTHONUNBUFFERED=1

WORKDIR /app
COPY telemetry_ingestion/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY telemetry_ingestion/telemetry_ingestion.py ./telemetry_ingestion/
COPY domain/ ./domain/
COPY utils/ ./utils/
RUN if [ -f utils/clickhouse-ca.crt ]; then chmod 0644 utils/clickhouse-ca.crt; fi

USER 10001:10001
CMD ["python", "-m", "telemetry_ingestion.telemetry_ingestion"]
