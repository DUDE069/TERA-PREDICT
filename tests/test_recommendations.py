"""TERA-PREDICT Phase 3 Route Ahead Assistant Test Suite.

Verifies:
1. Dynamic lookahead windows (250m, 500m, 1km) at route start (0m)
2. Mid-route lookahead slice (~45 km)
3. Steepest climb hotspot detection and high motor load advice
4. Final 100m boundary safety (no IndexError, clean arrival message)
5. Low battery (<15%) and critical battery depletion (0%) route warnings
6. Map coordinate snapping and current telemetry interpolation
"""

import math
import sys
import unittest
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.route_engine import RouteEngine
from src.recommendations import RouteAheadAssistant, LookaheadWindow


class TestRouteAheadAssistant(unittest.TestCase):
    """Test lookahead slicing, driver recommendations, and route warning alerts."""

    @classmethod
    def setUpClass(cls):
        """Prepare sample route prediction payload using the hilly mountain demo route."""
        cls.engine = RouteEngine()
        cls.payload = cls.engine.predict_route(
            origin_lon=91.7362,
            origin_lat=26.1445,
            dest_lon=91.8933,
            dest_lat=25.5788,
            is_demo=True,
            demo_type="hilly",
            preset_id="midsize_suv",
            initial_soc_pct=90.0,
        )

    def test_start_of_route_lookahead(self):
        """Verify lookahead at route beginning (0m)."""
        state = RouteAheadAssistant.get_assistant_state(self.payload, current_distance_m=0.0)

        pos = state["current_position"]
        self.assertEqual(pos["distance_m"], 0.0)
        self.assertEqual(pos["distance_km"], 0.0)
        self.assertEqual(pos["progress_pct"], 0.0)
        self.assertAlmostEqual(pos["soc_pct"], 90.0, places=1)
        self.assertIsNotNone(pos["coordinate"])

        windows = state["windows"]
        self.assertIn("250m", windows)
        self.assertIn("500m", windows)
        self.assertIn("1km", windows)

        win_250 = windows["250m"]
        self.assertEqual(win_250["start_distance_m"], 0.0)
        self.assertEqual(win_250["end_distance_m"], 250.0)
        self.assertEqual(win_250["actual_distance_m"], 250.0)

        active = state["active_card"]
        self.assertIn("title", active)
        self.assertIn("text", active)
        self.assertIn(active["severity"], ["info", "caution", "warning", "positive"])

    def test_mid_route_lookahead(self):
        """Verify lookahead at mid-route (~45 km)."""
        mid_d_m = 45000.0  # 45 km
        state = RouteAheadAssistant.get_assistant_state(self.payload, current_distance_m=mid_d_m)

        pos = state["current_position"]
        self.assertEqual(pos["distance_km"], 45.0)
        self.assertGreater(pos["progress_pct"], 40.0)
        self.assertLess(pos["progress_pct"], 60.0)

        # Elevation at 45km should be higher than starting elevation (~55m)
        self.assertGreater(pos["elevation_m"], 300.0)

        win_500 = state["windows"]["500m"]
        self.assertEqual(win_500["start_distance_m"], 45000.0)
        self.assertEqual(win_500["end_distance_m"], 45500.0)
        self.assertEqual(win_500["actual_distance_m"], 500.0)

    def test_final_100m_boundary_safety(self):
        """Verify lookahead near route completion (< 100m from destination) handles clamping safely."""
        total_d_m = self.payload["distances_km"][-1] * 1000.0
        near_end_m = total_d_m - 80.0  # 80m from finish

        state = RouteAheadAssistant.get_assistant_state(self.payload, current_distance_m=near_end_m)

        windows = state["windows"]
        # 250m, 500m, and 1km windows must all safely clamp to route end
        for win_name in ["250m", "500m", "1km"]:
            w = windows[win_name]
            self.assertLessEqual(w["end_distance_m"], total_d_m)
            self.assertAlmostEqual(w["actual_distance_m"], 80.0, delta=1.0)

        # Exact destination arrival test
        state_dest = RouteAheadAssistant.get_assistant_state(self.payload, current_distance_m=total_d_m)
        self.assertEqual(state_dest["current_position"]["progress_pct"], 100.0)
        self.assertEqual(state_dest["windows"]["500m"]["actual_distance_m"], 0.0)
        self.assertEqual(state_dest["windows"]["500m"]["recommendation_title"], "Destination Reached")

    def test_steepest_climb_hotspot_recommendations(self):
        """Verify that assistant flags steep climb and generates high motor demand warning."""
        # Check warnings on hilly route
        warnings = self.payload["physics"].get("summary")
        assistant_warnings = RouteAheadAssistant.analyze_route_warnings(
            distances_km=self.payload["distances_km"],
            elevations_m=self.payload["elevations_m"],
            gradients_pct=self.payload["gradients_pct"],
            soc_pct=self.payload["physics"]["soc_pct"],
        )

        climb_warnings = [w for w in assistant_warnings if w["type"] == "steepest_climb"]
        self.assertGreaterEqual(len(climb_warnings), 1)
        climb_warn = climb_warnings[0]
        self.assertIn("Hotspot", climb_warn["title"])
        self.assertGreaterEqual(climb_warn["location_km"], 0.0)

        # Test lookahead slice directly inside the steepest climb zone
        hotspot_d_m = climb_warn["location_km"] * 1000.0
        state = RouteAheadAssistant.get_assistant_state(self.payload, current_distance_m=hotspot_d_m)
        self.assertIn("Climb", state["active_card"]["title"])
        self.assertGreater(state["active_card"]["motor_load_pct"], 0.0)

    def test_low_soc_and_depletion_warnings(self):
        """Verify detection of low battery (<15%) and critical battery depletion (0%)."""
        distances_km = [0.0, 20.0, 40.0, 60.0, 80.0]
        elevations_m = [50.0, 100.0, 150.0, 200.0, 250.0]
        gradients_pct = [0.0, 0.25, 0.25, 0.25, 0.25]

        # Case 1: Low SoC (< 15% on arrival)
        soc_low = [40.0, 32.0, 24.0, 16.0, 8.0]
        warns_low = RouteAheadAssistant.analyze_route_warnings(distances_km, elevations_m, gradients_pct, soc_low)
        self.assertTrue(any(w["type"] == "low_charge" for w in warns_low))

        # Case 2: Battery Depletion (reaches 0% at km 60.0)
        soc_depleted = [30.0, 20.0, 10.0, 0.0, 0.0]
        warns_depleted = RouteAheadAssistant.analyze_route_warnings(distances_km, elevations_m, gradients_pct, soc_depleted)
        dep_warn = next((w for w in warns_depleted if w["type"] == "battery_depletion"), None)
        self.assertIsNotNone(dep_warn)
        self.assertEqual(dep_warn["location_km"], 60.0)
        self.assertEqual(dep_warn["severity"], "danger")


if __name__ == "__main__":
    unittest.main(verbosity=2)
