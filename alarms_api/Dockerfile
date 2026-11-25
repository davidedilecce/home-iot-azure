FROM python:3.13-slim-bookworm

ENV PYTHONUNBUFFERED=1

WORKDIR /app
COPY alarms_api/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY alarms_api/*.py ./alarms_api/
COPY alarm_detector/new_alarm_dto.py ./alarm_detector/
COPY domain/ ./domain/
COPY services/ ./services/
COPY utils/ ./utils/

USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "alarms_api.alarms_api:app", "--host", "0.0.0.0", "--port", "8000"]
