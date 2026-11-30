import json
import os
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from alarm_detector.alarm_detector import THRESHOLDS_FILE, load_thresholds, process_batch
from telemetry_ingestion.telemetry_ingestion import persist_batch, telemetry_rows
from utils.clickhouse_client import create_clickhouse_client
from zigbee2mqtt_forwarder.zigbee2mqtt_forwarder import forward_message

RECEIVED = datetime(2026, 11, 30, 12, 1, tzinfo=UTC)


def event(body, sequence=1):
    return SimpleNamespace(
        body_as_str=lambda: body,
        system_properties={b"iothub-connection-device-id": b"gateway-test"},
        enqueued_time=RECEIVED,
        sequence_number=sequence,
    )


def partition():
    return SimpleNamespace(partition_id="0", update_checkpoint=AsyncMock())


class ForwarderTest(unittest.TestCase):
    def test_forwards_the_same_utc_payload_to_both_destinations(self):
        destinations = [Mock(), Mock()]
        message = SimpleNamespace(topic="/config/zigbee2mqtt/smoke_sensor", payload=b'{"alarm":false}')
        forward_message("gateway-test", destinations, message)

        destinations[0].publish.assert_called_once()
        self.assertEqual(destinations[0].publish.call_args, destinations[1].publish.call_args)
        sensor, topic, contents = destinations[0].publish.call_args.args
        self.assertEqual(sensor, "smoke_sensor")
        self.assertEqual(topic, "gateways/gateway-test/sensors/smoke/get")
        payload = json.loads(contents)
        self.assertEqual(payload["value"], {"alarm": False})
        self.assertEqual(datetime.fromisoformat(payload["timestamp"]).tzinfo, UTC)

    def test_ignores_unknown_sensors_and_invalid_json(self):
        destination = Mock()
        with patch("zigbee2mqtt_forwarder.zigbee2mqtt_forwarder.log"):
            for topic, body in (("unknown", b"{}"), ("smoke_sensor", b"broken"), ("smoke_sensor", b"NaN")):
                forward_message("gateway-test", [destination], SimpleNamespace(topic=topic, payload=body))
        destination.publish.assert_not_called()


class ClickHouseClientTest(unittest.TestCase):
    def test_uses_tls_with_default_trust_or_the_bundled_ca(self):
        settings = {"CLICKHOUSE_HOST": "clickhouse", "CLICKHOUSE_USER": "reader", "CLICKHOUSE_PASSWORD": "test"}
        with (
            TemporaryDirectory() as directory,
            patch.dict(os.environ, settings, clear=True),
            patch("utils.clickhouse_client.__file__", str(Path(directory) / "clickhouse_client.py")),
            patch("utils.clickhouse_client.clickhouse_connect.get_client") as connect,
        ):
            create_clickhouse_client()
            self.assertTrue(connect.call_args.kwargs["secure"])
            self.assertIsNone(connect.call_args.kwargs["ca_cert"])

            ca = Path(directory) / "clickhouse-ca.crt"
            ca.touch()
            create_clickhouse_client()
            self.assertEqual(connect.call_args.kwargs["ca_cert"], str(ca))

            with patch.dict(os.environ, {"CLICKHOUSE_CA_CERT": str(ca.with_name("missing.pem"))}):
                with self.assertRaises(FileNotFoundError):
                    create_clickhouse_client()
            self.assertEqual(connect.call_count, 2)


class IngestionTest(unittest.IsolatedAsyncioTestCase):
    def test_flattens_typed_values_and_preserves_decimal_precision(self):
        sample = event(
            '{"key":"smart_plug_sensor","timestamp":"2026-11-30T13:00:00+01:00",'
            '"value":{"x/y~z":[0.10000000000000001,true,null,"ON"]}}'
        )
        rows = telemetry_rows(sample)

        self.assertEqual([row[2] for row in rows], [f"/x~1y~0z/{i}" for i in range(4)])
        self.assertEqual([row[7:] for row in rows], [
            ("number", "0.10000000000000001"), ("boolean", "true"),
            ("null", "null"), ("string", '"ON"'),
        ])
        self.assertEqual(rows[0][:2], ("gateway-test", "smart_plug_sensor"))
        self.assertEqual(rows[0][3], datetime(2026, 11, 30, 12, 0, tzinfo=UTC))

    def test_uses_enqueue_time_for_legacy_timestamps(self):
        rows = telemetry_rows(event('{"key":"sensor","value":42,"timestamp":"2026-11-30T11:00:00"}'))
        self.assertEqual(rows[0][3:5], (RECEIVED, RECEIVED))

    async def test_skips_malformed_events_and_checkpoints_after_insert(self):
        sample = event('{"key":"sensor","value":{"temperature":24}}')
        malformed = event("broken", sequence=2)
        consumer = partition()
        client = Mock()

        async def checkpoint(last):
            client.insert.assert_called_once()
            self.assertIs(last, malformed)

        consumer.update_checkpoint.side_effect = checkpoint
        with self.assertLogs(level="WARNING"):
            await persist_batch(client, consumer, [sample, malformed])

    async def test_failed_insert_keeps_checkpoint(self):
        consumer = partition()
        client = Mock()
        client.insert.side_effect = OSError("test outage")
        with self.assertRaises(OSError):
            await persist_batch(client, consumer, [event('{"key":"sensor","value":1}')])
        consumer.update_checkpoint.assert_not_awaited()


class AlarmDetectorTest(unittest.IsolatedAsyncioTestCase):
    async def test_alarm_candidates_use_thresholds_and_boolean_flags(self):
        ranges, statuses = load_thresholds(THRESHOLDS_FILE)
        consumer = partition()
        samples = [
            event('{"key":"air_quality_sensor","value":{"temperature":26,"humidity":61,"air_quality":"poor"}}'),
            event('{"key":"smoke_sensor","value":{"alarm":true}}', 2),
            event('{"key":"water_leak_sensor","value":{"water_leak":1}}', 3),
            event('{"key":"water_leak_sensor","value":{"water_leak":true}}', 4),
            event('{"key":"smart_plug_sensor","value":{"temperature":99}}', 5),
        ]
        with patch("alarm_detector.alarm_detector.save_alarms", return_value=[]) as save:
            await process_batch(consumer, samples, ranges, statuses, "test-dsn")

        candidates = save.await_args.args[1]
        self.assertEqual({alarm.alarm_type: alarm.value for alarm in candidates}, {
            "air_quality/humidity": 61, "air_quality/air_quality": "poor", "smoke": True, "water_leak": True,
        })
        self.assertTrue(all(alarm.gateway_id == "gateway-test" for alarm in candidates))
        consumer.update_checkpoint.assert_awaited_once_with(samples[-1])

    async def test_failed_commit_keeps_checkpoint(self):
        ranges, statuses = load_thresholds(THRESHOLDS_FILE)
        consumer = partition()
        sample = event('{"key":"smoke_sensor","value":{"alarm":true}}')
        with patch("alarm_detector.alarm_detector.save_alarms", side_effect=OSError("test outage")):
            with self.assertRaises(OSError), self.assertLogs(level="ERROR"):
                await process_batch(consumer, [sample], ranges, statuses, "test-dsn")
        consumer.update_checkpoint.assert_not_awaited()
