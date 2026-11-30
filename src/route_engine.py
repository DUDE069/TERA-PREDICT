"""TERA-PREDICT Route Engine Orchestrator.

Coordinates:
1. Geocoding & coordinate resolution
2. Road routing & polyline extraction
3. Spatial resampling & elevation profile smoothing
4. Deterministic disk caching (<50ms responses for cached routes)
5. Offline demo route fallback
6. Multi-threaded request deduplication
7. Integrated EV physics simulation
"""

from __future__ import annotations
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import threading
import time
from typing import Any
import numpy as np

import config
from src.providers import get_data_provider, BaseDataProvider
from src.terrain import resample_polyline, smooth_elevations, compute_gradients
from src.vehicle_model import run_physics_prediction

logger = logging.getLogger("tera_predict.route_engine")


class RouteEngine:
    """Central engine managing routes, terrain processing, caching, and energy simulation."""

    def __init__(self, provider: BaseDataProvider | None = None):
        self._provider = provider
        self._inflight_lock = threading.Lock()
        self._inflight_requests: dict[str, threading.Event] = {}
        self._inflight_results: dict[str, dict[str, Any]] = {}

    @property
    def provider(self) -> BaseDataProvider:
        return self._provider or get_data_provider()

    @staticmethod
    def _get_cache_key(origin_lon: float, origin_lat: float, dest_lon: float, dest_lat: float) -> str:
        """Generate a deterministic 16-character MD5 hash key for origin/destination coordinate pair."""
        key_str = f"{origin_lon:.5f},{origin_lat:.5f}_{dest_lon:.5f},{dest_lat:.5f}"
        return hashlib.md5(key_str.encode("utf-8")).hexdigest()[:16]

    def _read_from_cache(self, cache_key: str) -> dict[str, Any] | None:
        """Attempt to read and return a cached route dataset if caching is enabled and valid."""
        if not config.CACHE_ENABLED:
            return None

        cache_file = config.CACHE_DIR / f"{cache_key}.json"
        if not cache_file.exists():
            return None

        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                data = json.load(f)

            # Check expiration
            cached_at = data.get("cached_at", 0)
            max_age_sec = config.CACHE_EXPIRATION_HOURS * 3600
            if time.time() - cached_at > max_age_sec:
                return None

            data["source_badge"] = "Source: Cached Real-World Data"
            data["from_cache"] = True
            return data
        except Exception as e:
            logger.warning("Failed to read cache file %s: %s", cache_file, e)
            return None

    def _write_to_cache(self, cache_key: str, route_data: dict[str, Any]) -> None:
        """Write processed route and elevation data to disk cache."""
        if not config.CACHE_ENABLED:
            return

        cache_file = config.CACHE_DIR / f"{cache_key}.json"
        try:
            cache_payload = dict(route_data)
            cache_payload["cached_at"] = time.time()
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(cache_payload, f)
        except Exception as e:
            logger.warning("Failed to write cache file %s: %s", cache_file, e)

    def load_offline_demo_route(self, route_type: str = "hilly") -> dict[str, Any]:
        """Load pre-baked offline demo route from sample_routes directory."""
        filename = "hilly_demo.json" if route_type == "hilly" else "flat_demo.json"
        file_path = config.SAMPLE_ROUTES_DIR / filename

        if not file_path.exists():
            raise FileNotFoundError(f"Offline demo route file not found: {file_path}")

        with open(file_path, "r", encoding="utf-8") as f:
            demo_raw = json.load(f)

        coords = demo_raw["coordinates"]
        elevations = demo_raw["elevations_m"]
        distances_m = [d * 1000.0 for d in demo_raw["distances_km"]]

        # Resample for smooth visualization using provided road distances
        resampled_coords, resampled_dists_m = resample_polyline(coords, raw_distances_m=distances_m)
        # Interpolate elevations matching resampled distances
        orig_dists = np_array = distances_m
        interp_elevations = list(smooth_elevations(
            [float(np.interp(d, orig_dists, elevations)) for d in resampled_dists_m]
        ))
        gradients = compute_gradients(resampled_dists_m, interp_elevations)

        return {
            "origin_name": demo_raw.get("origin_name", "Origin"),
            "destination_name": demo_raw.get("destination_name", "Destination"),
            "coordinates": resampled_coords,
            "distances_m": resampled_dists_m,
            "distances_km": [round(d / 1000.0, 3) for d in resampled_dists_m],
            "elevations_m": interp_elevations,
            "gradients_pct": gradients,
            "total_distance_km": round(resampled_dists_m[-1] / 1000.0, 2),
            "source_badge": "Source: Offline Demo Route",
            "from_cache": False,
            "is_offline_demo": True,
        }

    def fetch_route_data(
        self,
        origin_lon: float,
        origin_lat: float,
        dest_lon: float,
        dest_lat: float,
        origin_name: str = "",
        dest_name: str = "",
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """Fetch or retrieve cached route polyline and terrain elevation profile.

        Deduplicates concurrent identical requests.
        """
        # Validate coordinates
        dist_direct = math.hypot(dest_lon - origin_lon, dest_lat - origin_lat)
        if dist_direct < 0.0002:  # ~20 meters
            raise ValueError("Origin and destination are identical or too close (< 20m). Please select distinct locations.")

        cache_key = self._get_cache_key(origin_lon, origin_lat, dest_lon, dest_lat)

        # 1. Check disk cache
        if not force_refresh:
            cached = self._read_from_cache(cache_key)
            if cached:
                return cached

        # 2. Check in-flight deduplication
        with self._inflight_lock:
            if cache_key in self._inflight_requests:
                event = self._inflight_requests[cache_key]
                # Wait for other thread to finish
                wait_lock = True
            else:
                event = threading.Event()
                self._inflight_requests[cache_key] = event
                wait_lock = False

        if wait_lock:
            event.wait(timeout=30.0)
            with self._inflight_lock:
                if cache_key in self._inflight_results:
                    return self._inflight_results[cache_key]
            # If not in results, proceed to fetch directly

        # 3. Fetch from live API providers
        try:
            # Step A: OSRM driving route
            raw_route = self.provider.get_route(origin_lon, origin_lat, dest_lon, dest_lat)
            raw_coords = raw_route["coordinates"]

            # Step B: Resample to uniform spacing
            resampled_coords, resampled_dists_m = resample_polyline(raw_coords)

            # Step C: Batched elevation from Open-Meteo
            raw_elevations = self.provider.get_elevations(resampled_coords)

            # Step D: Smooth elevation profile & eliminate false cliffs
            smoothed_elev = smooth_elevations(raw_elevations, resampled_dists_m)
            gradients = compute_gradients(resampled_dists_m, smoothed_elev)

            route_dataset = {
                "origin_name": origin_name or f"{origin_lat:.4f}, {origin_lon:.4f}",
                "destination_name": dest_name or f"{dest_lat:.4f}, {dest_lon:.4f}",
                "coordinates": resampled_coords,
                "distances_m": resampled_dists_m,
                "distances_km": [round(d / 1000.0, 3) for d in resampled_dists_m],
                "elevations_m": smoothed_elev,
                "gradients_pct": gradients,
                "total_distance_km": round(resampled_dists_m[-1] / 1000.0, 2),
                "source_badge": "Source: Live Real-World API",
                "from_cache": False,
                "is_offline_demo": False,
            }

            # Cache to disk
            self._write_to_cache(cache_key, route_dataset)

            with self._inflight_lock:
                self._inflight_results[cache_key] = route_dataset

            return route_dataset

        except Exception as e:
            logger.error("Live route fetching failed: %s; falling back to offline demo", e)
            # Offline demo fallback if internet is completely unreachable
            try:
                fallback = self.load_offline_demo_route("hilly")
                fallback["fallback_warning"] = f"Live real-world API unreachable ({str(e)}). Loaded pre-baked offline demo route."
                return fallback
            except Exception:
                raise e
        finally:
            with self._inflight_lock:
                if cache_key in self._inflight_requests:
                    self._inflight_requests[cache_key].set()
                    self._inflight_requests.pop(cache_key, None)

    def predict_route(
        self,
        origin_lon: float,
        origin_lat: float,
        dest_lon: float,
        dest_lat: float,
        origin_name: str = "",
        dest_name: str = "",
        preset_id: str = config.DEFAULT_PRESET_ID,
        initial_soc_pct: float = 90.0,
        cruise_speed_kmh: float | None = None,
        custom_mass_kg: float | None = None,
        custom_aux_kw: float | None = None,
        custom_battery_capacity_kwh: float | None = None,
        custom_regen_efficiency: float | None = None,
        is_demo: bool = False,
        demo_type: str = "hilly",
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """Complete end-to-end route resolution, terrain extraction, and EV physics prediction.

        Returns full payload ready for the web dashboard and Route Ahead Assistant.
        """
        # Load offline demo if explicitly requested
        if is_demo:
            route_data = self.load_offline_demo_route(demo_type)
        else:
            route_data = self.fetch_route_data(
                origin_lon=origin_lon,
                origin_lat=origin_lat,
                dest_lon=dest_lon,
                dest_lat=dest_lat,
                origin_name=origin_name,
                dest_name=dest_name,
                force_refresh=force_refresh,
            )

        # Run physics simulation on the route
        physics_result = run_physics_prediction(
            distances_m=route_data["distances_m"],
            elevations_m=route_data["elevations_m"],
            preset_id=preset_id,
            custom_mass_kg=custom_mass_kg,
            custom_speed_kmh=cruise_speed_kmh,
            custom_aux_kw=custom_aux_kw,
            custom_battery_capacity_kwh=custom_battery_capacity_kwh,
            custom_regen_efficiency=custom_regen_efficiency,
            initial_soc_pct=initial_soc_pct,
        )

        # Combine route metadata, geography, and physics into cohesive payload
        payload = {
            "meta": {
                "origin_name": route_data["origin_name"],
                "destination_name": route_data["destination_name"],
                "total_distance_km": route_data["total_distance_km"],
                "source_badge": route_data["source_badge"],
                "from_cache": route_data.get("from_cache", False),
                "is_offline_demo": route_data.get("is_offline_demo", False),
                "fallback_warning": route_data.get("fallback_warning"),
                "coordinates_count": len(route_data["coordinates"]),
            },
            "coordinates": route_data["coordinates"],
            "distances_km": route_data["distances_km"],
            "elevations_m": route_data["elevations_m"],
            "gradients_pct": route_data["gradients_pct"],
            "physics": physics_result,
        }

        return payload


# Global singleton instance for efficient reuse
route_engine = RouteEngine()
