"""TERA-PREDICT Mock Physical Hardware EV Model.

Simulates an IoT/RC car (ESP32 / Arduino + INA219 current sensor + MPU6050 IMU)
driving along terrain and pushing telemetry packets over Wi-Fi HTTP push to:
POST http://localhost:5000/api/hardware/telemetry

Usage:
  python scripts/mock_hardware_car.py [--url http://localhost:5000/api/hardware/telemetry] [--count 50] [--rate 3]
"""

from __future__ import annotations
import argparse
import math
import sys
import time
import requests


def run_mock_hardware(
    target_url: str = "http://localhost:5000/api/hardware/telemetry",
    count: int = 40,
    rate_hz: float = 2.0,
):
    print("=" * 65)
    print("   TERA-PREDICT Mock IoT/RC Physical EV Model Telemetry Sender")
    print(f"   Target URL: {target_url}")
    print(f"   Transmission Rate: {rate_hz} Hz ({1.0 / rate_hz:.2f}s interval)")
    print(f"   Packet Count: {'Infinite (Ctrl+C to stop)' if count <= 0 else count}")
    print("=" * 65)

    interval = 1.0 / rate_hz
    session = requests.Session()

    # Initial physical model state (3S LiPo battery, ~12.0V)
    battery_voltage = 12.2
    soc = 92.0
    iteration = 0

    try:
        while True:
            iteration += 1
            t = iteration * interval

            # Simulate driving over undulating terrain (hills and flats)
            pitch_deg = round(6.0 * math.sin(t * 0.4), 1)  # -6.0° to +6.0°
            speed_kmh = round(18.0 + 4.0 * math.cos(t * 0.2), 1)

            # Motor current draw correlates with pitch (slope) and speed
            if pitch_deg > 1.0:
                # Climbing uphill: higher current draw
                current_a = round(2.5 + (pitch_deg / 6.0) * 2.8, 2)
            elif pitch_deg < -1.0:
                # Descending downhill: low current or minor regen
                current_a = round(max(-0.6, 0.4 + (pitch_deg / 6.0) * 1.0), 2)
            else:
                # Flat road cruising
                current_a = round(1.6 + 0.3 * math.sin(t), 2)

            # Small continuous battery voltage sag
            battery_voltage = max(10.5, round(12.2 - (iteration * 0.002), 2))
            soc = max(5.0, round(92.0 - (iteration * 0.015), 1))

            packet = {
                "device_id": "esp32_model_ev_01",
                "speed_kmh": speed_kmh,
                "voltage_v": battery_voltage,
                "current_a": current_a,
                "soc_pct": soc,
                "pitch_deg": pitch_deg,
                "lat": 26.1445 + (iteration * 0.0001),
                "lon": 91.7362 + (iteration * 0.0001),
                "timestamp": time.time(),
            }

            power_w = round(battery_voltage * current_a, 1)

            try:
                resp = session.post(target_url, json=packet, timeout=2.0)
                if resp.status_code == 200:
                    status_text = "OK"
                else:
                    status_text = f"HTTP {resp.status_code}"
            except Exception as e:
                status_text = f"FAIL ({type(e).__name__})"

            print(
                f"[{iteration:03d}] Pitch: {pitch_deg:+4.1f}° | Speed: {speed_kmh:4.1f} km/h | "
                f"Pack: {battery_voltage:4.1f}V @ {current_a:+4.2f}A ({power_w:+5.1f}W) | "
                f"SoC: {soc:4.1f}% | Send: {status_text}"
            )

            if count > 0 and iteration >= count:
                print(f"\n[INFO] Completed {count} packets. Mock transmission finished.")
                break

            time.sleep(interval)

    except KeyboardInterrupt:
        print("\n[INFO] Transmission stopped by user.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="TERA-PREDICT Mock Hardware Telemetry Sender")
    parser.add_argument("--url", default="http://localhost:5000/api/hardware/telemetry", help="Target endpoint")
    parser.add_argument("--count", type=int, default=30, help="Number of packets (0 for infinite)")
    parser.add_argument("--rate", type=float, default=2.0, help="Packet rate in Hz")
    args = parser.parse_args()

    run_mock_hardware(target_url=args.url, count=args.count, rate_hz=args.rate)
