FROM python:3.13-slim-bookworm

ENV PYTHONUNBUFFERED=1

WORKDIR /app
COPY telemetry_inquiry/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY telemetry_inquiry/telemetry_inquiry.py ./telemetry_inquiry/
COPY domain/ ./domain/
COPY utils/ ./utils/
COPY services/ ./services/
RUN if [ -f utils/clickhouse-ca.crt ]; then chmod 0644 utils/clickhouse-ca.crt; fi

USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "telemetry_inquiry.telemetry_inquiry:app", "--host", "0.0.0.0", "--port", "8000"]
