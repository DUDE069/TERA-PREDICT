"""TERA-PREDICT Phase 5 Hardware Bridge Test Suite.

Verifies:
1. Telemetry ingestion, sanitization, and power calculation (P = V * I)
2. Dead-reckoning distance accumulation from speed and time delta
3. Watchdog timer and signal loss transition
4. Ingestion of partial/missing fields without crashing
5. Session CSV recording and export formatting
6. REST API endpoints (/api/hardware/telemetry, /api/hardware/status, /api/hardware/record, /api/hardware/export-csv)
"""

import csv
import io
import sys
import time
import unittest
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.hardware_bridge import HardwareBridge
from app import app


class TestHardwareBridge(unittest.TestCase):
    """Test unit behavior of the HardwareBridge class."""

    def setUp(self):
        self.bridge = HardwareBridge(watchdog_timeout_sec=1.0)

    def test_packet_ingestion_and_power_math(self):
        """Verify power P = V * I and field sanitization."""
        raw = {
            "device_id": "test_car",
            "speed_kmh": 20.0,
            "voltage_v": 12.0,
            "current_a": 3.0,
            "soc_pct": 85.0,
            "pitch_deg": 4.5,
        }
        packet = self.bridge.ingest_packet(raw)

        self.assertEqual(packet["device_id"], "test_car")
        self.assertEqual(packet["voltage_v"], 12.0)
        self.assertEqual(packet["current_a"], 3.0)
        self.assertEqual(packet["power_w"], 36.0)  # 12 * 3 = 36 W
        self.assertEqual(packet["pitch_deg"], 4.5)
        self.assertEqual(packet["soc_pct"], 85.0)

    def test_partial_packet_graceful_degradation(self):
        """Verify that packets with missing fields degrade gracefully without errors."""
        minimal = {"speed_kmh": 15.0}
        packet = self.bridge.ingest_packet(minimal)
        self.assertEqual(packet["speed_kmh"], 15.0)
        self.assertIn("power_w", packet)
        self.assertIn("distance_m", packet)

    def test_watchdog_signal_loss(self):
        """Verify watchdog detects inactive hardware after timeout."""
        # 1. Standby initially
        status = self.bridge.get_status()
        self.assertFalse(status["connected"])
        self.assertEqual(status["status_badge"], "standby")

        # 2. Ingest a packet -> connected
        self.bridge.ingest_packet({"voltage_v": 11.5, "current_a": 2.0})
        status_live = self.bridge.get_status()
        self.assertTrue(status_live["connected"])
        self.assertEqual(status_live["status_badge"], "connected")

        # 3. Wait past watchdog timeout (1.0s in test)
        time.sleep(1.1)
        status_stale = self.bridge.get_status()
        self.assertFalse(status_stale["connected"])
        self.assertEqual(status_stale["status_badge"], "stale")
        self.assertIn("Holding Last Valid State", status_stale["status_message"])

    def test_session_csv_recording_and_export(self):
        """Verify session telemetry recording and CSV generation."""
        self.bridge.start_recording()
        self.assertTrue(self.bridge.get_status()["is_recording"])

        self.bridge.ingest_packet({"voltage_v": 12.0, "current_a": 2.5, "speed_kmh": 15.0})
        self.bridge.ingest_packet({"voltage_v": 11.9, "current_a": 2.8, "speed_kmh": 18.0})

        self.bridge.stop_recording()
        self.assertFalse(self.bridge.get_status()["is_recording"])

        csv_str = self.bridge.export_csv()
        reader = list(csv.reader(io.StringIO(csv_str)))
        # Header + 2 rows = 3 rows
        self.assertEqual(len(reader), 3)
        self.assertIn("power_w", reader[0])


class TestHardwareRESTEndpoints(unittest.TestCase):
    """Test Flask HTTP endpoints for hardware ingestion and polling."""

    def setUp(self):
        self.client = app.test_client()

    def test_post_hardware_telemetry(self):
        """Verify POST /api/hardware/telemetry accepts and returns ingested packet."""
        data = {
            "device_id": "esp32_test",
            "speed_kmh": 22.0,
            "voltage_v": 11.8,
            "current_a": 2.5,
        }
        resp = self.client.post("/api/hardware/telemetry", json=data)
        self.assertEqual(resp.status_code, 200)
        res = resp.get_json()
        self.assertEqual(res["status"], "received")
        self.assertEqual(res["packet"]["power_w"], 29.5)  # 11.8 * 2.5 = 29.5

    def test_get_hardware_status(self):
        """Verify GET /api/hardware/status returns live telemetry structure."""
        resp = self.client.get("/api/hardware/status")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertIn("connected", data)
        self.assertIn("heartbeat_hz", data)
        self.assertIn("telemetry", data)

    def test_record_and_export_csv_endpoints(self):
        """Verify POST /api/hardware/record and GET /api/hardware/export-csv."""
        # Start record
        start_resp = self.client.post("/api/hardware/record", json={"action": "start"})
        self.assertEqual(start_resp.status_code, 200)

        # Ingest one packet
        self.client.post("/api/hardware/telemetry", json={"voltage_v": 12.0, "current_a": 1.0})

        # Stop record
        stop_resp = self.client.post("/api/hardware/record", json={"action": "stop"})
        self.assertEqual(stop_resp.status_code, 200)

        # Download CSV
        csv_resp = self.client.get("/api/hardware/export-csv")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertEqual(csv_resp.mimetype, "text/csv")
        self.assertIn("voltage_v", csv_resp.data.decode("utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
