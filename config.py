"""TERA-PREDICT Configuration Module.

Central configuration for physics constants, EV vehicle presets,
data providers, disk caching, and hardware telemetry bridge.
"""

from dataclasses import dataclass
import os
from pathlib import Path
from dotenv import load_dotenv

# Base paths
BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "cache"
SAMPLE_ROUTES_DIR = BASE_DIR / "data" / "sample_routes"

# Ensure directories exist
CACHE_DIR.mkdir(parents=True, exist_ok=True)
SAMPLE_ROUTES_DIR.mkdir(parents=True, exist_ok=True)

# Load environment variables
load_dotenv(BASE_DIR / ".env")

# Server settings
PORT = int(os.getenv("PORT", "5000"))
DEBUG = os.getenv("DEBUG", "False").lower() in ("true", "1", "t")
SECRET_KEY = os.getenv("SECRET_KEY", "tera-predict-default-dev-secret-key")

# Physical constants
GRAVITY_M_S2: float = 9.80665      # Standard acceleration due to gravity (m/s^2)
AIR_DENSITY_KG_M3: float = 1.225   # Standard dry air density at sea level 15°C (kg/m^3)


@dataclass(frozen=True)
class EVPreset:
    """Pre-configured Electric Vehicle parameters."""
    id: str
    name: str
    description: str
    mass_kg: float                  # Vehicle curb mass + standard driver weight (kg)
    battery_capacity_kwh: float     # Nominal total battery pack capacity (kWh)
    usable_battery_kwh: float       # Usable battery capacity (kWh)
    cd: float                       # Aerodynamic drag coefficient
    frontal_area_m2: float          # Projected frontal area (m^2)
    cr: float                       # Rolling resistance coefficient
    drivetrain_efficiency: float    # Motor + inverter + gearbox propulsion efficiency (0-1)
    regen_efficiency: float         # Kinetic/potential to battery regeneration efficiency (0-1)
    max_motor_power_kw: float       # Peak tractive motor power (kW)
    max_regen_power_kw: float       # Maximum allowable regenerative braking power (kW)
    aux_power_kw: float             # Constant auxiliary electrical load for HVAC/infotainment (kW)
    default_cruise_speed_kmh: float # Default cruising speed for calculations (km/h)


EV_PRESETS: dict[str, EVPreset] = {
    "compact_city": EVPreset(
        id="compact_city",
        name="Compact City EV",
        description="Lightweight city commuter (e.g., Tata Tiago.ev)",
        mass_kg=1225.0,
        battery_capacity_kwh=24.0,
        usable_battery_kwh=22.0,
        cd=0.33,
        frontal_area_m2=2.10,
        cr=0.012,
        drivetrain_efficiency=0.88,
        regen_efficiency=0.60,
        max_motor_power_kw=55.0,
        max_regen_power_kw=25.0,
        aux_power_kw=0.8,
        default_cruise_speed_kmh=60.0,
    ),
    "midsize_suv": EVPreset(
        id="midsize_suv",
        name="Mid-size EV SUV",
        description="All-rounder family SUV (e.g., Tata Nexon.ev)",
        mass_kg=1475.0,
        battery_capacity_kwh=40.5,
        usable_battery_kwh=38.0,
        cd=0.34,
        frontal_area_m2=2.45,
        cr=0.013,
        drivetrain_efficiency=0.90,
        regen_efficiency=0.65,
        max_motor_power_kw=105.0,
        max_regen_power_kw=35.0,
        aux_power_kw=1.0,
        default_cruise_speed_kmh=70.0,
    ),
    "long_range_sedan": EVPreset(
        id="long_range_sedan",
        name="Long-Range EV Sedan",
        description="High-efficiency aerodynamic cruiser (e.g., Tesla Model 3 / Ioniq 6)",
        mass_kg=1905.0,
        battery_capacity_kwh=75.0,
        usable_battery_kwh=72.0,
        cd=0.23,
        frontal_area_m2=2.22,
        cr=0.010,
        drivetrain_efficiency=0.92,
        regen_efficiency=0.65,
        max_motor_power_kw=210.0,
        max_regen_power_kw=60.0,
        aux_power_kw=1.2,
        default_cruise_speed_kmh=80.0,
    ),
}

DEFAULT_PRESET_ID: str = "midsize_suv"

# Data Provider Configuration
DATA_PROVIDER = os.getenv("DATA_PROVIDER", "free_keyless").lower().strip()
ORS_API_KEY = os.getenv("ORS_API_KEY", "").strip()
GOOGLE_MAPS_API_KEY = os.getenv("GOOGLE_MAPS_API_KEY", "").strip()

# API Endpoints for keyless mode
PHOTON_GEOCODE_URL = "https://photon.komoot.io/api"
NOMINATIM_GEOCODE_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
OSRM_ROUTE_URL = "https://router.project-osrm.org/route/v1/driving"
OPEN_METEO_ELEVATION_URL = "https://api.open-meteo.com/v1/elevation"

# API Endpoints for Google Maps Platform (Modern Routes API v2, Places API New, Elevation API)
GOOGLE_ROUTES_API_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
GOOGLE_PLACES_AUTOCOMPLETE_URL = "https://places.googleapis.com/v1/places:autocomplete"
GOOGLE_ELEVATION_API_URL = "https://maps.googleapis.com/maps/api/elevation/json"
GOOGLE_GEOCODING_API_URL = "https://maps.googleapis.com/maps/api/geocode/json"

# Terrain & Resampling Parameters
ELEVATION_BATCH_SIZE = 90           # Open-Meteo allows max 100 coordinates; 90 gives safe buffer
DEFAULT_RESAMPLE_INTERVAL_M = 100.0 # Standard coordinate resampling interval (meters)
SHORT_ROUTE_INTERVAL_M = 50.0       # Resampling interval for short routes < 15km
LONG_ROUTE_INTERVAL_M = 200.0       # Resampling interval for long routes > 150km
ELEVATION_SMOOTHING_WINDOW = 5      # Rolling average window size for elevation de-noising
API_REQUEST_TIMEOUT_SEC = 10        # Network timeout per API call
API_MAX_RETRIES = 2                 # Exponential backoff retries

# Cache settings
CACHE_ENABLED = os.getenv("CACHE_ENABLED", "true").lower() in ("true", "1", "t")
CACHE_EXPIRATION_HOURS = int(os.getenv("CACHE_EXPIRATION_HOURS", "72"))

# Hardware Bridge Plugin Settings (Phase 5)
HARDWARE_BRIDGE_ENABLED = os.getenv("HARDWARE_BRIDGE_ENABLED", "false").lower() in ("true", "1", "t")
HARDWARE_WATCHDOG_TIMEOUT_SEC = float(os.getenv("HARDWARE_WATCHDOG_TIMEOUT_SEC", "5.0"))
