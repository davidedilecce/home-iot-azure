FROM python:3.13-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt

WORKDIR /app
COPY alarm_detector/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY alarm_detector/ ./alarm_detector/
COPY domain/ ./domain/
COPY services/ ./services/
COPY utils/ ./utils/

USER 10001:10001
CMD ["python", "-m", "alarm_detector.alarm_detector"]
