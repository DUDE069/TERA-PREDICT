"""TERA-PREDICT Route Ahead Assistant & Predictive Lookahead Engine.

Provides:
1. Dynamic lookahead windows (Next 250m, Next 500m, Next 1km)
2. Elevation gain/loss, average/peak gradients, and motor capacity load %
3. Potential regenerative braking recovery estimation (kW and Wh)
4. Driver guidance advice cards
5. Route-level warnings (Low SoC <15%, Battery Depletion km, Steepest Climb Hotspots)
6. Coordinate snapping for real-time map vehicle positioning
"""

from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any
import math
import numpy as np


@dataclass
class LookaheadWindow:
    """Telemetry metrics and driver advice for a specific lookahead distance window."""
    window_name: str
    target_distance_m: float
    actual_distance_m: float
    start_distance_m: float
    end_distance_m: float
    net_elevation_change_m: float
    elevation_gain_m: float
    elevation_loss_m: float
    avg_gradient_pct: float
    peak_gradient_pct: float
    min_gradient_pct: float
    estimated_peak_power_kw: float
    motor_load_pct: float
    estimated_regen_power_kw: float
    estimated_regen_energy_wh: float
    terrain_type: str                   # 'steep_climb', 'moderate_climb', 'flat', 'descent', 'steep_descent'
    recommendation_title: str
    recommendation_text: str
    severity: str                       # 'info', 'caution', 'warning', 'positive'

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class RouteAheadAssistant:
    """Predictive terrain lookahead engine for Electric Vehicles."""

    @staticmethod
    def slice_lookahead(
        distances_m: list[float],
        elevations_m: list[float],
        power_kw: list[float],
        regen_kw: list[float],
        max_motor_power_kw: float,
        current_distance_m: float,
        window_size_m: float,
        window_name: str = "500m",
    ) -> LookaheadWindow:
        """Slice an exact window ahead of current_distance_m and compute predictive metrics."""
        total_route_m = distances_m[-1]
        start_d = max(0.0, min(current_distance_m, total_route_m))
        target_end_d = min(total_route_m, start_d + window_size_m)
        actual_d = target_end_d - start_d

        # Edge case: vehicle is at the very end of the route
        if actual_d <= 1.0:
            return LookaheadWindow(
                window_name=window_name,
                target_distance_m=window_size_m,
                actual_distance_m=0.0,
                start_distance_m=start_d,
                end_distance_m=total_route_m,
                net_elevation_change_m=0.0,
                elevation_gain_m=0.0,
                elevation_loss_m=0.0,
                avg_gradient_pct=0.0,
                peak_gradient_pct=0.0,
                min_gradient_pct=0.0,
                estimated_peak_power_kw=0.0,
                motor_load_pct=0.0,
                estimated_regen_power_kw=0.0,
                estimated_regen_energy_wh=0.0,
                terrain_type="destination",
                recommendation_title="Destination Reached",
                recommendation_text="You have arrived at your destination.",
                severity="info",
            )

        # Find points falling within [start_d, target_end_d]
        d_arr = np.asarray(distances_m)
        h_arr = np.asarray(elevations_m)
        p_arr = np.asarray(power_kw)
        r_arr = np.asarray(regen_kw)

        indices = np.where((d_arr >= start_d) & (d_arr <= target_end_d))[0]

        # Interpolate exact start and end elevations for sub-coordinate precision
        start_elev = float(np.interp(start_d, d_arr, h_arr))
        end_elev = float(np.interp(target_end_d, d_arr, h_arr))
        net_elev_change = round(end_elev - start_elev, 1)

        # Compute elevation gain, loss, and gradients across the slice
        if len(indices) >= 2:
            sub_elevs = h_arr[indices]
            elev_diffs = np.diff(sub_elevs)
            gain_m = float(np.sum(elev_diffs[elev_diffs > 0]))
            loss_m = float(np.abs(np.sum(elev_diffs[elev_diffs < 0])))
            sub_dists = d_arr[indices]
            dist_diffs = np.diff(sub_dists)

            with np.errstate(divide="ignore", invalid="ignore"):
                grads = np.where(dist_diffs > 0.1, (elev_diffs / dist_diffs) * 100.0, 0.0)
                grads = np.clip(grads, -40.0, 40.0)

            peak_grad = float(np.max(grads)) if len(grads) > 0 else 0.0
            min_grad = float(np.min(grads)) if len(grads) > 0 else 0.0
            peak_power = float(np.max(p_arr[indices])) if len(indices) > 0 else 0.0
            peak_regen = float(np.max(r_arr[indices])) if len(indices) > 0 else 0.0
        else:
            gain_m = max(0.0, net_elev_change)
            loss_m = max(0.0, -net_elev_change)
            overall_grad = (net_elev_change / max(1.0, actual_d)) * 100.0
            peak_grad = overall_grad
            min_grad = overall_grad
            peak_power = float(np.interp(start_d, d_arr, p_arr))
            peak_regen = float(np.interp(start_d, d_arr, r_arr))

        avg_gradient = (net_elev_change / max(1.0, actual_d)) * 100.0
        motor_load = min(100.0, (peak_power / max(1.0, max_motor_power_kw)) * 100.0)

        # Estimate recoverable Wh in this window: average regen power * hours
        # Approximate speed ~ 60 km/h -> duration (hours) = (actual_d / 1000) / 60
        window_duration_h = (actual_d / 1000.0) / 60.0
        regen_wh = peak_regen * 0.7 * window_duration_h * 1000.0

        # Classify terrain and synthesize driver recommendations
        if peak_grad >= 6.0 or avg_gradient >= 4.5:
            terrain_type = "steep_climb"
            title = f"Steep Climb Ahead (+{gain_m:.0f}m)"
            text = (
                f"Steep {peak_grad:.1f}% grade in {window_name}. High motor demand "
                f"(~{peak_power:.1f} kW, {motor_load:.0f}% capacity). Maintain smooth throttle to optimize efficiency."
            )
            severity = "warning"
        elif peak_grad >= 3.0 or avg_gradient >= 2.0:
            terrain_type = "moderate_climb"
            title = f"Moderate Climb Ahead (+{gain_m:.0f}m)"
            text = (
                f"Ascending {avg_gradient:.1f}% average grade. Motor demand ~{peak_power:.1f} kW "
                f"({motor_load:.0f}% capacity)."
            )
            severity = "caution"
        elif min_grad <= -5.0 or avg_gradient <= -4.0:
            terrain_type = "steep_descent"
            title = f"Steep Descent Ahead ({window_name})"
            text = (
                f"Steep {abs(min_grad):.1f}% downhill slope. Strong regenerative braking available "
                f"(~{peak_regen:.1f} kW recovery, ~{regen_wh:.0f} Wh). Ease off throttle to recharge."
            )
            severity = "positive"
        elif min_grad <= -2.0 or avg_gradient <= -1.5:
            terrain_type = "descent"
            title = f"Downhill Ahead ({window_name})"
            text = (
                f"Gentle descent ({avg_gradient:.1f}%). Moderate regenerative braking available "
                f"(~{peak_regen:.1f} kW recovery)."
            )
            severity = "positive"
        else:
            terrain_type = "flat"
            title = f"Level Road ({window_name})"
            text = f"Steady flat terrain ahead. Low motor power (~{peak_power:.1f} kW). Ideal for cruising."
            severity = "info"

        return LookaheadWindow(
            window_name=window_name,
            target_distance_m=window_size_m,
            actual_distance_m=round(actual_d, 1),
            start_distance_m=round(start_d, 1),
            end_distance_m=round(target_end_d, 1),
            net_elevation_change_m=round(net_elev_change, 1),
            elevation_gain_m=round(gain_m, 1),
            elevation_loss_m=round(loss_m, 1),
            avg_gradient_pct=round(avg_gradient, 1),
            peak_gradient_pct=round(peak_grad, 1),
            min_gradient_pct=round(min_grad, 1),
            estimated_peak_power_kw=round(peak_power, 1),
            motor_load_pct=round(motor_load, 1),
            estimated_regen_power_kw=round(peak_regen, 1),
            estimated_regen_energy_wh=round(max(0.0, regen_wh), 1),
            terrain_type=terrain_type,
            recommendation_title=title,
            recommendation_text=text,
            severity=severity,
        )

    @classmethod
    def analyze_route_warnings(
        cls,
        distances_km: list[float],
        elevations_m: list[float],
        gradients_pct: list[float],
        soc_pct: list[float],
    ) -> list[dict[str, Any]]:
        """Identify critical route-level warnings, battery depletion, and climb hotspots."""
        warnings: list[dict[str, Any]] = []

        # 1. Check for Battery Depletion (0% SoC)
        depleted_idx = next((i for i, s in enumerate(soc_pct) if s <= 0.0), None)
        if depleted_idx is not None and depleted_idx > 0:
            depleted_km = distances_km[depleted_idx]
            warnings.append({
                "type": "battery_depletion",
                "severity": "danger",
                "title": "CRITICAL: Battery Depletion Projected",
                "message": (
                    f"Vehicle battery will be completely exhausted at km {depleted_km:.1f}! "
                    f"Route cannot be completed on a single charge without fast charging."
                ),
                "location_km": round(depleted_km, 1),
            })
        elif soc_pct[-1] < 15.0:
            # 2. Low Arrival SoC (< 15%)
            low_idx = next((i for i, s in enumerate(soc_pct) if s < 15.0), len(soc_pct) - 1)
            warnings.append({
                "type": "low_charge",
                "severity": "warning",
                "title": "Low Battery Warning on Arrival",
                "message": (
                    f"Projected arrival State of Charge is only {soc_pct[-1]:.1f}% (< 15%). "
                    f"Charge drops below 15% at km {distances_km[low_idx]:.1f}."
                ),
                "location_km": round(distances_km[low_idx], 1),
            })

        # 3. Steepest Climb Hotspot
        if len(gradients_pct) > 1:
            max_grad = max(gradients_pct)
            if max_grad >= 5.0:
                hotspot_idx = gradients_pct.index(max_grad)
                hotspot_km = distances_km[hotspot_idx]
                hotspot_elev = elevations_m[hotspot_idx]
                warnings.append({
                    "type": "steepest_climb",
                    "severity": "caution",
                    "title": f"Steepest Climb Hotspot: {max_grad:.1f}% Grade",
                    "message": (
                        f"Maximum road grade of {max_grad:.1f}% occurs near km {hotspot_km:.1f} "
                        f"(Altitude: {hotspot_elev:.0f}m). Anticipate peak motor load."
                    ),
                    "location_km": round(hotspot_km, 1),
                })

        return warnings

    @classmethod
    def get_assistant_state(
        cls,
        route_payload: dict[str, Any],
        current_distance_m: float,
    ) -> dict[str, Any]:
        """Generate real-time Route Ahead Assistant state for the given vehicle position."""
        distances_km = route_payload["distances_km"]
        distances_m = [d * 1000.0 for d in distances_km]
        elevations_m = route_payload["elevations_m"]
        gradients_pct = route_payload["gradients_pct"]
        coords = route_payload["coordinates"]

        physics = route_payload["physics"]
        soc_pct = physics["soc_pct"]
        power_kw = physics["power_kw"]
        regen_kw = physics["regen_kw"]
        max_motor_power_kw = physics["summary"]["vehicle"]["max_motor_power_kw"]

        total_route_m = distances_m[-1]
        clamped_d_m = max(0.0, min(current_distance_m, total_route_m))

        d_arr = np.asarray(distances_m)

        # Interpolate current vehicle telemetry at exact distance
        curr_elev = float(np.interp(clamped_d_m, d_arr, elevations_m))
        curr_grad = float(np.interp(clamped_d_m, d_arr, gradients_pct))
        curr_soc = float(np.interp(clamped_d_m, d_arr, soc_pct))
        curr_power = float(np.interp(clamped_d_m, d_arr, power_kw))

        # Find closest coordinate for vehicle marker on Leaflet map
        idx = int(np.searchsorted(d_arr, clamped_d_m))
        idx = min(idx, len(coords) - 1)
        curr_coord = coords[idx]

        # Compute lookahead windows (250m, 500m, 1km)
        win_250m = cls.slice_lookahead(
            distances_m=distances_m,
            elevations_m=elevations_m,
            power_kw=power_kw,
            regen_kw=regen_kw,
            max_motor_power_kw=max_motor_power_kw,
            current_distance_m=clamped_d_m,
            window_size_m=250.0,
            window_name="250m",
        )
        win_500m = cls.slice_lookahead(
            distances_m=distances_m,
            elevations_m=elevations_m,
            power_kw=power_kw,
            regen_kw=regen_kw,
            max_motor_power_kw=max_motor_power_kw,
            current_distance_m=clamped_d_m,
            window_size_m=500.0,
            window_name="500m",
        )
        win_1km = cls.slice_lookahead(
            distances_m=distances_m,
            elevations_m=elevations_m,
            power_kw=power_kw,
            regen_kw=regen_kw,
            max_motor_power_kw=max_motor_power_kw,
            current_distance_m=clamped_d_m,
            window_size_m=1000.0,
            window_name="1 km",
        )

        # Primary guidance card is driven by the most imminent window (250m or 500m)
        primary_window = win_250m if win_250m.severity in ("warning", "positive") else win_500m

        # Route-level warnings
        route_warnings = cls.analyze_route_warnings(
            distances_km=distances_km,
            elevations_m=elevations_m,
            gradients_pct=gradients_pct,
            soc_pct=soc_pct,
        )

        progress_pct = (clamped_d_m / max(1.0, total_route_m)) * 100.0

        return {
            "current_position": {
                "distance_m": round(clamped_d_m, 1),
                "distance_km": round(clamped_d_m / 1000.0, 2),
                "progress_pct": round(progress_pct, 1),
                "elevation_m": round(curr_elev, 1),
                "gradient_pct": round(curr_grad, 1),
                "soc_pct": round(curr_soc, 1),
                "power_kw": round(curr_power, 1),
                "coordinate": curr_coord,
            },
            "windows": {
                "250m": win_250m.to_dict(),
                "500m": win_500m.to_dict(),
                "1km": win_1km.to_dict(),
            },
            "active_card": {
                "title": primary_window.recommendation_title,
                "text": primary_window.recommendation_text,
                "severity": primary_window.severity,
                "terrain_type": primary_window.terrain_type,
                "elevation_change_m": primary_window.net_elevation_change_m,
                "motor_load_pct": primary_window.motor_load_pct,
                "regen_energy_wh": primary_window.estimated_regen_energy_wh,
            },
            "route_warnings": route_warnings,
        }
