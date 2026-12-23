import unittest

from backend.ingestion.suricata import normalize_suricata_event


class SuricataNormalizationTests(unittest.TestCase):
    def test_normalizes_alert_event(self):
        raw = {
            "timestamp": "2026-12-22T12:00:00.000000+0000",
            "event_type": "alert",
            "src_ip": "192.0.2.10",
            "src_port": 51514,
            "dest_ip": "198.51.100.20",
            "dest_port": 443,
            "proto": "TCP",
            "flow_id": 123456,
            "alert": {
                "signature": "ET SCAN Possible Scan",
                "signature_id": 2024001,
                "category": "Attempted Information Leak",
                "severity": 1,
            },
        }
        event = normalize_suricata_event(raw)
        self.assertEqual(event["event_type"], "suricata_alert")
        self.assertEqual(event["severity"], "high")
        self.assertEqual(event["source_ip"], "192.0.2.10")
        self.assertEqual(event["destination_ip"], "198.51.100.20")
        self.assertEqual(event["destination_port"], 443)
        self.assertEqual(event["source"], "suricata")
        self.assertEqual(event["signature_id"], "2024001")
        self.assertIn("ET SCAN Possible Scan", event["description"])

    def test_same_payload_has_stable_id(self):
        raw = {"event_type": "flow", "src_ip": "192.0.2.1", "dest_ip": "192.0.2.2"}
        self.assertEqual(
            normalize_suricata_event(raw)["id"],
            normalize_suricata_event(raw)["id"],
        )

    def test_rejects_invalid_ip(self):
        with self.assertRaises(ValueError):
            normalize_suricata_event({"event_type": "alert", "src_ip": "not-an-ip"})

    def test_rejects_unsupported_event_type(self):
        with self.assertRaises(ValueError):
            normalize_suricata_event({"event_type": "unknown"})

    def test_maps_priority_to_severity(self):
        raw = {"event_type": "alert", "alert": {"severity": 3}}
        self.assertEqual(normalize_suricata_event(raw)["severity"], "low")

    def test_rejects_oversized_event(self):
        raw = {"event_type": "alert", "large_field": "x" * (65 * 1024)}
        with self.assertRaises(ValueError):
            normalize_suricata_event(raw)


if __name__ == "__main__":
    unittest.main()
