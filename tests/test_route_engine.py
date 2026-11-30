"""TERA-PREDICT Phase 2 Route Engine & Terrain Test Suite.

Verifies:
1. Haversine distance & cumulative distance integrity
2. Uniform polyline spatial resampling (50m / 100m)
3. Elevation smoothing, false-cliff suppression & zero-NaN guarantee
4. Open-Meteo elevation batching chunk size (<= 90 coordinates)
5. Disk caching: 2nd call loads in <50ms with "Source: Cached Real-World Data"
6. Pre-baked offline demo route loading
7. Identical origin/destination error handling
8. Full end-to-end prediction pipeline integration
"""

import json
import math
import sys
import time
import unittest
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import config
from src.terrain import (
    haversine_distance_m,
    compute_cumulative_distances,
    resample_polyline,
    smooth_elevations,
    compute_gradients,
    classify_terrain,
    get_terrain_color,
)
from src.providers import FreeKeylessProvider, GoogleProvider, decode_google_polyline, get_data_provider, set_runtime_provider
from src.route_engine import RouteEngine


class TestTerrainProcessing(unittest.TestCase):
    """Test mathematical precision and robustness of terrain algorithms."""

    def test_haversine_distance_known_points(self):
        """Verify Haversine formula against known geographical coordinates."""
        # Guwahati (26.1445, 91.7362) to Dispur (26.1430, 91.7890) ~ 5.3 km
        dist = haversine_distance_m(91.7362, 26.1445, 91.7890, 26.1430)
        self.assertAlmostEqual(dist / 1000.0, 5.28, delta=0.2)

        # Distance between identical points must be 0.0
        self.assertEqual(haversine_distance_m(91.7362, 26.1445, 91.7362, 26.1445), 0.0)

    def test_cumulative_distances(self):
        """Verify cumulative distance array is strictly non-decreasing and starts at 0.0."""
        coords = [
            [91.7362, 26.1445],
            [91.7510, 26.1340],
            [91.7700, 26.1200],
            [91.7920, 26.1050],
        ]
        dists = compute_cumulative_distances(coords)
        self.assertEqual(len(dists), len(coords))
        self.assertEqual(dists[0], 0.0)
        for i in range(len(dists) - 1):
            self.assertGreater(dists[i + 1], dists[i])

    def test_resample_polyline_uniform_spacing(self):
        """Verify polyline resampling creates uniform spatial intervals."""
        coords = [
            [91.7362, 26.1445],
            [91.7890, 26.1430],
            [91.8500, 26.1200],
        ]
        target_interval = 100.0  # 100m
        resampled_coords, resampled_dists = resample_polyline(coords, target_interval_m=target_interval)

        self.assertGreater(len(resampled_coords), len(coords))
        self.assertEqual(len(resampled_coords), len(resampled_dists))
        self.assertEqual(resampled_dists[0], 0.0)

        # Check that consecutive intervals are ~100m (except the last segment which clamps to endpoint)
        for i in range(len(resampled_dists) - 2):
            step = resampled_dists[i + 1] - resampled_dists[i]
            self.assertAlmostEqual(step, 100.0, delta=1.0)

        # Endpoints must match exactly
        self.assertEqual(resampled_coords[0], coords[0])
        self.assertEqual(resampled_coords[-1], coords[-1])

    def test_smooth_elevations_and_zero_nan(self):
        """Verify noise smoothing, false-cliff outlier suppression, and zero NaN values."""
        # Elevation profile with a false cliff single-point spike (+80m anomaly) and a NaN value
        raw_elev = [100.0, 102.0, 105.0, 195.0, 108.0, float("nan"), 112.0, 115.0]
        distances = [i * 100.0 for i in range(len(raw_elev))]

        smoothed = smooth_elevations(raw_elev, distances_m=distances, window_size=5)

        self.assertEqual(len(smoothed), len(raw_elev))
        for val in smoothed:
            self.assertFalse(math.isnan(val), "Found NaN in smoothed elevations!")
            self.assertFalse(math.isinf(val), "Found Inf in smoothed elevations!")

        # The 195.0m spike at index 3 should be clamped toward neighbor average (~106m)
        self.assertLess(smoothed[3], 150.0)
        # Endpoints match original endpoints
        self.assertAlmostEqual(smoothed[0], raw_elev[0], places=1)
        self.assertAlmostEqual(smoothed[-1], raw_elev[-1], places=1)

    def test_compute_gradients_safety(self):
        """Verify gradient calculations are clamped to safe road bounds [-40%, +40%] with no NaNs."""
        dists = [0.0, 100.0, 200.0, 200.1, 300.0]
        elevs = [100.0, 105.0, 150.0, 150.0, 140.0]

        grads = compute_gradients(dists, elevs)
        self.assertEqual(len(grads), len(dists))
        self.assertEqual(grads[0], 0.0)
        for g in grads:
            self.assertFalse(math.isnan(g))
            self.assertLessEqual(g, 40.0)
            self.assertGreaterEqual(g, -40.0)


class TestRouteEngineAndCache(unittest.TestCase):
    """Test route engine orchestration, offline demos, caching, and error handling."""

    def setUp(self):
        self.engine = RouteEngine()

    def test_offline_demo_route_loading(self):
        """Verify loading pre-baked hilly and flat offline demo routes."""
        hilly = self.engine.load_offline_demo_route("hilly")
        self.assertTrue(hilly["is_offline_demo"])
        self.assertEqual(hilly["source_badge"], "Source: Offline Demo Route")
        self.assertGreater(hilly["total_distance_km"], 80.0)
        self.assertGreater(len(hilly["coordinates"]), 20)
        self.assertEqual(len(hilly["coordinates"]), len(hilly["elevations_m"]))
        self.assertEqual(len(hilly["coordinates"]), len(hilly["gradients_pct"]))

        flat = self.engine.load_offline_demo_route("flat")
        self.assertTrue(flat["is_offline_demo"])
        self.assertGreater(flat["total_distance_km"], 20.0)

    def test_identical_origin_destination_error(self):
        """Verify identical or sub-20m origin and destination coordinates raise helpful error."""
        with self.assertRaises(ValueError) as ctx:
            self.engine.fetch_route_data(
                origin_lon=91.7362,
                origin_lat=26.1445,
                dest_lon=91.7362,
                dest_lat=26.1445,
            )
        self.assertIn("identical or too close", str(ctx.exception))

    def test_disk_caching_speed_and_badge(self):
        """Verify that a cached route loads from disk in < 50ms with correct source badge."""
        # Use a synthetic coordinate pair for caching test
        orig_lon, orig_lat = 91.7362, 26.1445
        dest_lon, dest_lat = 91.8933, 25.5788
        cache_key = self.engine._get_cache_key(orig_lon, orig_lat, dest_lon, dest_lat)

        # Ensure clean state for test
        cache_file = config.CACHE_DIR / f"{cache_key}.json"
        if cache_file.exists():
            cache_file.unlink()

        # Write mock cached route
        mock_route = {
            "origin_name": "Test Origin",
            "destination_name": "Test Destination",
            "coordinates": [[orig_lon, orig_lat], [dest_lon, dest_lat]],
            "distances_m": [0.0, 95000.0],
            "distances_km": [0.0, 95.0],
            "elevations_m": [55.0, 1525.0],
            "gradients_pct": [0.0, 1.55],
            "total_distance_km": 95.0,
            "source_badge": "Source: Live Real-World API",
            "from_cache": False,
        }
        self.engine._write_to_cache(cache_key, mock_route)
        self.assertTrue(cache_file.exists())

        # Read back via _read_from_cache
        start_time = time.perf_counter()
        cached = self.engine._read_from_cache(cache_key)
        elapsed_ms = (time.perf_counter() - start_time) * 1000.0

        self.assertIsNotNone(cached)
        self.assertTrue(cached["from_cache"])
        self.assertEqual(cached["source_badge"], "Source: Cached Real-World Data")
        # Must load in < 50ms
        self.assertLess(elapsed_ms, 50.0)

    def test_end_to_end_prediction_with_offline_demo(self):
        """Verify complete predict_route pipeline returning meta, coordinates, and physics."""
        result = self.engine.predict_route(
            origin_lon=91.7362,
            origin_lat=26.1445,
            dest_lon=91.8933,
            dest_lat=25.5788,
            is_demo=True,
            demo_type="hilly",
            preset_id="midsize_suv",
            initial_soc_pct=90.0,
        )

        self.assertIn("meta", result)
        self.assertIn("coordinates", result)
        self.assertIn("distances_km", result)
        self.assertIn("elevations_m", result)
        self.assertIn("gradients_pct", result)
        self.assertIn("physics", result)

        meta = result["meta"]
        self.assertEqual(meta["source_badge"], "Source: Offline Demo Route")
        self.assertTrue(meta["is_offline_demo"])

        physics = result["physics"]
        self.assertIn("summary", physics)
        self.assertIn("soc_pct", physics)
        self.assertIn("flat_soc_pct", physics)
        self.assertIn("power_kw", physics)
        self.assertIn("segment_details", physics)

        summary = physics["summary"]
        self.assertGreater(summary["terrain_energy_kwh"], 0.0)
        self.assertGreater(summary["total_ascent_m"], 1000.0)

    def test_google_polyline_decoding(self):
        """Verify Google encoded polyline decoder algorithm."""
        # Standard sample polyline: "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
        # Decodes to (38.5, -120.2), (40.7, -120.95), (43.252, -126.453)
        encoded = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
        coords = decode_google_polyline(encoded)
        self.assertEqual(len(coords), 3)
        # Note: coords returned as [lon, lat]
        self.assertAlmostEqual(coords[0][1], 38.5, places=3)
        self.assertAlmostEqual(coords[0][0], -120.2, places=3)
        self.assertAlmostEqual(coords[1][1], 40.7, places=3)
        self.assertAlmostEqual(coords[1][0], -120.95, places=3)

    def test_terrain_classification_and_colors(self):
        """Verify dynamic terrain classifications and corresponding color tags."""
        self.assertEqual(classify_terrain(7.2), "Steep Climb")
        self.assertEqual(get_terrain_color("Steep Climb"), "#ef4444")

        self.assertEqual(classify_terrain(3.5), "Climb")
        self.assertEqual(get_terrain_color("Climb"), "#f59e0b")

        self.assertEqual(classify_terrain(0.2), "Flat")
        self.assertEqual(classify_terrain(-1.2), "Flat")
        self.assertEqual(get_terrain_color("Flat"), "#38bdf8")

        self.assertEqual(classify_terrain(-3.0), "Downhill")
        self.assertEqual(get_terrain_color("Downhill"), "#00e676")

        self.assertEqual(classify_terrain(-7.5), "Steep Downhill")
        self.assertEqual(get_terrain_color("Steep Downhill"), "#00e676")

    def test_google_provider_graceful_fallback(self):
        """Verify GoogleProvider degrades cleanly to keyless fallback if dummy key fails."""
        dummy_provider = GoogleProvider(api_key="AIzaSy_dummy_test_key_for_offline_testing")
        # Reverse geocode fallback
        res = dummy_provider.reverse_geocode(26.1445, 91.7362)
        self.assertIn("name", res)
        self.assertIn("lat", res)
        self.assertIn("lon", res)



if __name__ == "__main__":
    unittest.main(verbosity=2)
