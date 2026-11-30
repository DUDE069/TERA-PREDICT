"""TERA-PREDICT Flask Application.

Lightweight, robust web server hosting the REST API and serving the interactive
Leaflet.js + Chart.js Route Ahead Assistant dashboard.
"""

from __future__ import annotations
import logging
import os
import sys
from pathlib import Path
import time
from typing import Any
from flask import Flask, render_template, request, jsonify, Response
from src.hardware_bridge import hardware_bridge

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import config
from config import EV_PRESETS, DEFAULT_PRESET_ID
from src.providers import get_data_provider, set_runtime_provider
from src.route_engine import route_engine
from src.recommendations import RouteAheadAssistant

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("tera_predict.app")

app = Flask(
    __name__,
    template_folder="templates",
    static_folder="static",
)
app.config["SECRET_KEY"] = config.SECRET_KEY


@app.route("/")
def index():
    """Render the main engineering telemetry dashboard."""
    hardware_bridge_enabled = config.HARDWARE_BRIDGE_ENABLED or request.args.get("hardware") in ("1", "true")
    return render_template(
        "index.html",
        presets=EV_PRESETS,
        default_preset_id=DEFAULT_PRESET_ID,
        provider_name=config.DATA_PROVIDER,
        google_maps_api_key=config.GOOGLE_MAPS_API_KEY,
        hardware_bridge_enabled=hardware_bridge_enabled,
    )


@app.route("/api/config", methods=["GET", "POST"])
def provider_config():
    """Get or update active data provider and Google Maps Platform API key at runtime."""
    if request.method == "POST":
        body = request.get_json(force=True, silent=True) or {}
        new_provider = body.get("provider", config.DATA_PROVIDER).strip().lower()
        new_google_key = body.get("google_api_key")
        
        set_runtime_provider(new_provider, new_google_key)
        print(f"[TERRA-PREDICT] [CONFIG-UPDATE] Provider switched to: {config.DATA_PROVIDER} (Google Key present: {bool(config.GOOGLE_MAPS_API_KEY)})", flush=True)
        return jsonify({
            "status": "success",
            "provider": config.DATA_PROVIDER,
            "has_google_key": bool(config.GOOGLE_MAPS_API_KEY),
            "google_api_key": config.GOOGLE_MAPS_API_KEY,
        })

    print(f"[TERRA-PREDICT] [CONFIG-READ] Current provider: {config.DATA_PROVIDER} (Google Key present: {bool(config.GOOGLE_MAPS_API_KEY)})", flush=True)
    return jsonify({
        "provider": config.DATA_PROVIDER,
        "has_google_key": bool(config.GOOGLE_MAPS_API_KEY),
        "google_api_key": config.GOOGLE_MAPS_API_KEY,
    })


@app.route("/api/reverse-geocode", methods=["GET"])
def reverse_geocode_location():
    """Resolve latitude and longitude to nearest address for GPS quick-fill."""
    try:
        lat = float(request.args.get("lat", 0.0))
        lon = float(request.args.get("lon", 0.0))
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid or missing lat/lon parameters"}), 400

    try:
        provider = get_data_provider()
        res = provider.reverse_geocode(lat, lon)
        print(f"[TERRA-PREDICT] [REVERSE-GEOCODE] ({lat:.5f}, {lon:.5f}) -> '{res.get('display_name')}'", flush=True)
        return jsonify(res)
    except Exception as e:
        logger.error("Reverse geocode error for %f,%f: %s", lat, lon, e)
        print(f"[TERRA-PREDICT] [REVERSE-GEOCODE-ERROR] ({lat:.5f}, {lon:.5f}): {e}", flush=True)
        return jsonify({
            "name": f"{lat:.4f}, {lon:.4f}",
            "display_name": f"Location ({lat:.4f}, {lon:.4f})",
            "lat": lat,
            "lon": lon,
        })


@app.route("/api/health", methods=["GET"])
def health_check():
    """Health status and configuration diagnostics."""
    return jsonify({
        "status": "healthy",
        "app": "TERA-PREDICT",
        "version": "1.0.0",
        "provider": config.DATA_PROVIDER,
        "cache_enabled": config.CACHE_ENABLED,
        "hardware_bridge_enabled": config.HARDWARE_BRIDGE_ENABLED,
    })


@app.route("/api/vehicle-presets", methods=["GET"])
def get_presets():
    """Return all selectable EV vehicle specifications."""
    presets_data = [
        {
            "id": p.id,
            "name": p.name,
            "description": p.description,
            "mass_kg": p.mass_kg,
            "battery_capacity_kwh": p.battery_capacity_kwh,
            "usable_battery_kwh": p.usable_battery_kwh,
            "cd": p.cd,
            "frontal_area_m2": p.frontal_area_m2,
            "cr": p.cr,
            "drivetrain_efficiency": p.drivetrain_efficiency,
            "regen_efficiency": p.regen_efficiency,
            "max_motor_power_kw": p.max_motor_power_kw,
            "max_regen_power_kw": p.max_regen_power_kw,
            "aux_power_kw": p.aux_power_kw,
            "default_cruise_speed_kmh": p.default_cruise_speed_kmh,
        }
        for p in EV_PRESETS.values()
    ]
    return jsonify({
        "default_preset_id": DEFAULT_PRESET_ID,
        "presets": presets_data,
    })


@app.route("/api/geocode", methods=["GET"])
def geocode_places():
    """Search geographical locations via configured geocoding provider."""
    query = request.args.get("q", "").strip()
    limit = int(request.args.get("limit", "5"))

    if not query or len(query) < 2:
        return jsonify([])

    try:
        provider = get_data_provider()
        results = provider.geocode(query, limit=limit)
        print(f"[TERRA-PREDICT] [GEOCODE] Query='{query}' -> Found {len(results)} matches via {provider.__class__.__name__}", flush=True)
        return jsonify(results)
    except Exception as e:
        logger.error("Geocoding error for '%s': %s", query, e)
        print(f"[TERRA-PREDICT] [GEOCODE-ERROR] Query='{query}': {e}", flush=True)
        return jsonify({"error": f"Place search failed: {str(e)}"}), 500


@app.route("/api/demo-routes", methods=["GET"])
def list_demo_routes():
    """List available pre-baked real-world offline demo routes."""
    return jsonify({
        "routes": [
            {
                "id": "hilly",
                "name": "Guwahati to Shillong Mountain Corridor (NH6)",
                "description": "Steep mountainous climb: 55m to 1525m (+1580m ascent, 95 km)",
                "type": "hilly",
                "default_origin": "Guwahati, Assam",
                "default_destination": "Shillong, Meghalaya",
            },
            {
                "id": "flat",
                "name": "Guwahati Urban Corridor (Dispur to Airport)",
                "description": "Flat river valley urban transit route: 50m to 52m (28 km)",
                "type": "flat",
                "default_origin": "Dispur, Guwahati",
                "default_destination": "LGBI Airport, Guwahati",
            },
        ]
    })


@app.route("/api/predict", methods=["POST"])
def predict_route_energy():
    """Orchestrate geocoding, route fetching, terrain elevation smoothing, and EV physics."""
    body = request.get_json(force=True, silent=True) or {}

    is_demo = body.get("is_demo", False)
    demo_type = body.get("demo_type", "hilly")
    preset_id = body.get("preset_id", DEFAULT_PRESET_ID)

    try:
        initial_soc = float(body.get("initial_soc_pct", 90.0))
        initial_soc = max(0.0, min(100.0, initial_soc))
    except (ValueError, TypeError):
        initial_soc = 90.0

    cruise_speed = body.get("cruise_speed_kmh")
    if cruise_speed is not None:
        try:
            cruise_speed = float(cruise_speed)
        except (ValueError, TypeError):
            cruise_speed = None

    custom_mass = body.get("custom_mass_kg")
    if custom_mass is not None:
        try:
            custom_mass = float(custom_mass)
        except (ValueError, TypeError):
            custom_mass = None

    custom_aux = body.get("custom_aux_kw")
    if custom_aux is not None:
        try:
            custom_aux = float(custom_aux)
        except (ValueError, TypeError):
            custom_aux = None

    custom_battery = body.get("custom_battery_capacity_kwh")
    if custom_battery is not None:
        try:
            custom_battery = float(custom_battery)
        except (ValueError, TypeError):
            custom_battery = None

    custom_regen = body.get("custom_regen_efficiency")
    if custom_regen is not None:
        try:
            custom_regen = float(custom_regen)
        except (ValueError, TypeError):
            custom_regen = None

    force_refresh = bool(body.get("force_refresh", False))

    if is_demo:
        # Load offline sample route
        try:
            prediction = route_engine.predict_route(
                origin_lon=91.7362,
                origin_lat=26.1445,
                dest_lon=91.8933,
                dest_lat=25.5788,
                is_demo=True,
                demo_type=demo_type,
                preset_id=preset_id,
                initial_soc_pct=initial_soc,
                cruise_speed_kmh=cruise_speed,
                custom_mass_kg=custom_mass,
                custom_aux_kw=custom_aux,
                custom_battery_capacity_kwh=custom_battery,
                custom_regen_efficiency=custom_regen,
            )
            return jsonify(prediction)
        except Exception as e:
            logger.error("Error loading offline demo route: %s", e)
            return jsonify({"error": f"Failed to load demo route: {str(e)}"}), 500

    # Live or cached real-world route
    try:
        origin_lon = float(body["origin_lon"])
        origin_lat = float(body["origin_lat"])
        dest_lon = float(body["dest_lon"])
        dest_lat = float(body["dest_lat"])
    except (KeyError, ValueError, TypeError) as e:
        return jsonify({
            "error": "Missing or invalid coordinates. Please provide origin_lon, origin_lat, dest_lon, dest_lat."
        }), 400

    origin_name = body.get("origin_name", "")
    dest_name = body.get("dest_name", "")

    t0 = time.time()
    print(f"[TERRA-PREDICT] [PREDICT-REQUEST] Origin: '{origin_name}' ({origin_lat:.4f},{origin_lon:.4f}) ➔ Dest: '{dest_name}' ({dest_lat:.4f},{dest_lon:.4f}) | Preset: {preset_id}", flush=True)

    try:
        prediction = route_engine.predict_route(
            origin_lon=origin_lon,
            origin_lat=origin_lat,
            dest_lon=dest_lon,
            dest_lat=dest_lat,
            origin_name=origin_name,
            dest_name=dest_name,
            preset_id=preset_id,
            initial_soc_pct=initial_soc,
            cruise_speed_kmh=cruise_speed,
            custom_mass_kg=custom_mass,
            custom_aux_kw=custom_aux,
            custom_battery_capacity_kwh=custom_battery,
            custom_regen_efficiency=custom_regen,
            force_refresh=force_refresh,
        )
        dt = time.time() - t0
        meta = prediction.get("meta", {})
        phys_sum = prediction.get("physics", {}).get("summary", {})
        print(
            f"[TERRA-PREDICT] [PREDICT-SUCCESS] Elapsed: {dt:.2f}s | "
            f"Distance: {meta.get('total_distance_km')} km | "
            f"Waypoints: {len(prediction.get('elevations_m', []))} | "
            f"Energy: {phys_sum.get('terrain_energy_kwh')} kWh | "
            f"Regen: {phys_sum.get('total_regen_kwh')} kWh | "
            f"Arrival SoC: {phys_sum.get('arrival_soc_pct')}%",
            flush=True,
        )
        return jsonify(prediction)
    except ValueError as ve:
        # User validation error (e.g. identical origin and destination)
        print(f"[TERRA-PREDICT] [PREDICT-VALIDATION-ERROR] {ve}", flush=True)
        return jsonify({"error": str(ve)}), 400
    except Exception as e:
        logger.error("Route prediction failed: %s", e)
        print(f"[TERRA-PREDICT] [PREDICT-ERROR] {e}", flush=True)
        return jsonify({
            "error": f"Route prediction failed: {str(e)}. Try loading an offline demo route or selecting nearby roads."
        }), 502


@app.route("/api/assistant", methods=["POST"])
def get_assistant_telemetry():
    """Compute real-time Route Ahead Assistant state for a specific distance milestone."""
    body = request.get_json(force=True, silent=True) or {}
    route_payload = body.get("route_payload")
    current_distance_m = float(body.get("current_distance_m", 0.0))

    if not route_payload or "physics" not in route_payload:
        return jsonify({"error": "Missing valid route_payload in request body"}), 400

    try:
        assistant_state = RouteAheadAssistant.get_assistant_state(route_payload, current_distance_m)
        return jsonify(assistant_state)
    except Exception as e:
        logger.error("Assistant telemetry error: %s", e)
        return jsonify({"error": f"Assistant calculation error: {str(e)}"}), 500


# ====================================================================
# Hardware Model Bridge Plugin Endpoints (Phase 5)
# ====================================================================

@app.route("/api/hardware/telemetry", methods=["POST"])
def post_hardware_telemetry():
    """Ingest live telemetry from physical IoT / RC scale EV model via Wi-Fi HTTP push."""
    data = request.get_json(force=True, silent=True) or {}
    try:
        packet = hardware_bridge.ingest_packet(data)
        return jsonify({"status": "received", "packet": packet})
    except Exception as e:
        logger.error("Hardware telemetry ingestion error: %s", e)
        return jsonify({"error": f"Ingestion error: {str(e)}"}), 400


@app.route("/api/hardware/status", methods=["GET"])
def get_hardware_status():
    """Poll live physical model connection status, telemetry readings, and watchdog health."""
    status = hardware_bridge.get_status()
    return jsonify(status)


@app.route("/api/hardware/record", methods=["POST"])
def control_hardware_recording():
    """Toggle in-memory session recording for CSV export."""
    data = request.get_json(force=True, silent=True) or {}
    action = data.get("action", "start")
    if action == "start":
        hardware_bridge.start_recording()
        return jsonify({"status": "recording_started"})
    else:
        hardware_bridge.stop_recording()
        return jsonify({"status": "recording_stopped"})


@app.route("/api/hardware/export-csv", methods=["GET"])
def export_hardware_csv():
    """Download recorded telemetry session as a CSV file."""
    csv_data = hardware_bridge.export_csv()
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment;filename=tera_predict_telemetry.csv"},
    )


if __name__ == "__main__":
    port = config.PORT
    debug = config.DEBUG
    print(f"====================================================================")
    print(f"      TERA-PREDICT — Route Ahead Assistant Server Online")
    print(f"      Access UI at: http://localhost:{port}")
    print(f"      Default Data Provider: {config.DATA_PROVIDER}")
    print(f"====================================================================")
    app.run(host="0.0.0.0", port=port, debug=debug)
