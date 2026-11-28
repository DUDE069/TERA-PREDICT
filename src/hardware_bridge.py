"""TERA-PREDICT Hardware Model Bridge.

Connects physical IoT / RC scale electric vehicle models (ESP32, ESP8266, Arduino,
Raspberry Pi) to the predictive dashboard via:
- Method A: Wi-Fi HTTP POST telemetry packets
- Method B: Web Serial direct USB streaming
- Method C: Server-Sent Events / status polling stream

Features:
- Thread-safe in-memory buffer
- 5-second watchdog for graceful signal-loss handling (never crashes UI)
- Automatic power calculation: P = V * I
- Distance dead-reckoning (speed * dt) for indoor testing without GPS
- Session CSV recording and export
- Real-time Hz packet rate calculation
"""

from __future__ import annotations
import csv
import io
import logging
import threading
import time
from typing import Any

import config

logger = logging.getLogger("tera_predict.hardware")


class HardwareBridge:
    """Thread-safe telemetry buffer and watchdog monitor for physical EV models."""

    def __init__(self, watchdog_timeout_sec: float = config.HARDWARE_WATCHDOG_TIMEOUT_SEC):
        self.watchdog_timeout_sec = watchdog_timeout_sec
        self._lock = threading.Lock()

        # Telemetry state
        self._last_packet_time: float = 0.0
        self._packet_count: int = 0
        self._packet_timestamps: list[float] = []  # For Hz computation

        # Latest sanitized packet
        self._latest_packet: dict[str, Any] = {
            "device_id": "none",
            "timestamp": 0.0,
            "speed_kmh": 0.0,
            "voltage_v": 0.0,
            "current_a": 0.0,
            "power_w": 0.0,
            "soc_pct": 0.0,
            "pitch_deg": 0.0,
            "lat": None,
            "lon": None,
            "distance_m": 0.0,
        }

        # Dead-reckoning state for indoor GPS-less operation
        self._accumulated_distance_m: float = 0.0
        self._last_speed_time: float = 0.0

        # Session CSV recording
        self._is_recording: bool = False
        self._recorded_sessions: list[dict[str, Any]] = []

    def ingest_packet(self, data: dict[str, Any]) -> dict[str, Any]:
        """Validate, sanitize, and ingest a raw telemetry packet from hardware."""
        now = time.time()

        with self._lock:
            # Parse speed
            try:
                speed_kmh = float(data.get("speed_kmh", 0.0))
                speed_kmh = max(0.0, min(150.0, speed_kmh))
            except (ValueError, TypeError):
                speed_kmh = self._latest_packet["speed_kmh"]

            # Parse electrical readings
            try:
                voltage_v = float(data.get("voltage_v", 0.0))
                voltage_v = max(0.0, min(100.0, voltage_v))
            except (ValueError, TypeError):
                voltage_v = self._latest_packet["voltage_v"]

            try:
                current_a = float(data.get("current_a", 0.0))
                current_a = max(-100.0, min(100.0, current_a))
            except (ValueError, TypeError):
                current_a = self._latest_packet["current_a"]

            # Compute power in Watts (P = V * I)
            power_w = round(voltage_v * current_a, 2)

            # Optional pitch angle (from IMU)
            try:
                pitch_deg = float(data.get("pitch_deg", 0.0)) if "pitch_deg" in data else 0.0
            except (ValueError, TypeError):
                pitch_deg = 0.0

            # Optional SoC
            try:
                soc_pct = float(data.get("soc_pct", 0.0)) if "soc_pct" in data else 0.0
                soc_pct = max(0.0, min(100.0, soc_pct))
            except (ValueError, TypeError):
                soc_pct = self._latest_packet["soc_pct"]

            # Optional GPS
            lat = float(data["lat"]) if data.get("lat") is not None else None
            lon = float(data["lon"]) if data.get("lon") is not None else None

            # Dead-reckoning distance integration: ds = v * dt
            if self._last_speed_time > 0:
                dt = now - self._last_speed_time
                if 0 < dt < 2.0:  # Valid time delta
                    speed_ms = speed_kmh / 3.6
                    self._accumulated_distance_m += speed_ms * dt
            self._last_speed_time = now

            packet = {
                "device_id": str(data.get("device_id", "car_01")),
                "timestamp": now,
                "speed_kmh": round(speed_kmh, 1),
                "voltage_v": round(voltage_v, 2),
                "current_a": round(current_a, 2),
                "power_w": power_w,
                "soc_pct": round(soc_pct, 1),
                "pitch_deg": round(pitch_deg, 1),
                "lat": lat,
                "lon": lon,
                "distance_m": round(self._accumulated_distance_m, 1),
            }

            self._latest_packet = packet
            self._last_packet_time = now
            self._packet_count += 1

            # Track packet rate timestamps
            self._packet_timestamps.append(now)
            cutoff = now - 2.0
            self._packet_timestamps = [t for t in self._packet_timestamps if t >= cutoff]

            # Append to session recorder if active
            if self._is_recording:
                self._recorded_sessions.append(packet)

            return packet

    def get_status(self) -> dict[str, Any]:
        """Return live telemetry, connection state, Hz heartbeat, and watchdog status."""
        now = time.time()

        with self._lock:
            elapsed_since_last = now - self._last_packet_time if self._last_packet_time > 0 else 999.0
            is_alive = (self._last_packet_time > 0) and (elapsed_since_last <= self.watchdog_timeout_sec)

            # Compute Hz rate over past 2 seconds
            if len(self._packet_timestamps) >= 2:
                duration = self._packet_timestamps[-1] - self._packet_timestamps[0]
                hz = round(len(self._packet_timestamps) / max(0.1, duration), 1) if duration > 0 else 0.0
            else:
                hz = 1.0 if is_alive else 0.0

            if is_alive:
                status_msg = "LIVE HARDWARE MODEL CONNECTED"
                status_badge = "connected"
            elif self._last_packet_time > 0:
                status_msg = f"Hardware Signal Lost ({elapsed_since_last:.1f}s ago) — Holding Last Valid State"
                status_badge = "stale"
            else:
                status_msg = "Awaiting Physical Model Telemetry"
                status_badge = "standby"

            return {
                "connected": is_alive,
                "status_message": status_msg,
                "status_badge": status_badge,
                "heartbeat_hz": hz if is_alive else 0.0,
                "elapsed_since_packet_s": round(elapsed_since_last, 1),
                "total_packets_received": self._packet_count,
                "is_recording": self._is_recording,
                "recorded_points_count": len(self._recorded_sessions),
                "telemetry": self._latest_packet,
            }

    def start_recording(self) -> None:
        """Begin recording telemetry points for CSV export."""
        with self._lock:
            self._is_recording = True
            self._recorded_sessions = []

    def stop_recording(self) -> None:
        """Stop telemetry recording."""
        with self._lock:
            self._is_recording = False

    def export_csv(self) -> str:
        """Generate formatted CSV string of recorded telemetry data."""
        with self._lock:
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow([
                "timestamp", "device_id", "speed_kmh", "voltage_v", "current_a",
                "power_w", "soc_pct", "pitch_deg", "distance_m", "lat", "lon"
            ])
            for p in self._recorded_sessions:
                writer.writerow([
                    p.get("timestamp", 0.0),
                    p.get("device_id", ""),
                    p.get("speed_kmh", 0.0),
                    p.get("voltage_v", 0.0),
                    p.get("current_a", 0.0),
                    p.get("power_w", 0.0),
                    p.get("soc_pct", 0.0),
                    p.get("pitch_deg", 0.0),
                    p.get("distance_m", 0.0),
                    p.get("lat", ""),
                    p.get("lon", ""),
                ])
            return output.getvalue()


# Global hardware bridge singleton
hardware_bridge = HardwareBridge()
