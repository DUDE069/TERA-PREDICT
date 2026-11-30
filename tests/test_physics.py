"""TERA-PREDICT Phase 1 Physics Test Suite.

Verifies:
1. Flat vs. uphill vs. downhill energy math
2. Regenerative braking recovery and peak power capping
3. Drivetrain and auxiliary electrical load accounting
4. Exact N - 1 segment integrity from N coordinates
5. Safe bounds enforcement:
   - SoC clamped to [0.0, 100.0]% (no negative SoC, no >100% overcharge)
   - Zero-length and sub-meter segments (< 1m) handled without NaN/division by zero
   - Extreme speeds handled safely
6. Preset switching and custom parameters
7. Full simulation run on real-world sample route (Guwahati to Shillong)
"""

import json
import math
import sys
import unittest
from pathlib import Path
import numpy as np

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import config
from src.vehicle_model import (
    VehicleParams,
    EVPhysicsEngine,
    run_physics_prediction,
    DEFAULT_PRESET_ID,
)


class TestEVPhysicsEngine(unittest.TestCase):
    """Rigorous unit tests for EV physics calculations."""

    def setUp(self):
        """Set up standard vehicle model (Mid-size EV SUV) for testing."""
        self.vehicle = VehicleParams.from_preset("midsize_suv")
        self.engine = EVPhysicsEngine(self.vehicle)

    def test_n_minus_one_segment_integrity(self):
        """Verify N coordinates yield exactly N - 1 segments without artificial endpoint distance."""
        n_points = 25
        distances = np.linspace(0.0, 24000.0, n_points)  # 0 to 24 km
        elevations = np.linspace(100.0, 500.0, n_points)

        result = self.engine.simulate(
            distances_m=distances,
            elevations_m=elevations,
            initial_soc_pct=90.0,
        )

        self.assertEqual(result.coordinates_count, n_points)
        self.assertEqual(result.segments_count, n_points - 1)
        self.assertEqual(len(result.segment_details), n_points - 1)
        self.assertEqual(len(result.distances_km), n_points)
        self.assertEqual(len(result.elevations_m), n_points)
        self.assertEqual(len(result.soc_pct), n_points)
        self.assertEqual(len(result.flat_soc_pct), n_points)
        self.assertEqual(len(result.gradients_pct), n_points)
        self.assertEqual(len(result.power_kw), n_points)
        self.assertEqual(len(result.regen_kw), n_points)

        # Initial SoC matches
        self.assertAlmostEqual(result.soc_pct[0], 90.0, places=2)
        # Arrival SoC matches final element
        self.assertAlmostEqual(result.soc_pct[-1], result.summary["arrival_soc_pct"], places=1)
        # Segment 0 starts at distance 0 and ends at distance[1]
        self.assertAlmostEqual(result.segment_details[0]["start_distance_m"], 0.0)
        self.assertAlmostEqual(result.segment_details[0]["end_distance_m"], distances[1])
        # Segment N-2 ends at final distance
        self.assertAlmostEqual(result.segment_details[-1]["end_distance_m"], distances[-1])

    def test_flat_vs_uphill_vs_downhill_energy_math(self):
        """Verify climbing requires strictly more energy than flat road, and downhill recovers energy."""
        distance_total_m = 10000.0  # 10 km
        distances = [0.0, distance_total_m]

        # 1. Flat road: 100m to 100m (slope = 0)
        elev_flat = [100.0, 100.0]
        res_flat = self.engine.simulate(distances, elev_flat, initial_soc_pct=80.0)
        e_flat = res_flat.summary["terrain_energy_kwh"]

        # Flat road must consume positive energy
        self.assertGreater(e_flat, 0.0)
        self.assertAlmostEqual(e_flat, res_flat.summary["flat_energy_kwh"], places=4)
        self.assertAlmostEqual(res_flat.summary["terrain_delta_kwh"], 0.0, places=4)

        # 2. Uphill road: 100m to 500m (+400m climb, +4% gradient)
        elev_uphill = [100.0, 500.0]
        res_uphill = self.engine.simulate(distances, elev_uphill, initial_soc_pct=80.0)
        e_uphill = res_uphill.summary["terrain_energy_kwh"]

        # Uphill must require significantly more energy than flat road
        self.assertGreater(e_uphill, e_flat)
        self.assertGreater(res_uphill.summary["terrain_delta_kwh"], 0.0)
        self.assertGreater(res_uphill.summary["terrain_delta_pct"], 50.0)  # +400m climb is very heavy

        # Check gravitational work: delta_E_grav = m * g * delta_h in Joules -> kWh
        # Work = 1475 * 9.80665 * 400 J = 5.786 MJ = 1.607 kWh mechanical
        work_grav_kwh = (self.vehicle.mass_kg * config.GRAVITY_M_S2 * 400.0) / 3.6e6
        # Electrical energy delta should be roughly work_grav_kwh / drivetrain_efficiency
        expected_elec_delta = work_grav_kwh / self.vehicle.drivetrain_efficiency
        actual_delta = e_uphill - e_flat
        self.assertAlmostEqual(actual_delta, expected_elec_delta, delta=0.15)

        # 3. Downhill road: 500m to 100m (-400m descent, -4% gradient)
        elev_downhill = [500.0, 100.0]
        res_downhill = self.engine.simulate(distances, elev_downhill, initial_soc_pct=80.0)
        e_downhill = res_downhill.summary["terrain_energy_kwh"]

        # Downhill must consume strictly less energy than flat road
        self.assertLess(e_downhill, e_flat)
        # Should have captured positive regen energy
        self.assertGreater(res_downhill.summary["total_regen_kwh"], 0.0)
        # Arrival SoC for downhill should be higher than uphill
        self.assertGreater(res_downhill.summary["arrival_soc_pct"], res_uphill.summary["arrival_soc_pct"])

    def test_regenerative_braking_capping(self):
        """Verify regen power is scaled by regen_efficiency and strictly capped at max_regen_power_kw."""
        # Case 1: Moderate descent where regen power is below the max cap
        # Verify exact efficiency scaling
        distances_mod = [0.0, 5000.0]
        elevations_mod = [1000.0, 0.0]  # -20% grade at 72 km/h
        res_mod = self.engine.simulate(
            distances_m=distances_mod,
            elevations_m=elevations_mod,
            initial_soc_pct=50.0,
            speeds_kmh=[72.0],
        )
        seg_mod = res_mod.segment_details[0]
        self.assertTrue(seg_mod["is_regenerating"])
        self.assertLess(seg_mod["wheel_power_kw"], 0.0)
        # Power should be exactly scaled by regen_efficiency (~0.65)
        expected_raw_regen = abs(seg_mod["wheel_power_kw"]) * self.vehicle.regen_efficiency
        self.assertAlmostEqual(seg_mod["regen_power_kw"], expected_raw_regen, places=2)
        self.assertLess(seg_mod["regen_power_kw"], self.vehicle.max_regen_power_kw)

        # Case 2: Extreme steep descent where raw regen power exceeds max_regen_power_kw (35 kW)
        # 1250m drop over 5000m (-25% grade) at 90 km/h (25 m/s) -> mechanical power ~77 kW
        # Raw regen ~77 kW * 0.65 = ~50 kW > 35 kW
        distances_steep = [0.0, 5000.0]
        elevations_steep = [1250.0, 0.0]
        res_steep = self.engine.simulate(
            distances_m=distances_steep,
            elevations_m=elevations_steep,
            initial_soc_pct=50.0,
            speeds_kmh=[90.0],
        )
        seg_steep = res_steep.segment_details[0]
        self.assertTrue(seg_steep["is_regenerating"])
        # Must be strictly capped at max_regen_power_kw (35.0 kW for SUV)
        self.assertAlmostEqual(seg_steep["regen_power_kw"], self.vehicle.max_regen_power_kw, places=2)

    def test_soc_clamping_upper_and_lower_bounds(self):
        """Verify SoC cannot exceed 100% via downhill regen, and cannot drop below 0% on long climbs."""
        # Upper bound test: Start at 100% SoC and drive downhill
        distances = [0.0, 10000.0]
        elev_down = [1000.0, 0.0]
        res_full = self.engine.simulate(distances, elev_down, initial_soc_pct=100.0)
        # Cannot exceed 100%
        self.assertLessEqual(res_full.summary["arrival_soc_pct"], 100.0)
        for s in res_full.soc_pct:
            self.assertLessEqual(s, 100.0)

        # Lower bound test: Start at 2% SoC and drive 200 km uphill
        dist_long = np.linspace(0.0, 200000.0, 21)
        elev_up = np.linspace(0.0, 5000.0, 21)
        res_depleted = self.engine.simulate(dist_long, elev_up, initial_soc_pct=2.0)
        # Cannot drop below 0.0%
        self.assertGreaterEqual(res_depleted.summary["arrival_soc_pct"], 0.0)
        for s in res_depleted.soc_pct:
            self.assertGreaterEqual(s, 0.0)

    def test_zero_and_submeter_segment_safety(self):
        """Verify zero-length and sub-meter segments (< 1m) handle gracefully without NaN or division by zero."""
        # Include duplicates (0m delta) and tiny 0.2m increments
        distances = [0.0, 0.0, 0.2, 500.0, 500.5, 1000.0]
        elevations = [100.0, 100.0, 100.5, 120.0, 120.1, 150.0]

        result = self.engine.simulate(distances, elevations, initial_soc_pct=85.0)

        self.assertEqual(result.segments_count, 5)
        # Ensure no NaNs anywhere in output
        for s in result.soc_pct:
            self.assertFalse(math.isnan(s))
            self.assertFalse(math.isinf(s))
        for g in result.gradients_pct:
            self.assertFalse(math.isnan(g))
            self.assertFalse(math.isinf(g))
        for p in result.power_kw:
            self.assertFalse(math.isnan(p))
            self.assertFalse(math.isinf(p))

    def test_extreme_speed_handling(self):
        """Verify extreme speed inputs are safely clamped between 5 km/h and 160 km/h."""
        distances = [0.0, 1000.0, 2000.0]
        elevations = [50.0, 50.0, 50.0]
        extreme_speeds = [-50.0, 500.0]  # One negative/too slow, one hyper-speed

        result = self.engine.simulate(distances, elevations, initial_soc_pct=80.0, speeds_kmh=extreme_speeds)

        # Speeds in segment details should be clamped
        self.assertEqual(result.segment_details[0]["speed_kmh"], 5.0)
        self.assertEqual(result.segment_details[1]["speed_kmh"], 160.0)
        self.assertFalse(math.isnan(result.summary["terrain_energy_kwh"]))

    def test_presets_and_custom_parameters(self):
        """Verify all 3 presets instantiate cleanly and custom parameters override properly."""
        presets = ["compact_city", "midsize_suv", "long_range_sedan"]
        dist = [0.0, 5000.0]
        elev = [0.0, 100.0]

        for p_id in presets:
            v = VehicleParams.from_preset(p_id)
            eng = EVPhysicsEngine(v)
            res = eng.simulate(dist, elev, initial_soc_pct=90.0)
            self.assertGreater(res.summary["terrain_energy_kwh"], 0.0)
            self.assertEqual(res.summary["vehicle"]["preset_id"], p_id)

        # Test custom overrides
        custom_v = VehicleParams.from_preset(
            preset_id="compact_city",
            custom_mass_kg=1500.0,
            custom_speed_kmh=90.0,
            custom_aux_kw=2.5,
        )
        self.assertEqual(custom_v.mass_kg, 1500.0)
        self.assertEqual(custom_v.cruise_speed_kmh, 90.0)
        self.assertEqual(custom_v.aux_power_kw, 2.5)

    def test_real_world_hilly_demo_route(self):
        """Run physics simulation on pre-baked Guwahati-Shillong route and verify realistic metrics."""
        demo_path = PROJECT_ROOT / "data" / "sample_routes" / "hilly_demo.json"
        self.assertTrue(demo_path.exists(), f"Sample route not found at {demo_path}")

        with open(demo_path, "r", encoding="utf-8") as f:
            demo_data = json.load(f)

        distances_m = [d * 1000.0 for d in demo_data["distances_km"]]
        elevations_m = demo_data["elevations_m"]

        # Run with default midsize SUV preset starting at 95% SoC
        result = run_physics_prediction(
            distances_m=distances_m,
            elevations_m=elevations_m,
            preset_id="midsize_suv",
            initial_soc_pct=95.0,
        )

        summary = result["summary"]
        self.assertAlmostEqual(summary["total_distance_km"], 95.0, places=1)
        self.assertGreater(summary["total_ascent_m"], 1400.0)
        self.assertGreater(summary["terrain_energy_kwh"], summary["flat_energy_kwh"])
        # Terrain delta should be positive and substantial (+30% to +60%)
        self.assertGreater(summary["terrain_delta_pct"], 25.0)
        # Total regen energy must be positive due to downhill dip near Umiam lake
        self.assertGreater(summary["total_regen_kwh"], 0.0)
        # Arrival SoC must be lower than flat arrival SoC
        self.assertLess(summary["arrival_soc_pct"], summary["flat_arrival_soc_pct"])
        self.assertGreater(summary["arrival_soc_pct"], 0.0)

    def test_dynamic_terrain_classification_and_inverter_status(self):
        """Verify dynamic classification (Steep Climb, Climb, Flat, Downhill, Steep Downhill) and inverter status."""
        # 6 coordinates -> 5 segments of 1000m each
        distances = [0.0, 1000.0, 2000.0, 3000.0, 4000.0, 5000.0]
        # Seg 0: +70m (+7.0% grade) -> Steep Climb
        # Seg 1: +30m (+3.0% grade) -> Climb
        # Seg 2: 0m (0.0% grade) -> Flat
        # Seg 3: -30m (-3.0% grade) -> Downhill
        # Seg 4: -80m (-8.0% grade) -> Steep Downhill
        elevations = [100.0, 170.0, 200.0, 200.0, 170.0, 90.0]

        result = self.engine.simulate(distances, elevations, initial_soc_pct=90.0)
        segs = result.segment_details

        self.assertEqual(len(segs), 5)

        # Seg 0: Steep Climb
        self.assertEqual(segs[0]["terrain_classification"], "Steep Climb")
        self.assertEqual(segs[0]["inverter_status"], "CONSUMING / DISCHARGING")
        self.assertGreater(segs[0]["energy_wh"], 0.0)
        self.assertEqual(segs[0]["regen_wh"], 0.0)

        # Seg 1: Climb
        self.assertEqual(segs[1]["terrain_classification"], "Climb")
        self.assertEqual(segs[1]["inverter_status"], "CONSUMING / DISCHARGING")

        # Seg 2: Flat
        self.assertEqual(segs[2]["terrain_classification"], "Flat")
        self.assertEqual(segs[2]["inverter_status"], "CONSUMING / DISCHARGING")

        # Seg 3: Downhill
        self.assertEqual(segs[3]["terrain_classification"], "Downhill")
        self.assertEqual(segs[3]["inverter_status"], "CHARGING / REGENERATING")
        self.assertGreater(segs[3]["regen_wh"], 0.0)

        # Seg 4: Steep Downhill
        self.assertEqual(segs[4]["terrain_classification"], "Steep Downhill")
        self.assertEqual(segs[4]["inverter_status"], "CHARGING / REGENERATING")
        self.assertGreater(segs[4]["regen_wh"], segs[3]["regen_wh"])
        # Cumulative regen should increase
        self.assertGreater(segs[4]["cumulative_regen_kwh"], segs[3]["cumulative_regen_kwh"])



if __name__ == "__main__":
    unittest.main(verbosity=2)
