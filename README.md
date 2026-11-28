# TERA-PREDICT ⚡
### Terrain-Aware Electric Vehicle (EV) Energy Prediction & Route Ahead Assistant

**TERA-PREDICT** is a lightweight, demonstration-ready, terrain-aware Electric Vehicle (EV) energy prediction engine and predictive Route Ahead Assistant web application. It runs **completely keyless and free out of the box** using open public APIs, includes a deterministic local disk cache (<50ms response times), and features a hidden "one-switch" IoT/RC physical vehicle model telemetry bridge.

---

## 🚀 3-Step Windows Quickstart

### Step 1: Open Terminal in Project Directory
Ensure you have **Python 3.10+** installed:
```powershell
cd d:\TERA-PREDICT
```

### Step 2: Install Dependencies (Ultra-Lightweight)
```powershell
run_windows.bat --install
```
*(Only 4 lightweight dependencies: `flask`, `requests`, `numpy`, `python-dotenv`. Zero heavy geospatial or deep-learning bloat!)*

### Step 3: Launch Application
```powershell
run_windows.bat
```
Open your browser at: **[http://localhost:5000](http://localhost:5000)**

---

## ⚡ Master Verification Test Suite

To verify all 37 unit tests across all 6 phases:
```powershell
run_windows.bat --test
# or
python tests/run_all_tests.py
```

---

## 🧠 Core EV Physics Engine

TERA-PREDICT calculates forces per segment using exact $N - 1$ segment differencing from $N$ coordinates with zero artificial terminal distance:

1. **Rolling Resistance Force**:
   $$F_{roll} = m \cdot g \cdot C_r \cdot \cos(\theta)$$
2. **Aerodynamic Drag Force**:
   $$F_{aero} = \frac{1}{2} \cdot \rho \cdot C_d \cdot A \cdot v^2$$
3. **Gravitational Slope Force**:
   $$F_{grade} = m \cdot g \cdot \sin(\theta)$$
   *(Positive uphill, resisting forward motion; negative downhill, providing gravitational propulsion)*
4. **Tractive Force at Wheels**:
   $$F_{total} = F_{roll} + F_{aero} + F_{grade}$$
5. **Propulsion Power & Capping**:
   $$P_{prop, elec} = \min\left(\frac{F_{total} \cdot v}{\eta_{drive}}, P_{max\_motor}\right) + P_{aux}$$
6. **Regenerative Braking Power**:
   When $F_{total} < 0$, recovered energy into the battery is strictly capped:
   $$P_{regen} = \min\left(|P_{wheel}| \cdot \eta_{regen}, P_{max\_regen}\right)$$
   Net battery charging power subtracts continuous auxiliary electrical load $P_{aux}$.
7. **Conventional Flat-Road Baseline**:
   Simultaneously solves the route at $\theta = 0$ to compute the **Terrain Impact Delta ($\Delta$ kWh and %)**, quantifying why terrain modeling is vital for EVs.

### Pre-Configured Vehicle Presets
| Preset ID | Model Class | Curb + Driver Mass | Battery (Usable) | $C_d$ / Area | Motor Peak | Regen Peak |
|---|---|---|---|---|---|---|
| `compact_city` | Tata Tiago.ev class | 1225 kg | 24.0 kWh (22.0) | 0.33 / $2.10\,\text{m}^2$ | 55 kW | 25 kW |
| `midsize_suv` | Tata Nexon.ev class | 1475 kg | 40.5 kWh (38.0) | 0.34 / $2.45\,\text{m}^2$ | 105 kW | 35 kW |
| `long_range_sedan` | Tesla Model 3 / Ioniq 6 | 1905 kg | 75.0 kWh (72.0) | 0.23 / $2.22\,\text{m}^2$ | 210 kW | 60 kW |

---

## 🌐 Real-World Data Architecture

### 1. Default Keyless Mode (`DATA_PROVIDER=free_keyless` in `.env`)
- **Geocoding & Autocomplete**: Primary: [Photon API (Komoot/OSM)](https://photon.komoot.io) with fallback to [OSM Nominatim](https://nominatim.openstreetmap.org).
- **Road Routing**: [OSRM Public Driving API](https://project-osrm.org).
- **Terrain Elevation**: [Open-Meteo Digital Elevation API](https://open-meteo.com) batched into **90-coordinate chunks** with exponential backoff retries.
- **Noise Smoothing**: Spatial polyline resampling (50m/100m) + rolling Savitzky-style moving average to eliminate "false cliff" GPS noise spikes.

### 2. Disk Caching (<50ms Repeated Lookups)
Every successful route is cached locally in `cache/{hash}.json`. Repeated searches load instantly with the badge:
`Source: Cached Real-World Data`.

### 3. Pre-Baked Offline Demo Routes
For instant demonstration without internet:
- **Mountain Corridor**: Guwahati to Shillong, NH6 (+1580m climb, 95 km).
- **Urban Corridor**: Dispur to LGBI Airport (Flat river valley transit, 28 km).

### 4. Optional API Key Upgrades
To switch from free keyless to OpenRouteService or Google Maps, edit `.env`:
```ini
# OpenRouteService
DATA_PROVIDER=ors
ORS_API_KEY=your_ors_api_key_here

# Google Maps Platform
DATA_PROVIDER=google
GOOGLE_MAPS_API_KEY=your_google_maps_key_here
```

---

## 🔮 Route Ahead Assistant

- **Dynamic Lookahead**: Slices exact **Next 250m**, **Next 500m**, and **Next 1 km** windows ahead of current vehicle position.
- **Predicted Demands**: Upcoming elevation change ($\Delta h$), average/peak slope (%), estimated motor load (% capacity), and potential regen Wh.
- **Active Advice Card**: Driver advisory banners (e.g., *"Steep 6.8% climb ahead in 400 m — High motor demand (~78% capacity); maintain steady throttle"*).
- **Route Alerts**: Flags **Low Battery Warnings** ($<15\%$ arrival SoC), **Critical Battery Depletion** ($0\%$ km milestone), and **Steepest Climb Hotspots**.
- **Interactive Scrubber & Simulation**: Scrub or hit **Play** with `1x`, `5x`, or `10x` multiplier to simulate driving with map marker and crosshairs moving at 60 FPS.

---

## 🔌 Hidden Physical Car Model Plugin (Hardware Bridge)

Built for science fairs, engineering expos, and live hardware demonstrations. A physical RC/IoT scale EV model (ESP32, ESP8266, Arduino, Raspberry Pi) can plug directly into the web application to display **Predicted vs. Actual Measured Power** side-by-side.

### One-Switch Activation
- Press `Ctrl + Shift + H` anywhere in the dashboard, or
- Open `http://localhost:5000/?hardware=1`, or
- Set `HARDWARE_BRIDGE_ENABLED=true` in `.env`.

### Supported Connection Methods
1. **Wi-Fi HTTP Push**: Physical car pushes JSON packets to `POST /api/hardware/telemetry`:
   ```json
   { "speed_kmh": 18.5, "voltage_v": 11.85, "current_a": 2.4, "pitch_deg": 4.2 }
   ```
2. **USB Serial**: Click **"🔗 Connect USB Serial"** to read directly from Arduino/ESP32 via Chrome/Edge Web Serial API at 115200 baud.
3. **Fail-Safe Watchdog**: 5.0s timeout cleanly transitions to *"Signal Lost — Holding Last Valid State"* if disconnected (never freezes UI).
4. **CSV Export**: 1-click **"⏺ Record & Export CSV"** exports experimental data for lab analysis.

To test the physical telemetry pipeline:
```powershell
python scripts/mock_hardware_car.py --count 40 --rate 2.0
```

See [`docs/HARDWARE_INTEGRATION.md`](file:///d:/TERA-PREDICT/docs/HARDWARE_INTEGRATION.md) for full wiring schematics and Arduino C++ sketch.

---

## 📂 Project Structure

```
d:\TERA-PREDICT\
│── app.py                         # Flask web application & REST API server
│── config.py                      # Physical constants, EV presets & configuration
│── requirements.txt               # Lightweight dependency list
│── run_windows.bat                # 1-click Windows launcher & test runner
│── .env.example / .env            # Environment configuration
│
├── src/
│   ├── __init__.py
│   ├── vehicle_model.py           # EV tractive physics & battery simulation engine
│   ├── providers.py               # Pluggable keyless/ORS/Google data adapters
│   ├── terrain.py                 # Haversine, resampling, smoothing & gradients
│   ├── route_engine.py            # Route orchestration, caching & deduplication
│   ├── recommendations.py         # Route Ahead Assistant lookahead engine
│   └── hardware_bridge.py         # Thread-safe IoT/RC physical model bridge
│
├── data/
│   └── sample_routes/
│       ├── hilly_demo.json        # Pre-baked Guwahati-Shillong mountain profile
│       └── flat_demo.json         # Pre-baked Dispur-Airport flat urban profile
│
├── templates/
│   └── index.html                 # Main engineering telemetry dashboard
│
├── static/
│   ├── css/style.css              # High-contrast dark telemetry theme
│   └── js/
│       ├── app.js                 # Leaflet.js + Chart.js dashboard orchestrator
│       └── hardware_plugin.js     # Dormant physical car telemetry plugin
│
├── scripts/
│   └── mock_hardware_car.py       # Physical car telemetry test transmitter
│
├── docs/
│   └── HARDWARE_INTEGRATION.md    # Circuit schematic, BOM & Arduino C++ code
│
└── tests/
    ├── __init__.py
    ├── test_physics.py            # Phase 1 physics verification
    ├── test_route_engine.py       # Phase 2 routing & caching verification
    ├── test_recommendations.py    # Phase 3 lookahead assistant verification
    ├── test_api.py                # Phase 4 web endpoints & UI verification
    ├── test_hardware.py           # Phase 5 IoT hardware bridge verification
    └── run_all_tests.py           # Master automated end-to-end verification
```

---

## 📜 License
MIT License. Built for EV researchers, students, and engineers.
