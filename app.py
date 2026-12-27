import os
import json
import time
import uuid
import socket
import threading
import urllib.request
import urllib.parse
from datetime import date, datetime, timezone
from flask import Flask, render_template, request, jsonify, send_from_directory, make_response
import config
import db
from ml.predictor import get_ai_field_advisory

app = Flask(__name__)
app.config['TEMPLATES_AUTO_RELOAD'] = True
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0

# Initialize local SQLite database
db.init_db()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
PLANTS_FILE = os.path.join(DATA_DIR, "plants.json")
HISTORY_FILE = os.path.join(DATA_DIR, "irrigation_history.json")

os.makedirs(DATA_DIR, exist_ok=True)


def get_local_lan_ip():
    """Return the active local network IPv4 address for this Hub."""
    for target in (("192.168.0.1", 80), ("8.8.8.8", 80)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(target)
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
        except OSError:
            pass
        finally:
            sock.close()
    return "127.0.0.1"


def get_local_mdns_host():
    """Return the stable Bonjour/mDNS .local hostname for this Mac Hub."""
    host = socket.gethostname().strip()
    if host and not host.endswith(".local"):
        host = f"{host}.local"
    return host or "localhost"


ET0_BASE_MM_DAY = 6.0
ET_SENSITIVITY = 0.35
ET_FACTOR_MIN = 0.75
ET_FACTOR_MAX = 1.35
BASE_DRY_THRESHOLD = 30


def compute_romanenko_et0(temp, humidity, dht_fault=False):
    """Compute continuous Romanenko ET0 (mm/day), clamped ET factor, and soil trigger threshold."""
    try:
        t = float(temp)
        h = float(humidity)
    except (TypeError, ValueError):
        return ET0_BASE_MM_DAY, 1.0, BASE_DRY_THRESHOLD

    if dht_fault or t < -5.0 or t > 65.0 or h <= 0.0 or h > 100.0:
        return ET0_BASE_MM_DAY, 1.0, BASE_DRY_THRESHOLD

    et0 = max(0.0, (0.0018 * ((25.0 + t) ** 2) * (100.0 - h)) / 30.0)
    raw_factor = 1.0 + ET_SENSITIVITY * ((et0 / ET0_BASE_MM_DAY) - 1.0)
    et_factor = max(ET_FACTOR_MIN, min(ET_FACTOR_MAX, raw_factor))
    eff_threshold = max(24, min(36, BASE_DRY_THRESHOLD + round(15.0 * (et_factor - 1.0))))
    return round(et0, 2), round(et_factor, 2), int(eff_threshold)

# Hardware Command Cooldown and Device Heartbeat Tracking
last_command_time = 0
last_device_seen = 0
last_device_ip = "192.168.0.103"
COOLDOWN_SECONDS = 2.0  # Relay safety guard (no cloud rate limit needed)

# Real-Time Irrigation Session State Tracking
active_pump_session = None

# Real-Time Sensor Health & ntfy Notification Tracker
NTFY_REPEAT_COOLDOWN_SEC = 300  # Re-notify at most every 5 min if fault persists
sensor_health_state = {
    "soil_bad_streak": 0,
    "dht_bad_streak": 0,
    "pump_zero_flow_since": None,
    "faults": {
        "soil": {"active": False, "name": "Soil Moisture Sensor", "message": "", "since": None},
        "dht": {"active": False, "name": "DHT11 Temp & Humidity Sensor", "message": "", "since": None},
        "flow": {"active": False, "name": "YFS-401 Flow Sensor / Pump", "message": "", "since": None},
        "rain": {"active": False, "name": "Rain Sensor (GPIO 25)", "message": "", "since": None},
        "esp32": {"active": False, "name": "ESP32 Controller", "message": "", "since": None},
    },
    "last_notified": {}
}

def _post_ntfy_sync(topic, title, message, priority="high", tags="warning"):
    url = f"https://ntfy.sh/{urllib.request.quote(str(topic).strip())}"
    safe_title = str(title).encode("ascii", "ignore").decode("ascii").strip() or "Smart Irrigation Alert"
    req = urllib.request.Request(
        url,
        data=str(message).encode("utf-8"),
        headers={
            "Title": safe_title,
            "Priority": str(priority),
            "Tags": str(tags),
            "User-Agent": "SmartIrrigationHub/1.0"
        },
        method="POST"
    )
    with urllib.request.urlopen(req, timeout=6) as resp:
        return resp.status

def send_ntfy_notification(title, message, priority="high", tags="warning"):
    """Sends a push notification via ntfy.sh in a non-blocking background thread."""
    if app.config.get("TESTING"):
        return False
    settings = config.load_settings()
    if not settings.get("ntfy_enabled", True):
        return False
    topic = (settings.get("ntfy_topic") or "").strip()
    if not topic:
        return False

    def _worker():
        try:
            _post_ntfy_sync(topic, title, message, priority=priority, tags=tags)
        except Exception as e:
            print(f"[ntfy] Push failed: {e}")

    threading.Thread(target=_worker, daemon=True).start()
    return True


last_thingspeak_push = 0.0
thingspeak_lock = threading.Lock()


def build_thingspeak_payload(moisture, temp, humidity, flow, total, pump, raw, rain, et0, et_factor, eff_thr, mode):
    """Map all ESP32 sensors cleanly into ThingSpeak Fields 1-8 plus ET0 status summary."""
    return {
        "api_key": config.THINGSPEAK_WRITE_API_KEY,
        "field1": round(float(moisture), 1),
        "field2": round(float(temp), 1),
        "field3": round(float(humidity), 1),
        "field4": round(float(flow), 2),
        "field5": round(float(total), 3),
        "field6": 1 if int(pump) else 0,
        "field7": int(raw),
        "field8": 1 if int(rain) else 0,
        "status": f"ET0={et0:.2f}mm/d Factor={et_factor:.2f}x Thr={eff_thr}% Rain={int(rain)} Mode={mode}",
    }


def _send_thingspeak_sync(payload):
    encoded = urllib.parse.urlencode(payload).encode("utf-8")
    req = urllib.request.Request(
        "https://api.thingspeak.com/update",
        data=encoded,
        headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "SmartIrrigationHub/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=6) as resp:
        return resp.read().decode("utf-8", errors="ignore").strip()


def maybe_push_to_thingspeak(moisture, temp, humidity, flow, total, pump, raw, rain, et0, et_factor, eff_thr, mode, allow_testing=False):
    """Background mirror of live sensor telemetry to ThingSpeak (rate-limited to >= 16s)."""
    global last_thingspeak_push
    if app.config.get("TESTING") and not allow_testing:
        return False
    if not getattr(config, "THINGSPEAK_ENABLED", False):
        return False
    api_key = (getattr(config, "THINGSPEAK_WRITE_API_KEY", "") or "").strip()
    if not api_key:
        return False

    min_interval = max(15, int(getattr(config, "THINGSPEAK_MIN_INTERVAL_SEC", 16)))
    now = time.time()
    with thingspeak_lock:
        if (now - last_thingspeak_push) < min_interval:
            return False
        last_thingspeak_push = now

    payload = build_thingspeak_payload(moisture, temp, humidity, flow, total, pump, raw, rain, et0, et_factor, eff_thr, mode)

    def _worker():
        try:
            entry_id = _send_thingspeak_sync(payload)
            if entry_id == "0":
                print("[ThingSpeak] Rate limited (entry 0 returned)")
        except Exception as e:
            print(f"[ThingSpeak] Upload failed: {e}")

    threading.Thread(target=_worker, daemon=True).start()
    return True

def _update_fault_state(sensor_key, is_fault, fault_message, recovery_message, severity="critical"):
    now = time.time()
    entry = sensor_health_state["faults"][sensor_key]
    was_active = entry["active"]

    if is_fault:
        entry["active"] = True
        entry["message"] = fault_message
        if entry["since"] is None:
            entry["since"] = now
        last_sent = sensor_health_state["last_notified"].get(sensor_key, 0)
        if (not was_active) or (now - last_sent >= NTFY_REPEAT_COOLDOWN_SEC):
            sensor_health_state["last_notified"][sensor_key] = now
            db.save_sensor_alert(sensor_key, entry["name"], severity, fault_message)
            send_ntfy_notification(
                title=f"Sensor Fault: {entry['name']}",
                message=fault_message,
                priority="urgent" if severity == "critical" else "high",
                tags="rotating_light,warning"
            )
    elif was_active:
        entry["active"] = False
        entry["message"] = ""
        entry["since"] = None
        sensor_health_state["last_notified"].pop(sensor_key, None)
        db.save_sensor_alert(sensor_key, entry["name"], "resolved", recovery_message)
        send_ntfy_notification(
            title=f"Recovered: {entry['name']}",
            message=recovery_message,
            priority="default",
            tags="white_check_mark"
        )

def evaluate_sensor_health(raw, temp, humidity, flow, pump, is_dosing, body):
    """Checks Soil, DHT11, and YFS-401 Flow sensors for disconnection or hardware faults."""
    now = time.time()

    # 1. Soil Moisture Sensor (GPIO 34): ADC shorted (<=50) or open/disconnected (>=4050)
    explicit_soil_fault = body.get("soil_fault") in (True, 1, "true", "True")
    if explicit_soil_fault or raw <= 50 or raw >= 4050:
        sensor_health_state["soil_bad_streak"] += 1
    else:
        sensor_health_state["soil_bad_streak"] = 0

    soil_broken = explicit_soil_fault or (sensor_health_state["soil_bad_streak"] >= 3)
    if soil_broken:
        detail = "shorted to GND (ADC <= 50)" if raw <= 50 else f"disconnected or open wire (ADC = {raw})"
        _update_fault_state(
            "soil",
            True,
            f"Soil Moisture Sensor fault: {detail}. Auto watering paused for safety.",
            "Soil Moisture Sensor signal restored."
        )
    else:
        _update_fault_state("soil", False, "", "Soil Moisture Sensor signal restored.")

    # 2. DHT11 Sensor (GPIO 4): NaN / failed reads reported by ESP32 or out-of-range values
    explicit_dht_fault = body.get("dht_fault") in (True, 1, "true", "True")
    dht_out_of_range = (temp < -5.0 or temp > 65.0 or humidity <= 0.0 or humidity > 100.0)
    if explicit_dht_fault or dht_out_of_range:
        sensor_health_state["dht_bad_streak"] += 1
    else:
        sensor_health_state["dht_bad_streak"] = 0

    dht_broken = explicit_dht_fault or (sensor_health_state["dht_bad_streak"] >= 3)
    _update_fault_state(
        "dht",
        dht_broken,
        f"DHT11 Temp/Humidity sensor not responding or reading invalid data ({temp:.1f}C, {humidity:.0f}%). Check GPIO 4 wiring.",
        "DHT11 Temp & Humidity sensor restored."
    )

    # 3. YFS-401 Flow Sensor (GPIO 27): Pump running >= 10s with 0 flow, or explicit ESP32 flow fault
    explicit_flow_fault = body.get("flow_fault") in (True, 1, "true", "True")
    is_pumping = (pump == 1 or is_dosing == 1)
    if is_pumping and flow <= 0.01:
        if sensor_health_state["pump_zero_flow_since"] is None:
            sensor_health_state["pump_zero_flow_since"] = now
    elif is_pumping and flow > 0.01:
        sensor_health_state["pump_zero_flow_since"] = None
    elif not is_pumping:
        sensor_health_state["pump_zero_flow_since"] = None

    zero_flow_elapsed = (
        (now - sensor_health_state["pump_zero_flow_since"])
        if sensor_health_state["pump_zero_flow_since"] is not None
        else 0.0
    )
    if is_pumping and (explicit_flow_fault or zero_flow_elapsed >= 10.0):
        _update_fault_state(
            "flow",
            True,
            "Flow Sensor / Water Line fault: Pump ran with 0 L/min flow. Check YFS-401 on GPIO 27 or water tank level.",
            "Water flow detected — YFS-401 flow sensor normal."
        )
    elif is_pumping and flow > 0.01:
        _update_fault_state("flow", False, "", "Water flow detected — YFS-401 flow sensor normal.")

    # 4. Rain Sensor (GPIO 25): Disconnected floating pin or shorted/corroded rain plate
    explicit_rain_fault = body.get("rain_fault") in (True, 1, "true", "True")
    _update_fault_state(
        "rain",
        explicit_rain_fault,
        "Rain Sensor fault on GPIO 25: Sensor disconnected, unpowered, or plate shorted.",
        "Rain Sensor (GPIO 25) signal restored."
    )

    # Clear ESP32 offline alert as soon as telemetry arrives
    _update_fault_state("esp32", False, "", "ESP32 board is back online.", severity="warning")

def get_active_alerts_list():
    alerts = []
    for key, info in sensor_health_state["faults"].items():
        if info["active"]:
            alerts.append({
                "sensor_key": key,
                "sensor_name": info["name"],
                "severity": "warning" if key == "esp32" else "critical",
                "message": info["message"],
                "since": info["since"]
            })
    return alerts

def load_plants_data():
    if not os.path.exists(PLANTS_FILE):
        return {"active_plant_id": None, "planting_dates": {}, "plants": []}
    try:
        with open(PLANTS_FILE, "r") as f:
            data = json.load(f)
            if "planting_dates" not in data or not isinstance(data["planting_dates"], dict):
                data["planting_dates"] = {}
            return data
    except Exception:
        return {"active_plant_id": None, "planting_dates": {}, "plants": []}

def resolve_active_plant_by_date(data, target_crop_name=None, persist=True):
    """Calculates the current growth stage and dosing target from the crop's planting date."""
    plants = data.get("plants", [])
    if not plants:
        return None, date.today().isoformat(), 0

    planting_dates = data.setdefault("planting_dates", {})
    today = date.today()

    if target_crop_name:
        crop_name = target_crop_name
    else:
        active_id = data.get("active_plant_id")
        current = next((p for p in plants if p.get("id") == active_id), None) or plants[0]
        crop_name = current.get("name", "Tomato")

    crop_stages = [p for p in plants if p.get("name", "").lower() == crop_name.lower()]
    if not crop_stages:
        crop_stages = [plants[0]]
        crop_name = crop_stages[0].get("name", "Tomato")

    # Preserve exact canonical crop name casing
    crop_name = crop_stages[0].get("name", crop_name)
    raw_date = planting_dates.get(crop_name)
    parsed_date = None
    if raw_date:
        try:
            parsed_date = date.fromisoformat(str(raw_date).strip())
        except ValueError:
            parsed_date = None

    changed = False
    if parsed_date is None:
        parsed_date = today
        planting_dates[crop_name] = parsed_date.isoformat()
        changed = True

    days_old = max(0, (today - parsed_date).days)

    resolved = None
    for p in crop_stages:
        if "min_day" in p:
            min_d = int(p.get("min_day") or 0)
            max_d = int(p["max_day"]) if p.get("max_day") is not None else None
            if days_old >= min_d and (max_d is None or days_old <= max_d):
                resolved = p
                break

    if resolved is None:
        # Fallback: pick current active stage if in same crop, otherwise first stage
        active_id = data.get("active_plant_id")
        resolved = next((p for p in crop_stages if p.get("id") == active_id), None) or crop_stages[0]

    if data.get("active_plant_id") != resolved.get("id"):
        data["active_plant_id"] = resolved.get("id")
        changed = True

    if changed and persist:
        save_plants_data(data)

    return resolved, parsed_date.isoformat(), days_old

def get_current_crop_info():
    """Retrieves active crop profile, planting age, and date-computed dosing targets."""
    plants_data = load_plants_data()
    active, planting_date, days_old = resolve_active_plant_by_date(plants_data)

    crop_name = active.get("name", "Tomato") if active else "Tomato"
    target_ml = active.get("target_ml", 500) if active else 500
    requirement = 60.0  # Agronomic optimal moisture target
    threshold = 30.0    # Threshold below which irrigation is evaluated
    return {
        "id": active.get("id", "tomato-seedling") if active else "tomato-seedling",
        "name": crop_name,
        "stage": active.get("stage", "Initial / Seedling") if active else "Initial / Seedling",
        "planting_date": planting_date,
        "days_old": days_old,
        "target_ml": target_ml,
        "requirement": requirement,
        "threshold": threshold
    }

def save_plants_data(data):
    with open(PLANTS_FILE, "w") as f:
        json.dump(data, f, indent=2)
    if not app.config.get("TESTING"):
        db.sync_plants_to_mysql(data)

def load_history_data():
    if not os.path.exists(HISTORY_FILE):
        return []
    try:
        with open(HISTORY_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return []

def save_history_data(data):
    with open(HISTORY_FILE, "w") as f:
        json.dump(data, f, indent=2)
    if not app.config.get("TESTING"):
        db.sync_irrigation_history_to_mysql(data)

# ==========================================
# PAGE ROUTES & CONFIG APIS
# ==========================================
@app.route("/")
def index():
    return render_template("index.html", port=config.PORT)

@app.route("/manifest.json")
def pwa_manifest():
    return send_from_directory(
        os.path.join(BASE_DIR, "static"),
        "manifest.json",
        mimetype="application/manifest+json"
    )

@app.route("/sw.js")
def pwa_service_worker():
    resp = make_response(
        send_from_directory(
            os.path.join(BASE_DIR, "static"),
            "sw.js",
            mimetype="application/javascript"
        )
    )
    resp.headers["Service-Worker-Allowed"] = "/"
    resp.headers["Cache-Control"] = "no-cache"
    return resp

@app.route("/api/config")
def get_config():
    settings = config.load_settings()
    return jsonify({
        "device_token": settings.get("device_token", config.DEFAULT_DEVICE_TOKEN),
        "sync_interval_seconds": settings.get("sync_interval_seconds", 3),
        "latitude": settings.get("latitude"),
        "longitude": settings.get("longitude"),
        "ntfy_enabled": settings.get("ntfy_enabled", True),
        "ntfy_topic": settings.get("ntfy_topic", ""),
        "port": config.PORT,
        "cooldown_seconds": COOLDOWN_SECONDS
    })

@app.route("/api/settings", methods=["POST"])
def update_settings():
    data = request.get_json() or {}
    device_token = data.get("device_token")
    sync_interval = data.get("sync_interval_seconds")
    latitude = data.get("latitude")
    longitude = data.get("longitude")
    ntfy_enabled = data.get("ntfy_enabled")
    ntfy_topic = data.get("ntfy_topic")

    saved = config.save_settings(
        device_token=device_token,
        sync_interval_seconds=sync_interval,
        latitude=latitude,
        longitude=longitude,
        ntfy_enabled=ntfy_enabled,
        ntfy_topic=ntfy_topic
    )
    return jsonify({
        "success": True,
        "settings": saved,
        "message": "Settings updated successfully"
    })

# ==========================================
# ESP32 HARDWARE DEVICE DIRECT REST APIS
# ==========================================
@app.route("/api/device/telemetry", methods=["POST"])
def device_telemetry():
    """
    High-speed endpoint called directly by the ESP32 every 2.5s.
    Receives live sensor readings, stores in SQLite, and returns pending commands.
    """
    global last_device_seen
    body = request.get_json(silent=True) or {}

    settings = config.load_settings()
    expected_token = settings.get("device_token", "")
    received_token = request.headers.get("X-Device-Token") or body.get("token", "")

    # Security token check
    if expected_token and received_token and expected_token != received_token:
        return jsonify({"success": False, "error": "Invalid Device Token"}), 403

    try:
        moisture = float(body.get("moisture", body.get("soil_moisture", 0)))
        raw = int(body.get("raw", body.get("soil_raw", 0)))
        temp = float(body.get("temp", body.get("temperature", 0)))
        humidity = float(body.get("humidity", 0))
        flow = float(body.get("flow", body.get("flow_rate", 0)))
        total = float(body.get("total", body.get("total_water", 0)))
        pump = int(body.get("pump", body.get("pump_status", 0)))
        mode = str(body.get("mode", body.get("control_mode", "AUTO"))).upper()
        is_dosing = 1 if body.get("dosing", False) in (True, 1, "true", "True") else 0
        rain = 1 if body.get("rain", 0) in (True, 1, "1", "true", "True") else 0
        dht_fault_flag = body.get("dht_fault") in (True, 1, "true", "True")
        calc_et0, calc_factor, calc_thr = compute_romanenko_et0(temp, humidity, dht_fault=dht_fault_flag)
        et0 = round(float(body["et0"]), 2) if body.get("et0") is not None else calc_et0
        et_factor = round(float(body["et_factor"]), 2) if body.get("et_factor") is not None else calc_factor
        eff_thr = int(body["effective_threshold"]) if body.get("effective_threshold") is not None else calc_thr
        auto_reason = str(body.get("auto_reason") or ("SKIPPED_RAIN" if (rain == 1 and mode == "AUTO") else "")).strip()[:64]

        # Insert telemetry into local SQLite database
        db.insert_telemetry(
            soil_moisture=moisture,
            soil_raw=raw,
            temperature=temp,
            humidity=humidity,
            flow_rate=flow,
            total_water=total,
            pump_status=pump,
            control_mode=mode,
            is_dosing=is_dosing,
            rain=rain,
            et0=et0,
            et_factor=et_factor,
            effective_threshold=eff_thr,
            auto_reason=auto_reason,
        )

        last_device_seen = time.time()
        if request.remote_addr:
            global last_device_ip
            last_device_ip = request.remote_addr

        # Evaluate sensor hardware health & dispatch ntfy alerts on new faults
        evaluate_sensor_health(raw, temp, humidity, flow, pump, is_dosing, body)

        # Mirror all sensor fields to ThingSpeak in background (>=16s Free Tier interval)
        maybe_push_to_thingspeak(moisture, temp, humidity, flow, total, pump, raw, rain, et0, et_factor, eff_thr, mode)

        # Real-time Irrigation Session Tracking (Manual Dose, Manual Override, Auto)
        global active_pump_session
        is_pump_running = (pump == 1 or is_dosing == 1)
        last_dose_duration = body.get("last_dose_duration")

        if is_pump_running:
            if active_pump_session is None:
                # Pump just started running!
                history = load_history_data()
                matched_record = None
                for entry in reversed(history):
                    if entry.get("status") == "DISPATCHED":
                        matched_record = entry
                        break

                if matched_record:
                    matched_record["status"] = "RUNNING"
                    save_history_data(history)
                    active_pump_session = {
                        "record_id": matched_record["id"],
                        "start_time": time.time(),
                        "start_water": total,
                        "trigger": matched_record.get("trigger", "MANUAL_DOSE"),
                        "pulses_per_ml": 21.82
                    }
                else:
                    plants_data = load_plants_data()
                    active_id = plants_data.get("active_plant_id")
                    active_plant = next((p for p in plants_data.get("plants", []) if p.get("id") == active_id), None)
                    crop_name = active_plant.get("name", "Crop") if active_plant else "Crop"
                    stage = active_plant.get("stage", "Manual") if active_plant else "Manual"
                    factor = float(active_plant.get("pulses_per_ml", 21.82)) if active_plant else 21.82
                    trigger = "MANUAL_OVERRIDE" if mode == "MANUAL" else "AUTO_THRESHOLD"

                    new_id = f"irrig-{int(time.time())}"
                    new_entry = {
                        "id": new_id,
                        "crop_name": crop_name,
                        "stage": stage,
                        "target_ml": 0.0,
                        "target_pulses": 0,
                        "duration_seconds": 0.0,
                        "actual_duration_seconds": None,
                        "trigger": trigger,
                        "status": "RUNNING",
                        "timestamp": datetime.now(timezone.utc).isoformat()
                    }
                    history.append(new_entry)
                    save_history_data(history)
                    active_pump_session = {
                        "record_id": new_id,
                        "start_time": time.time(),
                        "start_water": total,
                        "trigger": trigger,
                        "pulses_per_ml": factor
                    }
        else:
            # Pump is OFF (pump == 0 and not is_dosing)
            if active_pump_session is not None:
                # Session just ended!
                elapsed_sec = round(time.time() - active_pump_session["start_time"], 1)
                water_l = max(0.0, total - active_pump_session.get("start_water", total))
                water_ml = round(water_l * 1000.0, 1)
                pulses = round(water_ml * active_pump_session.get("pulses_per_ml", 21.82))

                history = load_history_data()
                target_entry = None
                for entry in reversed(history):
                    if entry.get("status") in ("DISPATCHED", "RUNNING"):
                        target_entry = entry
                        break
                    if entry.get("id") == active_pump_session.get("record_id"):
                        target_entry = entry
                        break

                if target_entry:
                    trigger_type = target_entry.get("trigger", active_pump_session.get("trigger"))
                    if trigger_type == "MANUAL_DOSE" and last_dose_duration is not None:
                        try:
                            d_val = round(float(last_dose_duration), 1)
                            if d_val > 0:
                                elapsed_sec = d_val
                        except (ValueError, TypeError):
                            pass
                    target_entry["status"] = "COMPLETED"
                    target_entry["actual_duration_seconds"] = elapsed_sec
                    target_entry["duration_seconds"] = elapsed_sec
                    if trigger_type == "MANUAL_OVERRIDE" or target_entry.get("target_ml", 0) == 0:
                        target_entry["target_ml"] = water_ml if water_ml > 0 else 0.0
                        target_entry["target_pulses"] = pulses if pulses > 0 else 0
                    save_history_data(history)

                active_pump_session = None

            # Fallback for fast precision doses that completed between telemetry polls
            elif last_dose_duration is not None:
                try:
                    duration_val = round(float(last_dose_duration), 1)
                    if duration_val > 0:
                        history = load_history_data()
                        for entry in reversed(history):
                            if entry.get("status") in ("DISPATCHED", "RUNNING"):
                                entry["actual_duration_seconds"] = duration_val
                                entry["duration_seconds"] = duration_val
                                entry["status"] = "COMPLETED"
                                save_history_data(history)
                                break
                except (ValueError, TypeError):
                    pass

        # Active crop target pulse synchronization (resolved automatically from planting date)
        plants_data = load_plants_data()
        active_plant, _, _ = resolve_active_plant_by_date(plants_data)
        crop_info = get_current_crop_info()
        crop_pulses = int(active_plant.get("max_pulses", 882)) if active_plant else int(round(crop_info["target_ml"] * 21.82))

        # Check for any queued commands waiting for the ESP32
        pending_command = db.get_pending_command()

        response_payload = {
            "success": True,
            "server_time": datetime.now(timezone.utc).isoformat(),
            "command": pending_command,
            "target_pulses": crop_pulses,
            "target_ml": crop_info["target_ml"],
            "crop_name": crop_info["name"]
        }
        return jsonify(response_payload), 200

    except Exception as e:
        return jsonify({"success": False, "error": f"Failed to record telemetry: {str(e)}"}), 400

# ==========================================
# CROP / TREE PROFILE MANAGEMENT APIS
# ==========================================
@app.route("/api/plants", methods=["GET"])
def get_plants():
    data = load_plants_data()
    active_plant, planting_date, days_old = resolve_active_plant_by_date(data)
    plants = data.get("plants", [])

    return jsonify({
        "success": True,
        "active_plant": active_plant,
        "planting_date": planting_date,
        "days_old": days_old,
        "planting_dates": data.get("planting_dates", {}),
        "plants": plants
    })

@app.route("/api/plants", methods=["POST"])
def add_plant():
    body = request.get_json() or {}
    name = str(body.get("name", "")).strip()
    stage = str(body.get("stage", "Custom Stage")).strip() or "Custom Stage"
    planting_date_raw = str(body.get("planting_date", "")).strip()
    try:
        target_ml = float(body.get("target_ml", 0))
    except (ValueError, TypeError):
        target_ml = 0

    try:
        pulses_per_ml = float(body.get("pulses_per_ml", 21.82))
    except (ValueError, TypeError):
        pulses_per_ml = 21.82

    if not name or target_ml <= 0:
        return jsonify({"success": False, "error": "Invalid name or target dose volume"}), 400

    p_date = date.today().isoformat()
    if planting_date_raw:
        try:
            parsed = date.fromisoformat(planting_date_raw)
            if parsed > date.today():
                return jsonify({"success": False, "error": "Planting date cannot be in the future"}), 400
            p_date = parsed.isoformat()
        except ValueError:
            return jsonify({"success": False, "error": "Invalid planting date format (expected YYYY-MM-DD)"}), 400

    max_pulses = int(round(target_ml * pulses_per_ml))
    new_id = f"plant-{uuid.uuid4().hex[:8]}"

    new_plant = {
        "id": new_id,
        "name": name,
        "stage": stage,
        "target_ml": target_ml,
        "pulses_per_ml": pulses_per_ml,
        "max_pulses": max_pulses,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "is_default": False
    }

    data = load_plants_data()
    data.setdefault("plants", []).append(new_plant)
    data.setdefault("planting_dates", {})[name] = p_date
    data["active_plant_id"] = new_id
    save_plants_data(data)

    return jsonify({"success": True, "plant": new_plant, "planting_date": p_date}), 200

@app.route("/api/plants/<plant_id>", methods=["DELETE"])
def delete_plant(plant_id):
    data = load_plants_data()
    plants = data.get("plants", [])
    plant = next((p for p in plants if p.get("id") == plant_id), None)
    if not plant:
        return jsonify({"success": False, "error": "Crop not found"}), 404
    if plant.get("is_default", False):
        return jsonify({"success": False, "error": "Default crops cannot be deleted"}), 403

    data["plants"] = [p for p in plants if p.get("id") != plant_id]
    remaining_names = {p.get("name", "").lower() for p in data["plants"]}
    if plant.get("name", "").lower() not in remaining_names:
        data.get("planting_dates", {}).pop(plant.get("name", ""), None)
    if data.get("active_plant_id") == plant_id:
        data["active_plant_id"] = data["plants"][0]["id"] if data["plants"] else None

    save_plants_data(data)
    return jsonify({"success": True, "message": "Crop deleted"})

@app.route("/api/plants/active", methods=["POST"])
def set_active_plant():
    body = request.get_json() or {}
    plant_id = body.get("plant_id")
    crop_name = body.get("crop_name")
    data = load_plants_data()

    if crop_name:
        plant, planting_date, days_old = resolve_active_plant_by_date(data, target_crop_name=crop_name)
        if not plant:
            return jsonify({"success": False, "error": "Crop not found"}), 404
    else:
        plant = next((p for p in data.get("plants", []) if p.get("id") == plant_id), None)
        if not plant:
            return jsonify({"success": False, "error": "Crop not found"}), 404
        data["active_plant_id"] = plant_id
        save_plants_data(data)
        _, planting_date, days_old = resolve_active_plant_by_date(data, target_crop_name=plant.get("name"), persist=False)

    target_pulses = int(plant.get("max_pulses", 882))
    # Queue target pulse update for ESP32 so hardware immediately adopts the crop stage's pulses!
    db.queue_command(action="SET_TARGET", pulses=target_pulses)

    return jsonify({
        "success": True,
        "active_plant": plant,
        "active_plant_id": plant.get("id"),
        "planting_date": planting_date,
        "days_old": days_old,
        "target_pulses": target_pulses,
        "target_ml": plant.get("target_ml", 150)
    })

@app.route("/api/plants/planting-date", methods=["POST"])
def set_planting_date():
    body = request.get_json() or {}
    raw_date = str(body.get("planting_date", "")).strip()
    if not raw_date:
        return jsonify({"success": False, "error": "Planting date is required"}), 400

    try:
        parsed_date = date.fromisoformat(raw_date)
    except ValueError:
        return jsonify({"success": False, "error": "Invalid date format (expected YYYY-MM-DD)"}), 400

    if parsed_date > date.today():
        return jsonify({"success": False, "error": "Planting date cannot be in the future"}), 400

    data = load_plants_data()
    plants = data.get("plants", [])
    crop_name = str(body.get("crop_name", "")).strip()
    if not crop_name:
        active_id = data.get("active_plant_id")
        cur = next((p for p in plants if p.get("id") == active_id), None) or (plants[0] if plants else None)
        crop_name = cur.get("name", "Tomato") if cur else "Tomato"

    crop_stages = [p for p in plants if p.get("name", "").lower() == crop_name.lower()]
    if not crop_stages:
        return jsonify({"success": False, "error": "Crop not found"}), 404

    canonical_name = crop_stages[0].get("name", crop_name)
    data.setdefault("planting_dates", {})[canonical_name] = parsed_date.isoformat()

    resolved, planting_date, days_old = resolve_active_plant_by_date(data, target_crop_name=canonical_name, persist=False)
    data["active_plant_id"] = resolved["id"]
    save_plants_data(data)

    target_pulses = int(resolved.get("max_pulses", 882))
    target_ml = resolved.get("target_ml", 150)
    db.queue_command(action="SET_TARGET", pulses=target_pulses)

    return jsonify({
        "success": True,
        "active_plant": resolved,
        "active_plant_id": resolved["id"],
        "planting_date": planting_date,
        "days_old": days_old,
        "target_pulses": target_pulses,
        "target_ml": target_ml,
        "message": f"{canonical_name} planted {planting_date} (Day {days_old}) → {resolved['stage']} ({target_ml} mL / {target_pulses} p)"
    })

@app.route("/api/plants/dose", methods=["POST"])
def trigger_dose():
    global last_command_time
    now = time.time()
    elapsed = now - last_command_time

    if elapsed < COOLDOWN_SECONDS:
        remaining = round(COOLDOWN_SECONDS - elapsed, 1)
        return jsonify({
            "success": False,
            "cooldown": True,
            "cooldown_remaining": remaining,
            "error": f"Please wait {remaining}s before sending next command."
        }), 429

    body = request.get_json() or {}
    data = load_plants_data()
    if body.get("plant_id"):
        selected_plant = next((p for p in data.get("plants", []) if p.get("id") == body.get("plant_id")), None)
    else:
        selected_plant, _, _ = resolve_active_plant_by_date(data)

    if not selected_plant:
        return jsonify({"success": False, "error": "No active crop/tree found"}), 400

    target_pulses = int(selected_plant.get("max_pulses", 882))
    target_ml = selected_plant.get("target_ml", 150)
    crop_name = selected_plant.get("name", "Unknown")
    stage = selected_plant.get("stage", "Unknown")

    # Estimated run time based on 21.82 pulses/mL and ~0.45 L/min flow rate (~225 pulses/sec)
    est_duration_seconds = round(target_pulses / 225.0, 1)

    # Record in persistent session log
    history = load_history_data()
    record = {
        "id": f"irrig-{int(time.time())}",
        "crop_name": crop_name,
        "stage": stage,
        "target_ml": target_ml,
        "target_pulses": target_pulses,
        "duration_seconds": est_duration_seconds,
        "actual_duration_seconds": None,
        "trigger": "MANUAL_DOSE",
        "status": "DISPATCHED",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
    history.append(record)
    save_history_data(history)
    last_command_time = time.time()

    # Queue command into SQLite
    cmd_id = db.queue_command(
        action="DOSE",
        pulses=target_pulses,
        target_ml=target_ml,
        crop_name=crop_name,
        stage=stage
    )
    return jsonify({
        "success": True,
        "command_id": cmd_id,
        "crop_name": crop_name,
        "stage": stage,
        "target_ml": target_ml,
        "target_pulses": target_pulses,
        "cooldown_seconds": COOLDOWN_SECONDS,
        "message": f"Dosing {target_ml} mL ({target_pulses} pulses) queued instantly for {crop_name}!"
    })

# ==========================================
# HISTORY APIS
# ==========================================
@app.route("/api/history", methods=["GET"])
def get_history():
    history = load_history_data()
    total_doses = len(history)
    total_ml = sum(h.get("target_ml", 0) for h in history)
    crops_watered = len(set(h.get("crop_name") for h in history if h.get("crop_name")))
    total_duration_sec = sum(h.get("duration_seconds", 0) or 0 for h in history)

    # Ensure all history items have duration_seconds populated
    enriched_history = []
    for h in history:
        item = dict(h)
        if "duration_seconds" not in item or item["duration_seconds"] is None:
            pulses = item.get("target_pulses", 882)
            item["duration_seconds"] = round(pulses / 98.0, 1)
        enriched_history.append(item)

    return jsonify({
        "success": True,
        "history": list(reversed(enriched_history)),
        "summary": {
            "total_doses": total_doses,
            "total_water_ml": round(total_ml, 1),
            "total_water_liters": round(total_ml / 1000.0, 3),
            "total_duration_seconds": round(total_duration_sec, 1),
            "crops_watered": crops_watered
        }
    })

@app.route("/api/history", methods=["DELETE"])
def clear_history():
    save_history_data([])
    return jsonify({"success": True, "message": "Irrigation history cleared"})

# ==========================================
# STATUS & TELEMETRY API (DIRECT SQLITE DATABASE)
# ==========================================
@app.route("/api/status")
def get_status():
    latest_row = db.get_latest_telemetry()
    history_rows = db.get_telemetry_history(50)

    now = time.time()
    diff_sec = now - last_device_seen if last_device_seen > 0 else 999999

    # Resilient fallback: if server restarted, check latest telemetry timestamp in SQLite
    if latest_row and latest_row.get("timestamp"):
        try:
            ts_str = latest_row["timestamp"].replace(" ", "T")
            if "+" not in ts_str and "Z" not in ts_str:
                ts_str += "+00:00"
            db_ts = datetime.fromisoformat(ts_str)
            db_diff = (datetime.now(timezone.utc) - db_ts).total_seconds()
            if db_diff >= 0 and db_diff < diff_sec:
                diff_sec = db_diff
        except Exception:
            pass

    if diff_sec <= 8:
        device_online = True
        device_status_text = "Online (Direct Link)"
        time_since_str = f"{int(diff_sec)}s ago"
    elif diff_sec < 60:
        device_online = False
        device_status_text = f"Offline ({int(diff_sec)}s ago)"
        time_since_str = f"{int(diff_sec)}s ago"
    elif diff_sec < 3600:
        device_online = False
        mins = int(diff_sec // 60)
        device_status_text = f"Offline ({mins}m ago)"
        time_since_str = f"{mins} min ago"
    else:
        device_online = False
        hrs = int(diff_sec // 3600)
        device_status_text = f"Offline ({hrs}h ago)" if last_device_seen > 0 else "Waiting for ESP32"
        time_since_str = f"{hrs} hrs ago" if last_device_seen > 0 else "Never"

    latest = {
        "soil_moisture": latest_row["soil_moisture"] if latest_row else None,
        "temperature": latest_row["temperature"] if latest_row else None,
        "humidity": latest_row["humidity"] if latest_row else None,
        "water_flow": latest_row["flow_rate"] if latest_row else None,
        "water_used": latest_row["total_water"] if latest_row else None,
        "pump_status": latest_row["pump_status"] if latest_row else None,
        "rain": latest_row.get("rain", 0) if latest_row else 0,
        "et0": latest_row.get("et0", ET0_BASE_MM_DAY) if latest_row else ET0_BASE_MM_DAY,
        "et_factor": latest_row.get("et_factor", 1.0) if latest_row else 1.0,
        "effective_threshold": latest_row.get("effective_threshold", BASE_DRY_THRESHOLD) if latest_row else BASE_DRY_THRESHOLD,
        "auto_reason": latest_row.get("auto_reason", "") if latest_row else "",
        "irrigation_status": str(latest_row["soil_raw"]) if latest_row and latest_row.get("soil_raw") is not None else None,
        "last_command": None,
        "sensor_timestamp": latest_row["timestamp"] if latest_row else None
    }

    history = {
        "timestamps": [r["timestamp"] for r in history_rows],
        "soil_moisture": [r["soil_moisture"] for r in history_rows],
        "temperature": [r["temperature"] for r in history_rows],
        "humidity": [r["humidity"] for r in history_rows],
        "water_flow": [r["flow_rate"] for r in history_rows],
        "water_used": [r["total_water"] for r in history_rows],
        "pump_status": [r["pump_status"] for r in history_rows],
        "rain": [r.get("rain", 0) for r in history_rows],
        "et0": [r.get("et0", ET0_BASE_MM_DAY) for r in history_rows]
    }

    crop_info = get_current_crop_info()
    mode_str = latest_row["control_mode"] if latest_row and latest_row.get("control_mode") else "AUTO"
    if latest_row and latest_row.get("is_dosing"):
        effective_mode = "DOSING (In Progress)"
    elif mode_str == "MANUAL":
        effective_mode = "MANUAL (ON)" if (latest_row and latest_row.get("pump_status")) else "MANUAL (OFF)"
    else:
        effective_mode = "AUTO (Dose & Soak)"

    active_alerts = get_active_alerts_list()
    recent_alerts = db.get_recent_sensor_alerts(25)
    unread_alerts_count = sum(1 for a in recent_alerts if not a.get("acknowledged"))
    hub_ip = get_local_lan_ip()
    hub_mdns = get_local_mdns_host()
    ai_advisor = get_ai_field_advisory(
        moisture=latest.get("soil_moisture"),
        temp=latest.get("temperature"),
        humidity=latest.get("humidity"),
        et0=latest.get("et0"),
        rain=latest.get("rain"),
        crop_name=crop_info.get("name", "Tomato"),
        stage_name=crop_info.get("stage", "Initial / Seedling"),
        days_old=crop_info.get("days_old", 0),
        eff_threshold=latest.get("effective_threshold", BASE_DRY_THRESHOLD),
        history_rows=history_rows,
    )

    return jsonify({
        "success": True,
        "backend_mode": "DIRECT",
        "channel": {
            "name": "Smart Irrigation Direct Hub",
            "id": "SQLite Engine",
            "description": "Connected directly to ESP32 without cloud rate limits"
        },
        "device": {
            "online": device_online,
            "status_text": device_status_text,
            "last_seen": time_since_str,
            "ip": last_device_ip or "192.168.0.103",
            "hub_ip": hub_ip,
            "hub_port": config.PORT,
            "hub_url": f"http://{hub_ip}:{config.PORT}",
            "hub_mdns_url": f"http://{hub_mdns}:{config.PORT}",
            "device_url": f"http://{last_device_ip or '192.168.0.103'}",
            "sensor_timestamp": latest.get("sensor_timestamp")
        },
        "mode": effective_mode,
        "crop_info": crop_info,
        "latest": latest,
        "history": history,
        "ai_advisor": ai_advisor,
        "sensor_health": {
            "soil_fault": sensor_health_state["faults"]["soil"]["active"],
            "dht_fault": sensor_health_state["faults"]["dht"]["active"],
            "flow_fault": sensor_health_state["faults"]["flow"]["active"],
            "rain_fault": sensor_health_state["faults"]["rain"]["active"],
            "esp32_offline": sensor_health_state["faults"]["esp32"]["active"],
        },
        "active_alerts": active_alerts,
        "alerts": recent_alerts,
        "unread_alerts_count": unread_alerts_count
    })


@app.route("/api/ai-advisor", methods=["GET"])
def api_ai_advisor():
    latest_row = db.get_latest_telemetry()
    history_rows = db.get_telemetry_history(50)
    crop_info = get_current_crop_info()
    advisory = get_ai_field_advisory(
        moisture=latest_row["soil_moisture"] if latest_row else None,
        temp=latest_row["temperature"] if latest_row else None,
        humidity=latest_row["humidity"] if latest_row else None,
        et0=latest_row.get("et0", ET0_BASE_MM_DAY) if latest_row else ET0_BASE_MM_DAY,
        rain=latest_row.get("rain", 0) if latest_row else 0,
        crop_name=crop_info.get("name", "Tomato"),
        stage_name=crop_info.get("stage", "Initial / Seedling"),
        days_old=crop_info.get("days_old", 0),
        eff_threshold=latest_row.get("effective_threshold", BASE_DRY_THRESHOLD) if latest_row else BASE_DRY_THRESHOLD,
        history_rows=history_rows,
    )
    return jsonify({"success": True, "crop_info": crop_info, "ai_advisor": advisory})

# ==========================================
# SENSOR DAMAGE ALERTS & NTFY PUSH APIS
# ==========================================
@app.route("/api/alerts", methods=["GET"])
def get_alerts():
    recent = db.get_recent_sensor_alerts(30)
    unread = sum(1 for a in recent if not a.get("acknowledged"))
    return jsonify({
        "success": True,
        "active_alerts": get_active_alerts_list(),
        "alerts": recent,
        "unread_count": unread
    })

@app.route("/api/alerts/ack", methods=["POST"])
def ack_alerts():
    db.acknowledge_all_sensor_alerts()
    # Dismiss any latched flow fault banner when user acknowledges alerts
    flow_entry = sensor_health_state["faults"]["flow"]
    flow_entry["active"] = False
    flow_entry["message"] = ""
    flow_entry["since"] = None
    sensor_health_state["pump_zero_flow_since"] = None
    sensor_health_state["last_notified"].pop("flow", None)
    return jsonify({"success": True, "message": "All alerts marked as read"})

@app.route("/api/alerts/clear", methods=["DELETE"])
def clear_alerts():
    db.clear_sensor_alerts()
    flow_entry = sensor_health_state["faults"]["flow"]
    flow_entry["active"] = False
    flow_entry["message"] = ""
    flow_entry["since"] = None
    sensor_health_state["pump_zero_flow_since"] = None
    sensor_health_state["last_notified"].pop("flow", None)
    return jsonify({"success": True, "message": "Alert history cleared"})

@app.route("/api/alerts/test-ntfy", methods=["POST"])
def test_ntfy():
    body = request.get_json(silent=True) or {}
    settings = config.load_settings()
    topic = str(body.get("ntfy_topic") or settings.get("ntfy_topic") or "").strip()
    if not topic:
        return jsonify({"success": False, "error": "Please enter an ntfy topic name first."}), 400
    try:
        _post_ntfy_sync(
            topic=topic,
            title="Smart Irrigation Test Alert",
            message="ntfy notifications are connected! Sensor damage alerts will arrive here even when the app is closed or phone is locked.",
            priority="high",
            tags="white_check_mark,droplet"
        )
        return jsonify({"success": True, "message": f"Test notification sent to ntfy.sh/{topic}!"})
    except Exception as e:
        return jsonify({"success": False, "error": f"Failed to send ntfy push: {str(e)}"}), 500

# ==========================================
# PUMP CONTROL API (MANUAL ON, OFF, AUTO)
# ==========================================
@app.route("/api/pump", methods=["POST"])
def pump_control():
    global last_command_time
    now = time.time()
    elapsed = now - last_command_time

    if elapsed < COOLDOWN_SECONDS:
        remaining = round(COOLDOWN_SECONDS - elapsed, 1)
        return jsonify({
            "success": False,
            "cooldown": True,
            "cooldown_remaining": remaining,
            "error": f"Please wait {remaining} seconds before sending another command."
        }), 429

    data = request.get_json() or {}
    try:
        command = int(data.get("command", -1))
    except (ValueError, TypeError):
        return jsonify({"success": False, "error": "Invalid command value"}), 400

    if command not in (0, 1, 2) and command < 100:
        return jsonify({"success": False, "error": "Invalid command"}), 400

    labels = {1: "FORCE PUMP ON", 0: "FORCE PUMP OFF", 2: "RESUME AUTO MODE"}
    command_label = labels.get(command, f"PRECISION DOSE ({command} pulses)")
    last_command_time = time.time()

    plants_data = load_plants_data()
    if data.get("plant_id"):
        active_plant = next((p for p in plants_data.get("plants", []) if p.get("id") == data.get("plant_id")), None)
    else:
        active_plant, _, _ = resolve_active_plant_by_date(plants_data)
    target_pulses = int(active_plant.get("max_pulses", 882)) if active_plant else 882
    target_ml = active_plant.get("target_ml", 150) if active_plant else 150
    crop_name = active_plant.get("name", "Crop") if active_plant else "Crop"

    action_map = {1: "PUMP_ON", 0: "PUMP_OFF", 2: "AUTO"}
    action = action_map.get(command, "DOSE")
    pulses = target_pulses if command == 2 else (command if command >= 100 else 0)
    cmd_id = db.queue_command(action=action, pulses=pulses)

    global active_pump_session
    if command == 1 and active_pump_session is None:
        # User started Continuous Manual Override
        plants_data = load_plants_data()
        active_id = plants_data.get("active_plant_id")
        active_plant = next((p for p in plants_data.get("plants", []) if p.get("id") == active_id), None)
        crop_name = active_plant.get("name", "Crop") if active_plant else "Crop"
        stage = active_plant.get("stage", "Manual") if active_plant else "Manual"
        factor = float(active_plant.get("pulses_per_ml", 21.82)) if active_plant else 21.82

        history = load_history_data()
        new_id = f"irrig-{int(time.time())}"
        new_record = {
            "id": new_id,
            "crop_name": crop_name,
            "stage": stage,
            "target_ml": 0.0,
            "target_pulses": 0,
            "duration_seconds": 0.0,
            "actual_duration_seconds": None,
            "trigger": "MANUAL_OVERRIDE",
            "status": "RUNNING",
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        history.append(new_record)
        save_history_data(history)

        latest_t = db.get_latest_telemetry()
        current_water = float(latest_t["total_water"]) if latest_t and "total_water" in latest_t else 0.0
        active_pump_session = {
            "record_id": new_id,
            "start_time": time.time(),
            "start_water": current_water,
            "trigger": "MANUAL_OVERRIDE",
            "pulses_per_ml": factor
        }
    elif command == 0 and active_pump_session is not None:
        # User clicked Force Pump OFF
        elapsed_sec = round(time.time() - active_pump_session["start_time"], 1)
        latest_t = db.get_latest_telemetry()
        current_water = float(latest_t["total_water"]) if latest_t and "total_water" in latest_t else active_pump_session.get("start_water", 0.0)
        water_l = max(0.0, current_water - active_pump_session.get("start_water", current_water))
        water_ml = round(water_l * 1000.0, 1)
        pulses = round(water_ml * active_pump_session.get("pulses_per_ml", 21.82))

        history = load_history_data()
        for entry in reversed(history):
            if entry.get("id") == active_pump_session["record_id"]:
                entry["status"] = "COMPLETED"
                entry["actual_duration_seconds"] = elapsed_sec
                entry["duration_seconds"] = elapsed_sec
                if entry.get("trigger") == "MANUAL_OVERRIDE" or entry.get("target_ml", 0) == 0:
                    entry["target_ml"] = water_ml if water_ml > 0 else 0.0
                    entry["target_pulses"] = pulses if pulses > 0 else 0
                save_history_data(history)
                break
        active_pump_session = None

    if command == 2:
        return jsonify({
            "success": True,
            "command_id": cmd_id,
            "command": 2,
            "command_label": "RESUME AUTO MODE",
            "cooldown_seconds": COOLDOWN_SECONDS,
            "target_pulses": target_pulses,
            "target_ml": target_ml,
            "message": f"AUTO mode active for {crop_name}. Precision target set to {target_pulses} pulses (~{target_ml} mL). Pump will irrigate exact pulses and automatically turn OFF."
        })

    return jsonify({
        "success": True,
        "command_id": cmd_id,
        "command": command,
        "command_label": command_label,
        "cooldown_seconds": COOLDOWN_SECONDS,
        "message": f"Command '{command_label}' queued! Delivering to ESP32..."
    })

# ==========================================
# RESET TOTAL WATER API (HARDWARE & DASHBOARD)
# ==========================================
@app.route("/api/water/reset", methods=["POST"])
def reset_total_water():
    cmd_id = db.queue_command(action="RESET_WATER")
    
    # Store a clean 0.0 baseline in SQLite
    latest = db.get_latest_telemetry()
    if latest:
        db.insert_telemetry(
            soil_moisture=latest.get("soil_moisture", 0.0),
            soil_raw=latest.get("soil_raw", 0),
            temperature=latest.get("temperature", 0.0),
            humidity=latest.get("humidity", 0.0),
            flow_rate=0.0,
            total_water=0.0,
            pump_status=latest.get("pump_status", 0),
            control_mode=latest.get("control_mode", "AUTO"),
            is_dosing=0,
            rain=latest.get("rain", 0),
            et0=latest.get("et0", ET0_BASE_MM_DAY),
            et_factor=latest.get("et_factor", 1.0),
            effective_threshold=latest.get("effective_threshold", BASE_DRY_THRESHOLD),
            auto_reason=latest.get("auto_reason", ""),
        )
    return jsonify({
        "success": True,
        "command_id": cmd_id,
        "message": "Total water meter reset command queued to ESP32!"
    })

def _device_offline_watchdog():
    """Disabled push spam: ESP32 power-off is shown calmly in the dashboard Offline banner, not as a sensor fault."""
    return


if __name__ == "__main__":
    print(f"==================================================")
    print(f"🌱 Smart Irrigation Database Hub Starting")
    print(f"🚀 Storage Engine: SQLite (data/irrigation.db)")
    print(f"🌐 Access URL: http://{config.HOST}:{config.PORT}")
    print(f"==================================================")
    app.run(host=config.HOST, port=config.PORT, debug=config.DEBUG)
