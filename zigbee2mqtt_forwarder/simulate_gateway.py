"""Publish example Zigbee2MQTT readings to the forwarder's source broker."""

import argparse
import json
import os
from pathlib import Path

from paho.mqtt import publish

from .zigbee2mqtt_forwarder import TOPICS_TO_FORWARD, ZIGBEE_TOPIC_PREFIX

EXAMPLES = Path(__file__).resolve().parents[1] / "docs" / "payload_examples"
NORMAL_READINGS = {
    "air_quality_sensor": {"air_quality": "excellent", "humidity": 45, "temperature": 22.3, "voc": 203},
    "smoke_sensor": {"alarm": False, "smoke": False},
    "water_leak_sensor": {"water_leak": False},
}
ALARM_READINGS = {
    "air_quality_sensor": {"air_quality": "poor", "humidity": 76.5, "temperature": 31.5, "voc": 3100},
    "smoke_sensor": {"alarm": True, "smoke": True},
    "water_leak_sensor": {"water_leak": True},
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=("normal", "alarms"), default="normal")
    parser.add_argument("--host", default=os.getenv("LOCAL_BROKER", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=os.getenv("LOCAL_PORT", "1883"))
    args = parser.parse_args()

    username = os.getenv("LOCAL_USER")
    password = os.getenv("LOCAL_PASS")
    if bool(username) != bool(password):
        parser.error("Set both LOCAL_USER and LOCAL_PASS for MQTT authentication.")

    readings = ALARM_READINGS if args.scenario == "alarms" else NORMAL_READINGS
    messages = []
    for sensor in TOPICS_TO_FORWARD:
        example = EXAMPLES / f"{sensor.removesuffix('_sensor')}.json"
        value = json.loads(example.read_text(encoding="utf-8"))["value"]
        value.update(readings.get(sensor, {}))
        messages.append((f"{ZIGBEE_TOPIC_PREFIX}/{sensor}", json.dumps(value), 1, False))

    publish.multiple(
        messages,
        hostname=args.host,
        port=args.port,
        auth={"username": username, "password": password} if username else None,
    )
    print(f"Published {len(messages)} {args.scenario} readings to {args.host}:{args.port}")


if __name__ == "__main__":
    main()
