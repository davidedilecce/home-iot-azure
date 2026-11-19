import json
import os
import sys
from pathlib import Path


# Limit which Supervisor options the forwarder receives.
REQUIRED_OPTIONS = (
    "GATEWAY_ID",
    "LOCAL_BROKER",
    "LOCAL_PORT",
)
OPTIONAL_OPTIONS = (
    "LOCAL_USER",
    "LOCAL_PASS",
    "TEST_BROKER",
    "TEST_PORT",
    "TEST_USER",
    "TEST_PASS",
    "PRODUCTION_BROKER",
    "IOTHUB_DEVICE_ID",
    "PRODUCTION_CA_FILE",
    "PRODUCTION_CERT_FILE",
    "PRODUCTION_KEY_FILE",
    "PRODUCTION_KEY_PASSWORD",
)


def main():
    options = json.loads(Path("/data/options.json").read_text(encoding="utf-8"))

    missing = [key for key in REQUIRED_OPTIONS if not options.get(key)]
    if missing:
        raise SystemExit(f"Set these add-on options: {', '.join(missing)}")

    for key in REQUIRED_OPTIONS:
        os.environ[key] = str(options[key])
    for key in OPTIONAL_OPTIONS:
        value = options.get(key)
        if value is None:
            # Omitted options override values inherited from the container.
            os.environ.pop(key, None)
        else:
            os.environ[key] = str(value)

    forwarder = Path(__file__).with_name("zigbee2mqtt_forwarder.py")
    # The MQTT process needs to receive Docker's shutdown signals directly.
    os.execv(sys.executable, [sys.executable, str(forwarder)])


if __name__ == "__main__":
    main()
