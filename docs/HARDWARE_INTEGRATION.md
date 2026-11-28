# TERA-PREDICT — Physical EV Model Hardware Integration Guide

TERA-PREDICT features a dormant, zero-overhead **Physical Car Model Hardware Bridge** designed for science fairs, engineering exhibitions, and live demonstrations. A physical RC/IoT scale EV model (ESP32, ESP8266, Arduino, or Raspberry Pi) can plug directly into the web application to display **Predicted vs. Actual Measured Power** side-by-side in real time.

---

## 1. One-Switch Activation

By default, the hardware drawer is **100% hidden** so standard web demonstrations remain clean.

To reveal and activate the hardware bridge:
1. **Instant Keyboard Switch**: Press `Ctrl + Shift + H` anywhere in the browser, or
2. **URL Flag**: Open `http://localhost:5000/?hardware=1`, or
3. **Permanent Config**: Set `HARDWARE_BRIDGE_ENABLED=true` inside `.env`.

Toggle the **"Live Hardware Mode"** switch to ON. The status badge will switch from `SIMULATED VEHICLE DATA` to `LIVE HARDWARE MODEL CONNECTED` with a live Hz heartbeat indicator.

---

## 2. Supported Connection Methods

### Method A — Wi-Fi HTTP Push (Recommended for ESP32 / ESP8266 / Raspberry Pi)
The micro-controller connects to local Wi-Fi or hotspot and sends an HTTP POST packet to:
`POST http://<HOST_IP>:5000/api/hardware/telemetry`

#### JSON Payload Format:
```json
{
  "device_id": "esp32_rc_car_01",
  "speed_kmh": 18.5,
  "voltage_v": 11.85,
  "current_a": 2.40,
  "soc_pct": 82.0,
  "pitch_deg": 4.2,
  "lat": 26.1445,
  "lon": 91.7362,
  "timestamp": 1700000000
}
```
*Note: All fields are optional except voltage/current or speed. Missing fields degrade gracefully without crashing.*

---

### Method B — Direct USB Serial (Best for Wired Arduino / ESP32 Bench Demos)
Connect the Arduino/ESP32 via USB cable to a laptop running Chrome or Edge:
1. Click **"🔗 Connect USB Serial"** in the Hardware Bridge drawer.
2. Select the COM port in the browser popup at `115200` baud.
3. The browser Web Serial API parses incoming lines directly without needing extra Python drivers.

Supported Serial formats:
- **JSON Line**: `{"speed_kmh": 18.5, "voltage_v": 11.8, "current_a": 2.4, "pitch_deg": 4.2, "soc_pct": 82.0}\n`
- **CSV Line**: `speed,voltage,current,pitch,soc\n` (e.g. `18.5,11.8,2.4,4.2,82.0\n`)

---

### Method C — Live Stream / Polling
Frontend poll endpoint: `GET /api/hardware/status` returns:
```json
{
  "connected": true,
  "heartbeat_hz": 2.5,
  "status_message": "LIVE HARDWARE MODEL CONNECTED",
  "telemetry": {
    "speed_kmh": 18.5,
    "voltage_v": 11.85,
    "current_a": 2.40,
    "power_w": 28.44,
    "pitch_deg": 4.2
  }
}
```

---

## 3. Hardware Wiring & Bill of Materials (BOM)

| Component | Purpose | Interface | Connects to ESP32 |
|---|---|---|---|
| **ESP32 DevKit** | Wi-Fi microcontroller | - | USB / Battery |
| **INA219 Sensor** | High-side current & voltage | I2C | `SDA -> GPIO 21`, `SCL -> GPIO 22`, `VCC -> 3.3V`, `GND -> GND` |
| **MPU-6050 IMU** | Pitch angle (road slope) | I2C | `SDA -> GPIO 21`, `SCL -> GPIO 22`, `VCC -> 3.3V`, `GND -> GND` |
| **Optical Wheel Encoder** | Wheel speed ($v$) | Digital Pulse | `OUT -> GPIO 18` |
| **NEO-6M GPS (Optional)** | Outdoor coordinates | UART | `TX -> GPIO 16`, `RX -> GPIO 17` |
| **3S LiPo Battery** | Motor & logic power | 11.1V - 12.6V | INA219 `Vin+` -> Battery(+), `Vin-` -> Motor ESC(+) |

---

## 4. Arduino / ESP32 Firmware Snippet (C++)

```cpp
#include <WiFi.h>
#include <HTTPClient.h>
#include <Wire.h>
#include <Adafruit_INA219.h>
#include <Adafruit_MPU6050.h>

const char* ssid = "YOUR_WIFI_SSID";
const char* password = "YOUR_WIFI_PASSWORD";
const char* serverUrl = "http://192.168.1.100:5000/api/hardware/telemetry";

Adafruit_INA219 ina219;
Adafruit_MPU6050 mpu;

void setup() {
  Serial.begin(115200);
  Wire.begin();
  
  ina219.begin();
  mpu.begin();
  
  WiFi.begin(ssid, password);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nWiFi Connected!");
}

void loop() {
  if (WiFi.status() == WL_CONNECTED) {
    HTTPClient http;
    http.begin(serverUrl);
    http.addHeader("Content-Type", "application/json");

    // Read Sensors
    float busVoltage = ina219.getBusVoltage_V();
    float current_mA = ina219.getCurrent_mA();
    float current_A = current_mA / 1000.0;
    
    sensors_event_t a, g, temp;
    mpu.getEvent(&a, &g, &temp);
    float pitch_deg = atan2(-a.acceleration.x, sqrt(a.acceleration.y * a.acceleration.y + a.acceleration.z * a.acceleration.z)) * 180.0 / PI;

    // Build JSON Payload
    String json = "{";
    json += "\"device_id\":\"esp32_rc_car\",";
    json += "\"speed_kmh\":18.0,";
    json += "\"voltage_v\":" + String(busVoltage, 2) + ",";
    json += "\"current_a\":" + String(current_A, 2) + ",";
    json += "\"pitch_deg\":" + String(pitch_deg, 1);
    json += "}";

    int httpCode = http.POST(json);
    http.end();
  }
  delay(500); // 2 Hz transmission
}
```

---

## 5. Watchdog & Fail-Safe Protection

- **Watchdog Window**: 5.0 seconds.
- If physical packets stop arriving (e.g., car goes out of Wi-Fi range or battery runs out), the web application automatically displays:
  `"Hardware Signal Lost — Holding Last Valid State"`
- The UI **never crashes or freezes**.
- When packets resume, the dashboard smoothly resumes live telemetry within <500ms.
- Click **"⏺ Record & Export CSV"** to save experimental telemetry for research reports.
