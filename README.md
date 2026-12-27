# 🌱 Smart Irrigation & AI Crop Management System
### *Real-Time Agronomic Precision Dosing, Explainable Random Forest Machine Learning & Distributed ESP32 IoT Hub*

---

## 📌 1. System Overview

The **Smart Irrigation & AI Crop Management System** is a full-stack, research-grade IoT agricultural intelligence platform designed to eliminate over-irrigation, conserve water, and safeguard root zones from waterlogging.

Unlike primitive timer-based or single-threshold irrigation systems, this platform unites **live capacitive soil moisture sensing**, **sub-second liquid flow totalization (YFS-401)**, **real-time WeatherAPI precipitation forecasts**, and an offline-trained **100-Decision-Tree Random Forest Machine Learning Model** that performs explainable, multi-factor agronomic decision making.

```
                           +---------------------------+
                           |   WeatherAPI.com Live     |
                           |  Rain % & Expected Depth  |
                           +-------------+-------------+
                                         |
                                         v
+------------------+         +-----------+-------------+         +-----------------------+
|  ESP32 Hardware  | <=====> | Flask Real-Time Hub     | <=====> | Browser Web Dashboard |
|  Sensors & Relay |  REST   | Python + SQLite Engine  |  HTTP   | Tailored Agronomic UI |
+------------------+  2.5s   +-----------+-------------+  Poll   +-----------------------+
                                         |
                                         v
                           +-------------+-------------+
                           | Random Forest AI Brain    |
                           | 100 Trees (Scikit-Learn)  |
                           +---------------------------+
```

---

## 🚀 2. Key Features

- **Precision Pulse Dosing Engine (YFS401 Sensor)**:
  Measures water delivery at the milliliter level using high-speed hardware interrupts ($21.82\text{ pulses/mL}$ or $21,820\text{ pulses/Liter}$). Once the exact pulse count is delivered, the pump relay turns OFF instantly at the hardware level.
- **Random Forest Irrigation Brain**:
  Trained on diverse agronomic scenarios (soil moisture, rain probability, expected rainfall depth in mm, temperature, humidity, and stage-specific crop requirements).
- **Intelligent Rain-Hold & Auto-Resume Protection**:
  Even if soil moisture drops below the dry threshold ($30\%$), if high rainfall ($\ge 50\%$ chance or $\ge 3.0\text{ mm}$ depth) is forecast in the next 24 hours, irrigation is held to conserve water and prevent root hypoxia. The moment rainfall probability decreases below the cutoff, the system automatically clears the hold and reactivates the pump to deliver the crop's required water if the soil is still dry.
- **Explainable AI (XAI) Decision Factor Table**:
  Deconstructs every machine learning prediction into transparent feature weights, cutoff comparisons, and human-readable agronomic justifications for agricultural researchers and thesis defense.
- **Demo Rain Simulation Slider**:
  Allows interactive real-time simulation of precipitation (0% to 100%) to demonstrate model decision switching live during thesis presentations without waiting for natural storms.
- **Tree & Crop Growth Stage Manager**:
  Configures target watering volumes (mL) and pulse targets tailored to crops (Tomato, Spinach, Avocado, etc.) and growth stages (Seedling, Vegetative, Flowering, Ripening).
- **Paginated Irrigation History & Logs (10 Items/Page)**:
  Clean, responsive table displaying timestamps, crop names, growth stages, target doses, actual motor run times, triggers, and completion statuses with **Next**, **Forward**, **Prev**, and direct page pill navigation.
- **Interactive Top-Labeled Bar & Line Charts**:
  Chart.js visualizers rendering soil moisture dynamics, water flow rates, and microclimate (temperature & humidity) with persistent numeric value badges on top of every bar.
- **Direct SQLite Engine (Zero Cloud Rate Limits)**:
  Operates completely offline over home Wi-Fi or local Ethernet. No ThingSpeak cloud quotas, rate-limiting delays, or subscription fees.

---

## 🖥️ 3. Dashboard Page & UI Component Breakdown

The web dashboard is hosted at `http://localhost:5050` (or your Mac's LAN IP, e.g. `http://192.168.0.103:5050`). It is organized into 5 primary operational sections:

### 1. Sticky Navigation Bar (Top Header)
- **Brand & Storage Engine Pill**: Displays the platform title and confirms the active direct SQLite storage engine.
- **Hardware Connection Pill (`#boardStatusBtn`)**:
  - **Online Status**: Displays `Online (192.168.0.101)` in green with a live pulsing dot when the ESP32 is actively syncing.
  - **Offline Notice**: Switches to amber/rose indicating the exact time elapsed since the last heartbeat (e.g., `Offline (12s ago)`).
  - **Interactive Modal Trigger**: Clicking this pill opens the **System & Hardware Settings** modal with direct links to both the server and the ESP32's onboard control panel.
- **Live Sync Countdown Indicator**: Visual 3-second heartbeat timer showing time until the next telemetry refresh.
- **Manual Refresh Button (`#refreshBtn`)**: Instantly syncs sensor telemetry on demand.
- **Settings Gear Button (`#openSettingsBtn`)**: Opens the system configuration modal.

---

### 2. Unified Command Center: Targeted Crop Dosing & Pump Relay
The primary actuator control panel for agronomists and operators:
- **Active Crop Context**: Displays the currently selected plant (e.g., *Spinach*), growth stage (*Mid-Season*), Target Dose in mL (*200 mL*), and calibrated pulses (*4364 pulses* at $21.82\text{ pulses/mL}$).
- **Relay State Badge**: Live hardware state (`STANDBY` or `PUMPING / ACTIVE`).
- **Pump Mode Badge**: Live control mode (`AUTO (Dose & Soak)`, `AUTO (Held: Rain Expected)`, `MANUAL (ON)`, or `MANUAL (OFF)`).
- **Target Dose Button (`#doseNowBtn`)**: Dispatches a single precision dose of the active crop's configured volume (e.g., `Dose 200 mL (4364 p)`).
- **Continuous ON Button (`#continuousOnBtn`)**: Forces the relay ON continuously for manual priming or emergency flooding.
- **Force Pump OFF Button (`#forceOffBtn`)**: Emergency hardware stop that immediately cuts relay power and cancels any active dosing cycle.
- **Resume AUTO Button (`#resumeAutoBtn`)**: Restores autonomous dosing mode. If rain is forecast, it activates Rain-Hold protection and alerts the user.

---

### 3. Random Forest Irrigation Brain (Machine Learning Command Center)
The central intelligence section powered by the 100-tree Scikit-Learn ensemble model:
- **Model Metadata Header**: Displays algorithm specifications (`100 Decision Trees`, `AI Active` badge).
- **Rain Probability & Depth Card**:
  - Displays the live WeatherAPI precipitation probability percentage and expected rainfall depth in millimeters for the next 24-hour window.
  - Gradient progress gauge reflecting atmospheric moisture.
- **Soil Moisture Status Card**:
  - Displays real-time volumetric moisture ($0\%$ to $100\%$) and classifies condition (`Severely Dry`, `Dry Cutoff`, `Optimal`, `Saturated`).
  - Compares current level against agronomic crop requirements ($60\%$).
- **Machine Learning Decision Card**:
  - Clear decision banner:
    - 💧 **`IRRIGATE`**: Soil is dry ($\le 30\%$) and predicted rain is below the delay cutoff.
    - 🛡️ **`HOLD PUMP (Rain Forecasted)`**: Soil is dry, but anticipated rainfall ($\ge 50\%$ or $\ge 3.0\text{ mm}$) will naturally replenish moisture.
    - 🌿 **`STANDBY (Optimal Moisture)`**: Soil moisture is above cutoff; pump remains in standby.
  - Calibrated confidence rating (e.g. `Live Conf: 97%`).
- **Irrigation Control Status Card**: Real-time snapshot of the actuator state (Recommendation, Pump Status, Mode, Target Volume, and Execution Status).
- **Explainable AI (XAI) Decision Factor Table**:
  Exposes the inner mechanics of the Random Forest model:
  | Decision Factor | Current Value | Threshold / Target | Feature Weight |
  | :--- | :--- | :--- | :--- |
  | **Soil Moisture** | 0% | $\le 30\%$ (Dry Cutoff) | **55.7%** |
  | **Rain Probability** | 85% | $50\%$ Delay Cutoff | **28.4%** |
  | **Expected Rainfall** | 12.8 mm | $\ge 3.0\text{ mm}$ Cutoff | **13.5%** |
  | **Soil Condition** | Dry | Triggers Irrigation | Contextual |
  | **Crop Requirement** | 60% | Optimal Hydration | Target Baseline |
- **Demo Rain Simulation Slider**:
  Interactive slider allowing users to test rainfall probabilities from 0% to 100% with preset quick-buttons (`10% Irrigate`, `40% (2.5mm)`, `65% Hold`, `85% Storm`).
- **AI Decision History Table**: Displays the 5 most recent timestamped predictions with soil moisture, rain chance, and reasoning.

---

### 4. Real-Time Telemetry & Dynamics (Top-Labeled Bar & Line Charts)
- **Soil Moisture vs. Pump Activity**:
  - Dual-axis graph tracking soil hydration against digital pump relay states ($1 = \text{ON}, 0 = \text{OFF}$).
  - Toggle between **Bar** (with explicit numeric labels centered above each column) and **Line** mode.
- **Water Flow Dynamics (Flow Rate & Totalizer)**:
  - Tracks instantaneous discharge rate ($\text{L/min}$) on the left Y-axis and cumulative volume ($\text{Liters}$) on the right Y-axis.
- **Microclimate (Temperature & Humidity)**:
  - Visualizes ambient air temperature ($^\circ\text{C}$) and relative humidity ($\%$) from the DHT11 sensor.

---

### 5. Tree Irrigation History & Logs (Paginated Table)
Tracks every historical irrigation cycle with complete session accountability:
- **Table Columns**:
  1. `Time`: Timestamp of the irrigation event.
  2. `Tree / Crop`: Common crop name (e.g., Tomato, Spinach, Avocado).
  3. `Growth Stage`: Physiological stage (Seedling, Vegetative, Flowering, Ripening).
  4. `Target Dose`: Water requested in milliliters (mL).
  5. `Pulses (YFS401)`: Actual count of turbine pulses measured by the flow sensor.
  6. `Motor Run Time`: Exact measured relay active duration in seconds (e.g., `8.4s` or `45.0s`).
  7. `Trigger`: Origin of cycle (`Auto Threshold`, `Manual Override`, `MANUAL_DOSE`).
  8. `Status`: Execution state (`Pumping 💦`, `Dispatched`, `Completed`).
- **Pagination Features (10 Items per Page)**:
  - **Header Quick Controls**: Compact `[ < Prev ] [ Page 1 of 14 ] [ Next > ] [ Forward >> ]` in the card header.
  - **Footer Navigation**: `Showing 1–10 of 140 sessions • 10 per page` with `[ First ] [ Prev ] [ 1 ] [ 2 ] ... [ Next ] [ Forward ]` controls.
  - **CSV Export**: One-click download of all historical sessions in `.csv` format.
  - **Clear Logs**: Safe modal dialog to flush historical records from the SQLite database.

---

### 6. Modal Windows & Settings
- **Add Crop / Tree Profile Modal**: Create custom crops with custom stage names, target dose volumes (mL), and custom pulse calibration factors.
- **System & Hardware Settings Modal**:
  - Live IP address viewer (Mac Server URL, ESP32 Board IP, Direct Hotspot AP IP).
  - Security token configuration (`deviceToken`).
  - Polling interval configuration (1 to 60 seconds).
- **Clear Logs Modal**: Confirmation guard before wiping the session history table.

---

## 🔌 4. REST API Endpoint Reference

The backend provides a comprehensive REST API powering the dashboard and ESP32 hardware:

| Method | Endpoint | Description | Sample Query / Body |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | Renders the primary dashboard UI | None |
| `GET` | `/api/status` | Returns latest telemetry, device IP, connection status, and AI prediction | None |
| `POST` | `/api/device/telemetry` | Ingests sensor data from ESP32, returns pending commands & target pulses | `{"moisture": 25, "raw": 2200, "temp": 26.5, "humidity": 60, "flow": 0.5, "total": 1.25, "pump": 0, "mode": "AUTO"}` |
| `POST` | `/api/pump` | Sends manual, auto, or emergency commands to the pump relay | `{"command": 2, "plant_id": "spinach-mid", "target_pulses": 4364}` |
| `GET` | `/api/plants` | Retrieves all crop profiles and the active selected crop | None |
| `POST` | `/api/plants` | Creates a new crop/tree profile | `{"name": "Mango", "stage": "Sapling", "target_ml": 500, "pulses_per_ml": 21.82}` |
| `POST` | `/api/plants/active` | Switches active crop and queues target pulses to ESP32 | `{"plant_id": "spinach-mid"}` |
| `POST` | `/api/plants/dose` | Dispatches an immediate precision dose for the active crop | `{"plant_id": "spinach-mid"}` |
| `GET` | `/api/history` | Returns all recorded irrigation sessions and totalizer summary | None |
| `DELETE` | `/api/history` | Flushes session history database | None |
| `GET` | `/api/weather` | Fetches live or simulated weather forecast from WeatherAPI.com | `?lat=23.8103&lon=90.4125` |
| `POST` | `/api/weather/simulate` | Simulates custom rain probability for demonstration | `{"rain_probability": 85}` |
| `GET` | `/api/ml/prediction` | Evaluates Random Forest decision on current conditions | None |
| `GET` | `/api/ml/history` | Retrieves recent AI prediction log | `?limit=5` |
| `POST` | `/api/water/reset` | Resets total water accumulator to 0.000 L | None |
| `GET` | `/api/config` | Returns server port, device token, and heartbeat settings | None |

---

## 🧠 5. Machine Learning Architecture: How the Decision Works

The AI Irrigation decision is calculated by a Random Forest Classifier with 100 estimators (`n_estimators=100`, max depth calibrated for agronomic safety):

```mermaid
flowchart TD
    A["ESP32 Reads Soil Moisture (GPIO 34)"] --> B["Sync with Hub via REST (2.5s)"]
    C["WeatherAPI.com Live Forecast"] --> D["Extract Rain Chance % and Depth (mm)"]
    B --> E["Random Forest Classifier (100 Trees)"]
    D --> E
    F["Active Crop Thresholds & Targets"] --> E
    
    E --> G{"Is Soil Moisture <= 30%?"}
    G -- "No (Soil >= 30%)" --> H["Decision: STANDBY_MOIST<br>Pump Kept OFF"]
    G -- "Yes (Soil <= 30%)" --> I{"Is Rain >= 50% OR Depth >= 3.0mm?"}
    I -- "Yes (Rain Forecasted)" --> J["Decision: HOLD_RAIN_EXPECTED<br>Conserve Water & Hold Pump OFF"]
    I -- "No (Dry & Low Rain)" --> K["Decision: IRRIGATE<br>Dispatch Precision Target Pulses"]
```

### Agronomic Decision Matrix
1. **`IRRIGATE`**:
   - Soil moisture is below the required threshold ($\le 30\%$).
   - Rain probability is insufficient ($< 50\%$) and rainfall depth is negligible ($< 3.0\text{ mm}$).
   - **Actuator Result**: In AUTO mode, the pump turns ON and runs until the exact target pulse count for the active crop is met, then cuts OFF.
2. **`HOLD_RAIN_EXPECTED`**:
   - Soil moisture is dry ($\le 30\%$).
   - Atmospheric forecast indicates high probability ($\ge 50\%$) or substantial rain volume ($\ge 3.0\text{ mm}$).
   - **Actuator Result**: The pump is strictly suppressed. Even if the operator clicks *Resume AUTO*, the system intercepts the request and safely prevents water discharge.
3. **`STANDBY_MOIST`**:
   - Soil moisture is at or above optimal crop hydration ($> 30\%$).
   - **Actuator Result**: Pump remains inactive.

---

## 🛠️ 6. Quickstart Guide for New Developers

### Prerequisites
- **Python 3.9+** installed on macOS, Linux, or Windows.
- **Hardware**: ESP32 development board (NodeMCU-32S / ESP32-WROOM-32), Capacitive Soil Moisture Sensor v1.2, YFS-401 Flow Sensor, 5V Active-Low Relay Module, DHT11 Temperature/Humidity Sensor.

### Installation
1. Clone or open the workspace directory:
   ```bash
   cd /Users/royanaislsm/Desktop/DemoIr
   ```
2. Install Python dependencies:
   ```bash
   pip install flask scikit-learn joblib numpy
   ```
3. Run the automated test suite to verify all endpoints and machine learning logic:
   ```bash
   python3 -m unittest test_app.py
   ```
   *(All 9 unit tests should pass with `OK`)*.
4. Launch the Smart Irrigation Hub Server:
   ```bash
   python3 app.py
   ```
5. Open your web browser at:
   ```
   http://localhost:5050
   ```
   *(Or access via your local network IP from any tablet or phone on the same Wi-Fi network, e.g. `http://192.168.0.103:5050`)*.

---

## 📂 7. Project Directory Structure

```
DemoIr/
├── app.py                     # Main Flask web application, REST endpoints, and session tracker
├── db.py                      # SQLite database connector & time-series query engine
├── config.py                  # Server configuration, host, port (5050), and token settings
├── weather.py                 # WeatherAPI.com client, caching, and demo rainfall simulation
├── test_app.py                # Comprehensive automated unit test suite (9 test cases)
├── settings.json              # Persistent user configuration
├── run.sh                     # Launch script
├── README.md                  # This platform documentation file
├── data/
│   ├── irrigation.db          # SQLite persistent database (telemetry & commands)
│   ├── irrigation_history.json# Persistent irrigation session history
│   └── plants.json            # Crop profiles, stages, volumes (mL), and pulse calibrations
├── ml/
│   ├── irrigation_model.joblib# Serialized 100-tree Random Forest Scikit-Learn model
│   ├── predictor.py           # Real-time inference engine and explainability generator
│   └── train_model.py         # Model training script and synthetic data generator
├── static/
│   ├── css/style.css          # Custom styling and dashboard theme
│   └── js/dashboard.js        # Dynamic frontend controller (Chart.js, polling, pagination)
└── templates/
    └── index.html             # Responsive dashboard user interface
```

---

## 📖 8. Arduino & ESP32 Firmware Documentation
For complete hardware schematics, pinout connections, flow sensor interrupt handling, fake-pulse elimination, and Arduino IDE flashing instructions, refer to the master [Arduino / ESP32 Firmware README](file:///Users/royanaislsm/Documents/Smart_Irrigation_Thingspeak/README.md).

