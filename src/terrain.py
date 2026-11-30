"""TERA-PREDICT Terrain Analysis & Polyline Resampling Module.

Features:
- Accurate Haversine distance computation
- Uniform spatial resampling (50m, 100m, or adaptive) along road polylines
- Elevation profile smoothing and 'false cliff' outlier spike suppression
- Road slope and gradient calculations with zero-NaN guarantees
"""

from __future__ import annotations
import math
import numpy as np

import config

EARTH_RADIUS_M: float = 6371000.0


def haversine_distance_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Calculate the great-circle distance between two points on Earth in meters."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_M * c


def compute_cumulative_distances(coordinates: list[list[float]]) -> list[float]:
    """Compute cumulative distance array in meters from a sequence of [lon, lat] coordinates."""
    n = len(coordinates)
    if n == 0:
        return []
    if n == 1:
        return [0.0]

    distances = [0.0]
    total = 0.0
    for i in range(n - 1):
        d = haversine_distance_m(
            coordinates[i][0], coordinates[i][1],
            coordinates[i + 1][0], coordinates[i + 1][1],
        )
        total += d
        distances.append(total)

    return distances


def get_adaptive_interval_m(total_distance_m: float) -> float:
    """Determine optimal resampling interval based on route length.

    Keeps resolution high for short-to-medium routes (< 100 km) at 50-100m,
    while scaling smoothly for long highway routes (> 100 km) to prevent
    excessive API chunking.
    """
    if total_distance_m < 15000.0:
        return config.SHORT_ROUTE_INTERVAL_M  # 50m for routes < 15 km
    elif total_distance_m <= 100000.0:
        return config.DEFAULT_RESAMPLE_INTERVAL_M  # 100m for routes up to 100 km
    else:
        # For routes > 100 km, scale interval so points <= 300
        target_points = 250.0
        return max(150.0, total_distance_m / target_points)


def resample_polyline(
    coordinates: list[list[float]],
    target_interval_m: float | None = None,
    raw_distances_m: list[float] | None = None,
) -> tuple[list[list[float]], list[float]]:
    """Resample raw polyline coordinates to uniform spatial intervals.

    Parameters:
        coordinates: List of [lon, lat] coordinates
        target_interval_m: Desired uniform spacing in meters
        raw_distances_m: Optional pre-computed cumulative road distances (meters)

    Returns:
        (resampled_coordinates, resampled_cumulative_distances_m)
    """
    n = len(coordinates)
    if n < 2:
        return coordinates, [0.0] * n

    if raw_distances_m is not None and len(raw_distances_m) == n:
        raw_distances = raw_distances_m
    else:
        raw_distances = compute_cumulative_distances(coordinates)
    total_dist = raw_distances[-1]

    if total_dist <= 1.0:
        return coordinates, raw_distances

    interval = target_interval_m or get_adaptive_interval_m(total_dist)

    # Generate uniform distance milestones from 0 to total_dist
    num_intervals = max(1, int(math.ceil(total_dist / interval)))
    target_dists = [i * interval for i in range(num_intervals)]
    if target_dists[-1] < total_dist:
        target_dists.append(total_dist)

    resampled_coords: list[list[float]] = []
    resampled_dists: list[float] = []

    raw_idx = 0
    num_raw = len(coordinates)

    for target_d in target_dists:
        # Advance raw_idx until raw_distances[raw_idx + 1] >= target_d
        while raw_idx < num_raw - 2 and raw_distances[raw_idx + 1] < target_d:
            raw_idx += 1

        d0 = raw_distances[raw_idx]
        d1 = raw_distances[raw_idx + 1]
        seg_len = d1 - d0

        if seg_len <= 0.001:
            ratio = 0.0
        else:
            ratio = max(0.0, min(1.0, (target_d - d0) / seg_len))

        # Linear coordinate interpolation
        lon0, lat0 = coordinates[raw_idx][0], coordinates[raw_idx][1]
        lon1, lat1 = coordinates[raw_idx + 1][0], coordinates[raw_idx + 1][1]

        interp_lon = lon0 + ratio * (lon1 - lon0)
        interp_lat = lat0 + ratio * (lat1 - lat0)

        resampled_coords.append([round(interp_lon, 6), round(interp_lat, 6)])
        resampled_dists.append(round(target_d, 1))

    # Ensure exact endpoints match raw inputs
    resampled_coords[0] = [round(coordinates[0][0], 6), round(coordinates[0][1], 6)]
    resampled_coords[-1] = [round(coordinates[-1][0], 6), round(coordinates[-1][1], 6)]
    resampled_dists[-1] = round(total_dist, 1)

    return resampled_coords, resampled_dists


def smooth_elevations(
    elevations: list[float],
    distances_m: list[float] | None = None,
    window_size: int = config.ELEVATION_SMOOTHING_WINDOW,
) -> list[float]:
    """Smooth digital elevation data, remove 'false cliff' spikes, and eliminate any NaNs.

    Uses outlier spike clamping followed by rolling moving-average smoothing.
    """
    n = len(elevations)
    if n <= 2:
        return [0.0 if (e is None or math.isnan(e)) else float(e) for e in elevations]

    # Step 1: Clean any NaNs or Nones
    cleaned = []
    for idx, e in enumerate(elevations):
        if e is None or math.isnan(e):
            cleaned.append(cleaned[-1] if cleaned else 0.0)
        else:
            cleaned.append(float(e))

    # Step 2: Suppress single-point spike outliers ("false cliffs")
    # A single point spiking > 25m or > 35% gradient above both adjacent neighbors is clamped
    de_spiked = list(cleaned)
    for i in range(1, n - 1):
        prev_h = de_spiked[i - 1]
        curr_h = de_spiked[i]
        next_h = de_spiked[i + 1]

        # Check if current point is an isolated spike (higher or lower than both neighbors)
        if distances_m and len(distances_m) == n:
            seg_dist = max(1.0, (distances_m[i + 1] - distances_m[i - 1]) / 2.0)
            max_realistic_delta = seg_dist * 0.35  # 35% max road grade
        else:
            max_realistic_delta = 30.0  # 30m threshold

        avg_neighbors = (prev_h + next_h) / 2.0
        if abs(curr_h - avg_neighbors) > max_realistic_delta:
            de_spiked[i] = avg_neighbors

    # Step 3: Rolling moving-average window
    half_w = window_size // 2
    smoothed = []

    for i in range(n):
        # Center the window around i
        w_start = max(0, i - half_w)
        w_end = min(n, i + half_w + 1)
        window = de_spiked[w_start:w_end]
        smoothed.append(round(float(np.mean(window)), 2))

    # Preserve exact start and end elevations to retain endpoint fidelity
    smoothed[0] = round(de_spiked[0], 2)
    smoothed[-1] = round(de_spiked[-1], 2)

    return smoothed


def compute_gradients(distances_m: list[float], elevations_m: list[float]) -> list[float]:
    """Compute road gradient percentage for each coordinate (point-aligned, length N).

    Point 0 is 0.0%, point i is gradient of segment i-1.
    """
    n = len(distances_m)
    if n < 2:
        return [0.0] * n

    gradients = [0.0]
    for i in range(n - 1):
        ds = distances_m[i + 1] - distances_m[i]
        dh = elevations_m[i + 1] - elevations_m[i]
        if ds < 1.0:
            grad = 0.0
        else:
            ratio = dh / ds
            grad = max(-40.0, min(40.0, ratio * 100.0))
        gradients.append(round(grad, 2))

    return gradients


def classify_terrain(grade_pct: float) -> str:
    """Classify road segment terrain dynamically based on road grade percentage:

    - Steep Climb: grade > +5.0%
    - Climb: +1.5% to +5.0%
    - Flat: -1.5% to +1.5%
    - Downhill: -5.0% to -1.5%
    - Steep Downhill: grade < -5.0%
    """
    if grade_pct > 5.0:
        return "Steep Climb"
    elif grade_pct >= 1.5:
        return "Climb"
    elif grade_pct >= -1.5:
        return "Flat"
    elif grade_pct >= -5.0:
        return "Downhill"
    else:
        return "Steep Downhill"


def get_terrain_color(terrain_class: str) -> str:
    """Return standard hex color code for terrain classification:

    - Green: Downhill / Regenerative Charging
    - Blue/Slate: Flat / Cruising
    - Orange: Moderate Climb / High Consumption
    - Red: Steep Climb / Peak Consumption
    """
    if terrain_class in ("Downhill", "Steep Downhill"):
        return "#00e676"  # Green
    elif terrain_class == "Flat":
        return "#38bdf8"  # Slate / Cyan / Blue
    elif terrain_class == "Climb":
        return "#f59e0b"  # Orange / Amber
    elif terrain_class == "Steep Climb":
        return "#ef4444"  # Red
    return "#38bdf8"

