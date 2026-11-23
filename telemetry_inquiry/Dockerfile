FROM python:3.13-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    CLICKHOUSE_CA_CERT=clickhouse-ca.crt

WORKDIR /app
COPY telemetry_inquiry/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

RUN mkdir -p /app/telemetry_inquiry
COPY --chmod=0644 telemetry_inquiry/telemetry_inquiry.py certs/clickhouse-ca.crt ./telemetry_inquiry/
COPY utils/clickhouse_client.py ./utils/

USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "telemetry_inquiry.telemetry_inquiry:app", "--host", "0.0.0.0", "--port", "8000"]
