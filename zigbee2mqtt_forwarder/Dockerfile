FROM python:3.11-slim

WORKDIR /app

# Keep dependency installation cached when only the scripts change.
COPY requirements.txt ./

RUN pip install --no-cache-dir -r requirements.txt

COPY start_addon.py zigbee2mqtt_forwarder.py ./

CMD ["python", "start_addon.py"]
