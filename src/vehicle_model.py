"""TERA-PREDICT Vehicle Physics Engine.

Mathematically rigorous, standalone EV energy prediction model implementing:
- Rolling resistance force with slope angle correction
- Aerodynamic drag force
- Gravitational grade force (ascent and descent)
- Motor and drivetrain efficiency with peak power capping
- Auxiliary continuous electrical loads (HVAC, computing, lighting)
- Regenerative braking with efficiency scaling, peak power capping, and battery absorption limits
- Segment differencing using exact N - 1 segments from N coordinates
- Flat-road baseline comparison to quantify terrain impact
- Safe bounds enforcement (clamped SoC [0, 100]%, zero-length segment guards, speed clamps)
"""

from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any
import math
import numpy as np

import config
from config import EVPreset, EV_PRESETS, DEFAULT_PRESET_ID, GRAVITY_M_S2, AIR_DENSITY_KG_M3
from src.terrain import classify_terrain, get_terrain_color


@dataclass
class VehicleParams:
    """Dynamic vehicle physical and electrical parameters."""
    preset_id: str
    name: str
    mass_kg: float
    battery_capacity_kwh: float
    usable_battery_kwh: float
    cd: float
    frontal_area_m2: float
    cr: float
    drivetrain_efficiency: float
    regen_efficiency: float
    max_motor_power_kw: float
    max_regen_power_kw: float
    aux_power_kw: float
    cruise_speed_kmh: float

    @classmethod
    def from_preset(
        cls,
        preset_id: str = DEFAULT_PRESET_ID,
        custom_mass_kg: float | None = None,
        custom_speed_kmh: float | None = None,
        custom_aux_kw: float | None = None,
        custom_battery_capacity_kwh: float | None = None,
        custom_regen_efficiency: float | None = None,
    ) -> VehicleParams:
        """Create parameters from a known preset with optional custom overrides."""
        preset = EV_PRESETS.get(preset_id, EV_PRESETS[DEFAULT_PRESET_ID])

        battery_cap = float(custom_battery_capacity_kwh) if custom_battery_capacity_kwh is not None else preset.battery_capacity_kwh
        # Scale usable battery pack proportionately (e.g. 94% usable ratio)
        ratio_usable = preset.usable_battery_kwh / preset.battery_capacity_kwh if preset.battery_capacity_kwh > 0 else 0.94
        usable_cap = battery_cap * ratio_usable

        regen_eff = float(custom_regen_efficiency) if custom_regen_efficiency is not None else preset.regen_efficiency
        if regen_eff > 1.0:
            regen_eff = regen_eff / 100.0  # normalize from percentage (e.g. 65% -> 0.65)
        regen_eff = max(0.05, min(0.95, regen_eff))

        return cls(
            preset_id=preset.id,
            name=preset.name,
            mass_kg=float(custom_mass_kg) if custom_mass_kg is not None else preset.mass_kg,
            battery_capacity_kwh=battery_cap,
            usable_battery_kwh=usable_cap,
            cd=preset.cd,
            frontal_area_m2=preset.frontal_area_m2,
            cr=preset.cr,
            drivetrain_efficiency=preset.drivetrain_efficiency,
            regen_efficiency=regen_eff,
            max_motor_power_kw=preset.max_motor_power_kw,
            max_regen_power_kw=preset.max_regen_power_kw,
            aux_power_kw=float(custom_aux_kw) if custom_aux_kw is not None else preset.aux_power_kw,
            cruise_speed_kmh=float(custom_speed_kmh) if custom_speed_kmh is not None else preset.default_cruise_speed_kmh,
        )

    def to_dict(self) -> dict[str, Any]:
        """Convert vehicle parameters to dictionary."""
        return asdict(self)


@dataclass
class SegmentPhysics:
    """Calculated physics telemetry for a single N-1 segment."""
    segment_index: int
    distance_m: float
    elevation_change_m: float
    gradient_pct: float
    slope_angle_rad: float
    speed_kmh: float
    duration_s: float
    force_roll_n: float
    force_aero_n: float
    force_grade_n: float
    force_total_n: float
    wheel_power_kw: float
    battery_power_kw: float
    energy_kwh: float
    regen_kwh: float
    is_regenerating: bool


@dataclass
class SimulationResult:
    """Comprehensive output of an EV route simulation."""
    summary: dict[str, Any]
    coordinates_count: int
    segments_count: int
    distances_km: list[float]          # Length N
    elevations_m: list[float]          # Length N
    soc_pct: list[float]               # Length N (0 to N-1)
    flat_soc_pct: list[float]          # Length N (flat baseline)
    gradients_pct: list[float]         # Length N (point-aligned: point 0 is 0.0, point i is seg i-1)
    power_kw: list[float]              # Length N (point-aligned: point 0 is 0.0, point i is seg i-1)
    regen_kw: list[float]              # Length N (point-aligned)
    segment_details: list[dict[str, Any]] # Length N - 1

    def to_dict(self) -> dict[str, Any]:
        """Convert result to JSON-serializable dictionary."""
        return {
            "summary": self.summary,
            "coordinates_count": self.coordinates_count,
            "segments_count": self.segments_count,
            "distances_km": self.distances_km,
            "elevations_m": self.elevations_m,
            "soc_pct": self.soc_pct,
            "flat_soc_pct": self.flat_soc_pct,
            "gradients_pct": self.gradients_pct,
            "power_kw": self.power_kw,
            "regen_kw": self.regen_kw,
            "segment_details": self.segment_details,
        }


class EVPhysicsEngine:
    """Deterministic, high-accuracy EV tractive force and battery simulation engine."""

    def __init__(self, vehicle: VehicleParams):
        self.vehicle = vehicle

    @staticmethod
    def calculate_segment_forces(
        mass_kg: float,
        cd: float,
        frontal_area_m2: float,
        cr: float,
        speed_m_s: float,
        slope_angle_rad: float,
        air_density: float = AIR_DENSITY_KG_M3,
    ) -> tuple[float, float, float, float]:
        """Calculate the instantaneous resistance forces on the EV.

        Returns:
            (F_roll, F_aero, F_grade, F_total) in Newtons.
        """
        # Rolling resistance: F_roll = m * g * C_r * cos(theta)
        f_roll = mass_kg * GRAVITY_M_S2 * cr * math.cos(slope_angle_rad)

        # Aerodynamic drag: F_aero = 0.5 * rho * C_d * A * v^2
        f_aero = 0.5 * air_density * cd * frontal_area_m2 * (speed_m_s ** 2)

        # Gravitational grade force: F_grade = m * g * sin(theta)
        # Positive uphill (resisting motion), negative downhill (assisting motion)
        f_grade = mass_kg * GRAVITY_M_S2 * math.sin(slope_angle_rad)

        # Total tractive force at wheels
        f_total = f_roll + f_aero + f_grade
        return f_roll, f_aero, f_grade, f_total

    def compute_segment_power(
        self,
        f_total_n: float,
        speed_m_s: float,
    ) -> tuple[float, float, float, bool]:
        """Compute wheel power and resulting battery power (accounting for aux and regen).

        Returns:
            (wheel_power_kw, battery_power_kw, regen_power_kw, is_regenerating)
        """
        # Mechanical power required at wheels (W = N * m/s) -> kW
        p_wheel_kw = (f_total_n * speed_m_s) / 1000.0

        if p_wheel_kw >= 0.0:
            # Propulsion / Motoring: draw from battery through inverter & motor
            # Electrical power drawn from battery: P_elec = P_wheel / eta_drive
            p_motor_elec = p_wheel_kw / max(0.01, self.vehicle.drivetrain_efficiency)
            # Motor output is physically capped at maximum peak motor power
            p_motor_capped = min(p_motor_elec, self.vehicle.max_motor_power_kw)
            # Battery supplies motor + auxiliary load
            p_battery_kw = p_motor_capped + self.vehicle.aux_power_kw
            p_regen_kw = 0.0
            is_regen = False
        else:
            # Regenerative braking: wheels backdrive the motor
            # Available mechanical power from kinetic/gravitational descent
            p_avail_kw = abs(p_wheel_kw)
            # Recovered electrical power: P_regen = P_avail * eta_regen
            p_regen_raw = p_avail_kw * self.vehicle.regen_efficiency
            # Capped at maximum regenerative braking power acceptance
            p_regen_capped = min(p_regen_raw, self.vehicle.max_regen_power_kw)

            # Net battery power: negative means charging the battery
            # Aux load consumes power from the generated regen first
            p_battery_kw = self.vehicle.aux_power_kw - p_regen_capped
            p_regen_kw = p_regen_capped
            is_regen = p_regen_capped > 0.0

        return p_wheel_kw, p_battery_kw, p_regen_kw, is_regen

    def simulate(
        self,
        distances_m: list[float] | np.ndarray,
        elevations_m: list[float] | np.ndarray,
        initial_soc_pct: float = 90.0,
        speeds_kmh: list[float] | np.ndarray | None = None,
    ) -> SimulationResult:
        """Run complete route physics simulation across N coordinates and N-1 segments.

        Parameters:
            distances_m: Cumulative distance from start in meters (length N, strictly non-decreasing)
            elevations_m: Altitude in meters at each point (length N)
            initial_soc_pct: Battery State of Charge at coordinate 0 (0.0 to 100.0)
            speeds_kmh: Optional per-segment or per-point speed limits in km/h.
                        If None, uses vehicle's default cruise speed.

        Returns:
            SimulationResult containing summary, point-aligned arrays (N), and segment telemetry (N-1).
        """
        dist_arr = np.asarray(distances_m, dtype=np.float64)
        elev_arr = np.asarray(elevations_m, dtype=np.float64)

        n_points = len(dist_arr)
        if n_points < 2:
            raise ValueError(f"Simulation requires at least 2 coordinates, got {n_points}")
        if len(elev_arr) != n_points:
            raise ValueError(f"Coordinates and elevations length mismatch: {n_points} vs {len(elev_arr)}")

        n_segments = n_points - 1
        initial_soc = float(np.clip(initial_soc_pct, 0.0, 100.0))

        # Prepare speed array for segments (length N - 1)
        if speeds_kmh is None:
            seg_speeds_kmh = np.full(n_segments, self.vehicle.cruise_speed_kmh, dtype=np.float64)
        else:
            speeds_arr = np.asarray(speeds_kmh, dtype=np.float64)
            if len(speeds_arr) == n_segments:
                seg_speeds_kmh = speeds_arr
            elif len(speeds_arr) == n_points:
                seg_speeds_kmh = speeds_arr[:-1]
            else:
                seg_speeds_kmh = np.full(n_segments, self.vehicle.cruise_speed_kmh, dtype=np.float64)

        # Clamp speeds safely between 5 km/h and 160 km/h
        seg_speeds_kmh = np.clip(seg_speeds_kmh, 5.0, 160.0)
        seg_speeds_m_s = seg_speeds_kmh / 3.6

        # Storage for segment calculations (N - 1)
        segment_details: list[dict[str, Any]] = []

        # Point-aligned arrays (length N)
        soc_series = [initial_soc]
        flat_soc_series = [initial_soc]
        gradients_point = [0.0]
        power_point = [0.0]
        regen_point = [0.0]

        current_soc = initial_soc
        current_flat_soc = initial_soc

        total_ascent_m = 0.0
        total_descent_m = 0.0
        total_energy_kwh = 0.0
        total_flat_energy_kwh = 0.0
        total_regen_kwh = 0.0
        total_duration_s = 0.0

        for i in range(n_segments):
            delta_s = float(dist_arr[i + 1] - dist_arr[i])
            delta_h = float(elev_arr[i + 1] - elev_arr[i])
            v_ms = float(seg_speeds_m_s[i])
            v_kmh = float(seg_speeds_kmh[i])

            # Track ascent / descent
            if delta_h > 0:
                total_ascent_m += delta_h
            else:
                total_descent_m += abs(delta_h)

            # Guard against sub-meter / zero-length segments
            if delta_s < 1.0:
                # Virtually stationary or zero distance: only auxiliary consumption
                duration_s = 0.0
                slope_rad = 0.0
                grad_pct = 0.0
                f_roll, f_aero, f_grade, f_total = 0.0, 0.0, 0.0, 0.0
                p_wheel_kw = 0.0
                p_batt_kw = self.vehicle.aux_power_kw
                p_regen_kw = 0.0
                is_regen = False
                seg_energy_kwh = 0.0
                seg_flat_energy_kwh = 0.0
                seg_regen_kwh = 0.0
            else:
                duration_s = delta_s / v_ms
                total_duration_s += duration_s

                # Compute slope and angle
                # Physically clamp road slope to +/- 40% to prevent single-coordinate noise spikes
                slope_ratio = delta_h / delta_s
                slope_ratio_clamped = max(-0.40, min(0.40, slope_ratio))
                slope_rad = math.atan(slope_ratio_clamped)
                grad_pct = slope_ratio_clamped * 100.0

                # Actual terrain physics
                f_roll, f_aero, f_grade, f_total = self.calculate_segment_forces(
                    mass_kg=self.vehicle.mass_kg,
                    cd=self.vehicle.cd,
                    frontal_area_m2=self.vehicle.frontal_area_m2,
                    cr=self.vehicle.cr,
                    speed_m_s=v_ms,
                    slope_angle_rad=slope_rad,
                )

                p_wheel_kw, p_batt_kw, p_regen_kw, is_regen = self.compute_segment_power(
                    f_total_n=f_total,
                    speed_m_s=v_ms,
                )

                # Segment energy: kWh = kW * (seconds / 3600)
                hours = duration_s / 3600.0
                seg_energy_kwh = p_batt_kw * hours
                seg_regen_kwh = p_regen_kw * hours

                # Baseline flat road physics (theta = 0)
                f_roll_flat, f_aero_flat, _, f_total_flat = self.calculate_segment_forces(
                    mass_kg=self.vehicle.mass_kg,
                    cd=self.vehicle.cd,
                    frontal_area_m2=self.vehicle.frontal_area_m2,
                    cr=self.vehicle.cr,
                    speed_m_s=v_ms,
                    slope_angle_rad=0.0,
                )
                _, p_batt_flat_kw, _, _ = self.compute_segment_power(
                    f_total_n=f_total_flat,
                    speed_m_s=v_ms,
                )
                seg_flat_energy_kwh = p_batt_flat_kw * hours

            # Accumulate totals
            total_energy_kwh += seg_energy_kwh
            total_flat_energy_kwh += seg_flat_energy_kwh
            total_regen_kwh += seg_regen_kwh

            # Update battery SoC for Terrain-Aware path
            # Delta SoC = (delta_energy_kwh / usable_battery_kwh) * 100
            delta_soc = (seg_energy_kwh / self.vehicle.usable_battery_kwh) * 100.0
            current_soc = current_soc - delta_soc

            # If current_soc > 100.0, battery is saturated and cannot absorb more regen
            # If current_soc < 0.0, battery is depleted
            current_soc = max(0.0, min(100.0, current_soc))
            soc_series.append(round(current_soc, 2))

            # Update battery SoC for Flat baseline path
            delta_flat_soc = (seg_flat_energy_kwh / self.vehicle.usable_battery_kwh) * 100.0
            current_flat_soc = current_flat_soc - delta_flat_soc
            current_flat_soc = max(0.0, min(100.0, current_flat_soc))
            flat_soc_series.append(round(current_flat_soc, 2))

            # Point-aligned tracking
            gradients_point.append(round(grad_pct, 2))
            power_point.append(round(p_batt_kw, 2))
            regen_point.append(round(p_regen_kw, 2))

            # Store segment record (N - 1)
            t_class = classify_terrain(grad_pct)
            t_color = get_terrain_color(t_class)
            inv_status = "CHARGING / REGENERATING" if is_regen else "CONSUMING / DISCHARGING"
            seg_wh = round(seg_energy_kwh * 1000.0, 2)
            seg_r_wh = round(seg_regen_kwh * 1000.0, 2)

            segment_details.append({
                "segment_index": i,
                "start_distance_m": round(float(dist_arr[i]), 1),
                "end_distance_m": round(float(dist_arr[i + 1]), 1),
                "distance_m": round(delta_s, 1),
                "elevation_change_m": round(delta_h, 2),
                "gradient_pct": round(grad_pct, 2),
                "slope_angle_deg": round(math.degrees(slope_rad), 2),
                "terrain_classification": t_class,
                "terrain_color": t_color,
                "inverter_status": inv_status,
                "speed_kmh": round(v_kmh, 1),
                "duration_s": round(duration_s, 1),
                "force_roll_n": round(f_roll, 1),
                "force_aero_n": round(f_aero, 1),
                "force_grade_n": round(f_grade, 1),
                "force_total_n": round(f_total, 1),
                "wheel_power_kw": round(p_wheel_kw, 2),
                "battery_power_kw": round(p_batt_kw, 2),
                "battery_power_w": round(p_batt_kw * 1000.0, 1),
                "regen_power_kw": round(p_regen_kw, 2),
                "energy_kwh": round(seg_energy_kwh, 4),
                "energy_wh": seg_wh,
                "regen_kwh": round(seg_regen_kwh, 4),
                "regen_wh": seg_r_wh,
                "net_energy_wh": seg_wh,
                "cumulative_energy_kwh": round(total_energy_kwh, 4),
                "cumulative_energy_wh": round(total_energy_kwh * 1000.0, 1),
                "cumulative_regen_kwh": round(total_regen_kwh, 4),
                "cumulative_regen_wh": round(total_regen_kwh * 1000.0, 1),
                "is_regenerating": is_regen,
                "end_soc_pct": round(current_soc, 2),
            })

        # Calculate high-level summary metrics
        total_dist_km = float(dist_arr[-1] - dist_arr[0]) / 1000.0
        terrain_delta_kwh = total_energy_kwh - total_flat_energy_kwh
        terrain_delta_pct = (
            (terrain_delta_kwh / max(0.001, total_flat_energy_kwh)) * 100.0
            if total_flat_energy_kwh > 0
            else 0.0
        )

        all_gradients = [s["gradient_pct"] for s in segment_details]
        all_powers = [s["battery_power_kw"] for s in segment_details]
        all_regens = [s["regen_power_kw"] for s in segment_details]

        max_grade = max(all_gradients) if all_gradients else 0.0
        min_grade = min(all_gradients) if all_gradients else 0.0
        avg_grade = float(np.mean(all_gradients)) if all_gradients else 0.0

        peak_power = max(all_powers) if all_powers else 0.0
        avg_power = float(np.mean(all_powers)) if all_powers else 0.0
        peak_regen = max(all_regens) if all_regens else 0.0

        consumption_wh_km = (
            (total_energy_kwh * 1000.0) / max(0.001, total_dist_km)
            if total_dist_km > 0
            else 0.0
        )

        # Terrain zone breakdown
        zones_summary = {
            "Steep Climb": {"count": 0, "distance_m": 0.0},
            "Climb": {"count": 0, "distance_m": 0.0},
            "Flat": {"count": 0, "distance_m": 0.0},
            "Downhill": {"count": 0, "distance_m": 0.0},
            "Steep Downhill": {"count": 0, "distance_m": 0.0},
        }
        total_motoring_kwh = 0.0
        for seg in segment_details:
            t_name = seg.get("terrain_classification", "Flat")
            if t_name in zones_summary:
                zones_summary[t_name]["count"] += 1
                zones_summary[t_name]["distance_m"] += seg.get("distance_m", 0.0)
            if seg.get("energy_kwh", 0.0) > 0:
                total_motoring_kwh += seg.get("energy_kwh", 0.0)

        summary = {
            "vehicle": self.vehicle.to_dict(),
            "total_distance_km": round(total_dist_km, 2),
            "total_duration_minutes": round(total_duration_s / 60.0, 1),
            "total_ascent_m": round(total_ascent_m, 1),
            "total_descent_m": round(total_descent_m, 1),
            "max_gradient_pct": round(max_grade, 2),
            "min_gradient_pct": round(min_grade, 2),
            "avg_gradient_pct": round(avg_grade, 2),
            "terrain_energy_kwh": round(total_energy_kwh, 3),
            "terrain_energy_wh": round(total_energy_kwh * 1000.0, 1),
            "flat_energy_kwh": round(total_flat_energy_kwh, 3),
            "flat_energy_wh": round(total_flat_energy_kwh * 1000.0, 1),
            "terrain_delta_kwh": round(terrain_delta_kwh, 3),
            "terrain_delta_wh": round(terrain_delta_kwh * 1000.0, 1),
            "terrain_delta_pct": round(terrain_delta_pct, 1),
            "total_regen_kwh": round(total_regen_kwh, 3),
            "total_regen_wh": round(total_regen_kwh * 1000.0, 1),
            "total_consumed_kwh": round(total_motoring_kwh, 3),
            "total_consumed_wh": round(total_motoring_kwh * 1000.0, 1),
            "net_energy_kwh": round(total_energy_kwh, 3),
            "net_energy_wh": round(total_energy_kwh * 1000.0, 1),
            "start_soc_pct": round(initial_soc, 1),
            "arrival_soc_pct": round(current_soc, 1),
            "flat_arrival_soc_pct": round(current_flat_soc, 1),
            "min_soc_pct": round(min(soc_series), 1),
            "consumption_wh_per_km": round(consumption_wh_km, 1),
            "peak_power_kw": round(peak_power, 2),
            "avg_power_kw": round(avg_power, 2),
            "peak_regen_kw": round(peak_regen, 2),
            "zones_summary": zones_summary,
        }

        # Convert distances to km (length N)
        distances_km = [round(float(d) / 1000.0, 3) for d in dist_arr]
        elevations_m_list = [round(float(h), 1) for h in elev_arr]

        return SimulationResult(
            summary=summary,
            coordinates_count=n_points,
            segments_count=n_segments,
            distances_km=distances_km,
            elevations_m=elevations_m_list,
            soc_pct=soc_series,
            flat_soc_pct=flat_soc_series,
            gradients_pct=gradients_point,
            power_kw=power_point,
            regen_kw=regen_point,
            segment_details=segment_details,
        )


def run_physics_prediction(
    distances_m: list[float] | np.ndarray,
    elevations_m: list[float] | np.ndarray,
    preset_id: str = DEFAULT_PRESET_ID,
    custom_mass_kg: float | None = None,
    custom_speed_kmh: float | None = None,
    custom_aux_kw: float | None = None,
    custom_battery_capacity_kwh: float | None = None,
    custom_regen_efficiency: float | None = None,
    initial_soc_pct: float = 90.0,
) -> dict[str, Any]:
    """Convenience helper to run a complete prediction from parameters and arrays.

    Returns:
        JSON-ready dictionary output.
    """
    params = VehicleParams.from_preset(
        preset_id=preset_id,
        custom_mass_kg=custom_mass_kg,
        custom_speed_kmh=custom_speed_kmh,
        custom_aux_kw=custom_aux_kw,
        custom_battery_capacity_kwh=custom_battery_capacity_kwh,
        custom_regen_efficiency=custom_regen_efficiency,
    )
    engine = EVPhysicsEngine(params)
    result = engine.simulate(
        distances_m=distances_m,
        elevations_m=elevations_m,
        initial_soc_pct=initial_soc_pct,
    )
    return result.to_dict()
