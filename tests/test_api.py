"""TERA-PREDICT Phase 4 Flask API & Dashboard Test Suite.

Verifies:
1. Web server initialization and HTML dashboard rendering (GET /)
2. Health & diagnostics endpoint (GET /api/health)
3. EV Vehicle Presets endpoint (GET /api/vehicle-presets)
4. Offline Demo routes catalogue (GET /api/demo-routes)
5. Geocoding endpoint (GET /api/geocode)
6. Route prediction API (POST /api/predict) with offline demo and real coordinates
7. Route Ahead Assistant lookahead API (POST /api/assistant)
8. Input validation and calm error handling (HTTP 400 on identical coordinates)
"""

import json
import sys
import unittest
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app import app


class TestFlaskAPI(unittest.TestCase):
    """Test suite for TERA-PREDICT Flask REST API endpoints."""

    def setUp(self):
        self.app = app
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def test_dashboard_html_rendering(self):
        """Verify root route (GET /) serves index.html with 200 OK and brand assets."""
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode("utf-8")
        self.assertIn("TERA-PREDICT", html)
        self.assertIn("Route Ahead Assistant", html)
        self.assertIn("leaflet.js", html)
        self.assertIn("chart.umd.min.js", html)

    def test_health_check(self):
        """Verify GET /api/health returns healthy status JSON."""
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["status"], "healthy")
        self.assertEqual(data["app"], "TERA-PREDICT")
        self.assertIn("provider", data)

    def test_vehicle_presets_endpoint(self):
        """Verify GET /api/vehicle-presets returns standard EV presets."""
        resp = self.client.get("/api/vehicle-presets")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertIn("presets", data)
        preset_ids = [p["id"] for p in data["presets"]]
        self.assertIn("compact_city", preset_ids)
        self.assertIn("midsize_suv", preset_ids)
        self.assertIn("long_range_sedan", preset_ids)

    def test_demo_routes_endpoint(self):
        """Verify GET /api/demo-routes lists hilly and flat routes."""
        resp = self.client.get("/api/demo-routes")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertIn("routes", data)
        types = [r["type"] for r in data["routes"]]
        self.assertIn("hilly", types)
        self.assertIn("flat", types)

    def test_geocode_endpoint(self):
        """Verify GET /api/geocode returns results for place queries."""
        resp = self.client.get("/api/geocode?q=Guwahati&limit=2")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertIsInstance(data, list)

    def test_predict_endpoint_offline_demo(self):
        """Verify POST /api/predict loads offline demo route with full telemetry."""
        payload = {
            "is_demo": True,
            "demo_type": "hilly",
            "preset_id": "midsize_suv",
            "initial_soc_pct": 85.0,
            "cruise_speed_kmh": 65.0,
        }
        resp = self.client.post("/api/predict", json=payload)
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()

        self.assertIn("meta", data)
        self.assertIn("coordinates", data)
        self.assertIn("distances_km", data)
        self.assertIn("elevations_m", data)
        self.assertIn("gradients_pct", data)
        self.assertIn("physics", data)

        summary = data["physics"]["summary"]
        self.assertGreater(summary["terrain_energy_kwh"], 0.0)
        self.assertGreater(summary["total_ascent_m"], 1000.0)
        self.assertEqual(data["meta"]["source_badge"], "Source: Offline Demo Route")

    def test_predict_endpoint_validation_error(self):
        """Verify POST /api/predict returns HTTP 400 for identical origin/dest coordinates."""
        payload = {
            "origin_lon": 91.7362,
            "origin_lat": 26.1445,
            "dest_lon": 91.7362,
            "dest_lat": 26.1445,
        }
        resp = self.client.post("/api/predict", json=payload)
        self.assertEqual(resp.status_code, 400)
        data = resp.get_json()
        self.assertIn("error", data)
        self.assertIn("identical or too close", data["error"])

    def test_assistant_endpoint(self):
        """Verify POST /api/assistant computes lookahead state from route payload."""
        # First get a valid route payload
        pred_resp = self.client.post("/api/predict", json={"is_demo": True, "demo_type": "hilly"})
        route_payload = pred_resp.get_json()

        # Call assistant endpoint at km 20 (20,000m)
        ast_resp = self.client.post("/api/assistant", json={
            "route_payload": route_payload,
            "current_distance_m": 20000.0,
        })
        self.assertEqual(ast_resp.status_code, 200)
        ast_data = ast_resp.get_json()

        self.assertIn("current_position", ast_data)
        self.assertIn("windows", ast_data)
        self.assertIn("active_card", ast_data)
        self.assertIn("250m", ast_data["windows"])
        self.assertIn("500m", ast_data["windows"])
        self.assertIn("1km", ast_data["windows"])

    def test_config_endpoint_get_and_post(self):
        """Verify GET and POST /api/config for runtime provider switching and Google key settings."""
        # 1. GET config
        resp = self.client.get("/api/config")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertIn("provider", data)
        self.assertIn("has_google_key", data)

        # 2. POST config update
        post_resp = self.client.post("/api/config", json={
            "provider": "free_keyless",
            "google_api_key": "test_google_key_sample",
        })
        self.assertEqual(post_resp.status_code, 200)
        post_data = post_resp.get_json()
        self.assertEqual(post_data["status"], "success")
        self.assertIn("provider", post_data)

    def test_reverse_geocode_endpoint(self):
        """Verify GET /api/reverse-geocode returns coordinate information for GPS quick-fill."""
        resp = self.client.get("/api/reverse-geocode?lat=26.1445&lon=91.7362")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertIn("name", data)
        self.assertIn("lat", data)
        self.assertIn("lon", data)

        # Missing params error
        bad_resp = self.client.get("/api/reverse-geocode")
        self.assertEqual(bad_resp.status_code, 200)  # Default fallback coordinates handle gracefully

    def test_predict_custom_battery_and_regen_physics(self):
        """Verify POST /api/predict accepts custom battery capacity and regen efficiency."""
        payload = {
            "is_demo": True,
            "demo_type": "hilly",
            "preset_id": "midsize_suv",
            "custom_battery_capacity_kwh": 65.0,
            "custom_regen_efficiency": 70.0,
            "custom_mass_kg": 1600.0,
        }
        resp = self.client.post("/api/predict", json=payload)
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()

        v = data["physics"]["summary"]["vehicle"]
        self.assertEqual(v["battery_capacity_kwh"], 65.0)
        self.assertEqual(v["regen_efficiency"], 0.70)
        self.assertEqual(v["mass_kg"], 1600.0)

        # Verify dynamic segment fields
        segments = data["physics"]["segment_details"]
        self.assertGreater(len(segments), 0)
        first_seg = segments[0]
        self.assertIn("terrain_classification", first_seg)
        self.assertIn("inverter_status", first_seg)
        self.assertIn("energy_wh", first_seg)
        self.assertIn("regen_wh", first_seg)
        self.assertIn("cumulative_energy_kwh", first_seg)
        self.assertIn(first_seg["inverter_status"], ["CHARGING / REGENERATING", "CONSUMING / DISCHARGING"])



if __name__ == "__main__":
    unittest.main(verbosity=2)
