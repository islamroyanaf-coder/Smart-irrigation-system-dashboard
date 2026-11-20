import os
import json
import time
import uuid
from datetime import datetime, timezone
import urllib.request
import urllib.parse
import urllib.error
from flask import Flask, render_template, request, jsonify
import config

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
PLANTS_FILE = os.path.join(DATA_DIR, "plants.json")
HISTORY_FILE = os.path.join(DATA_DIR, "irrigation_history.json")

os.makedirs(DATA_DIR, exist_ok=True)

# Cooldown tracking
last_command_time = 0
COMMAND_COOLDOWN = 15.0

def make_request(url, data=None):
    req = urllib.request.Request(
        url,
        data=data,
        headers={"User-Agent": "SmartIrrigationDashboard/1.0"}
    )
    return urllib.request.urlopen(req, timeout=10)

def parse_iso(ts_str):
    if not ts_str:
        return None
    try:
        return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
    except Exception:
        return None

def load_plants_data():
    if not os.path.exists(PLANTS_FILE):
        return {"active_plant_id": None, "plants": []}
    try:
        with open(PLANTS_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {"active_plant_id": None, "plants": []}

def save_plants_data(data):
    with open(PLANTS_FILE, "w") as f:
        json.dump(data, f, indent=2)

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

@app.route("/")
def index():
    settings = config.load_settings()
    return render_template(
        "index.html",
        channel_id=settings["channel_id"],
        port=config.PORT
    )

@app.route("/api/config")
def get_config():
    settings = config.load_settings()
    read_key = settings["read_api_key"]
    write_key = settings["write_api_key"]
    return jsonify({
        "channel_id": settings["channel_id"],
        "has_read_key": bool(read_key),
        "read_api_key": read_key,
        "write_api_key": write_key,
        "port": config.PORT,
        "cooldown_seconds": COMMAND_COOLDOWN
    })

@app.route("/api/settings", methods=["POST"])
def update_settings():
    data = request.get_json() or {}
    channel_id = data.get("channel_id")
    read_key = data.get("read_api_key")
    write_key = data.get("write_api_key")

    saved = config.save_settings(
        channel_id=channel_id,
        read_api_key=read_key,
        write_api_key=write_key
    )
    return jsonify({
        "success": True,
        "settings": {
            "channel_id": saved["channel_id"],
            "has_read_key": bool(saved["read_api_key"]),
            "has_write_key": bool(saved["write_api_key"])
        },
        "message": "Configuration saved successfully."
    })

# ==========================================
# CROP / TREE MANAGEMENT APIS
# ==========================================
@app.route("/api/plants", methods=["GET"])
def get_plants():
    data = load_plants_data()
    active_id = data.get("active_plant_id")
    active_plant = None
    for p in data.get("plants", []):
        if p.get("id") == active_id:
            active_plant = p
            break
    if not active_plant and data.get("plants"):
        active_plant = data["plants"][0]
        data["active_plant_id"] = active_plant["id"]
        save_plants_data(data)

    return jsonify({
        "success": True,
        "active_plant": active_plant,
        "plants": data.get("plants", [])
    })

@app.route("/api/plants", methods=["POST"])
def add_plant():
    body = request.get_json() or {}
    name = body.get("name", "").strip()
    stage = body.get("stage", "").strip()
    try:
        target_ml = float(body.get("target_ml", 0))
    except (ValueError, TypeError):
        return jsonify({"success": False, "error": "Invalid target mL"}), 400

    pulses_per_ml = float(body.get("pulses_per_ml", 5.88))
    if not name or not stage or target_ml <= 0:
        return jsonify({"success": False, "error": "Name, stage, and positive target mL are required"}), 400

    max_pulses = int(round(target_ml * pulses_per_ml))
    new_id = f"custom-{uuid.uuid4().hex[:8]}"

    new_plant = {
        "id": new_id,
        "name": name,
        "stage": stage,
        "target_ml": target_ml,
        "pulses_per_ml": pulses_per_ml,
        "max_pulses": max_pulses,
        "is_default": False,
        "icon": "fa-tree"
    }

    data = load_plants_data()
    data.setdefault("plants", []).append(new_plant)
    save_plants_data(data)

    return jsonify({"success": True, "plant": new_plant})

@app.route("/api/plants/<plant_id>", methods=["DELETE"])
def delete_plant(plant_id):
    data = load_plants_data()
    original_len = len(data.get("plants", []))
    data["plants"] = [p for p in data.get("plants", []) if p.get("id") != plant_id]

    if len(data["plants"]) == original_len:
        return jsonify({"success": False, "error": "Plant not found"}), 404

    if data.get("active_plant_id") == plant_id:
        data["active_plant_id"] = data["plants"][0]["id"] if data["plants"] else None

    save_plants_data(data)
    return jsonify({"success": True, "message": "Plant deleted successfully"})

@app.route("/api/plants/active", methods=["POST"])
def set_active_plant():
    body = request.get_json() or {}
    plant_id = body.get("plant_id")
    data = load_plants_data()

    matched = False
    for p in data.get("plants", []):
        if p.get("id") == plant_id:
            matched = True
            break

    if not matched:
        return jsonify({"success": False, "error": "Plant ID not found"}), 404

    data["active_plant_id"] = plant_id
    save_plants_data(data)
    return jsonify({"success": True, "active_plant_id": plant_id})

@app.route("/api/plants/dose", methods=["POST"])
def trigger_dose():
    global last_command_time
    now = time.time()
    elapsed = now - last_command_time

    if elapsed < COMMAND_COOLDOWN:
        remaining = round(COMMAND_COOLDOWN - elapsed, 1)
        return jsonify({
            "success": False,
            "cooldown": True,
            "cooldown_remaining": remaining,
            "error": f"ThingSpeak rate limit: Please wait {remaining}s before sending next command."
        }), 429

    body = request.get_json() or {}
    data = load_plants_data()
    active_id = body.get("plant_id") or data.get("active_plant_id")

    selected_plant = None
    for p in data.get("plants", []):
        if p.get("id") == active_id:
            selected_plant = p
            break

    if not selected_plant:
        return jsonify({"success": False, "error": "No active crop/tree found"}), 400

    target_pulses = int(selected_plant.get("max_pulses", 882))
    target_ml = selected_plant.get("target_ml", 150)
    crop_name = selected_plant.get("name", "Unknown")
    stage = selected_plant.get("stage", "Unknown")

    settings = config.load_settings()
    write_key = settings.get("write_api_key")
    if not write_key:
        return jsonify({"success": False, "error": "Write API Key missing. Please configure in Settings."}), 400

    # Send target pulse count directly to Field 8 (e.g. 882)
    try:
        post_params = urllib.parse.urlencode({
            "api_key": write_key,
            "field8": str(target_pulses)
        }).encode("utf-8")

        with make_request("https://api.thingspeak.com/update", data=post_params) as resp:
            resp_text = resp.read().decode("utf-8").strip()

        if resp_text == "0":
            return jsonify({
                "success": False,
                "error": "ThingSpeak rejected the update. Please check Write Key or wait 15s."
            }), 429

        last_command_time = time.time()

        # Log session into irrigation_history.json
        history = load_history_data()
        record = {
            "id": f"irrig-{int(time.time())}",
            "crop_name": crop_name,
            "stage": stage,
            "target_ml": target_ml,
            "target_pulses": target_pulses,
            "trigger": "MANUAL_DOSE",
            "status": "DISPATCHED",
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        history.append(record)
        save_history_data(history)

        return jsonify({
            "success": True,
            "entry_id": resp_text,
            "crop_name": crop_name,
            "stage": stage,
            "target_ml": target_ml,
            "target_pulses": target_pulses,
            "cooldown_seconds": COMMAND_COOLDOWN,
            "message": f"Dosing command ({target_pulses} pulses = {target_ml} mL) sent to ThingSpeak for {crop_name}!"
        })

    except urllib.error.HTTPError as e:
        return jsonify({"success": False, "error": f"ThingSpeak HTTP Error: {e.code}"}), e.code
    except Exception as e:
        return jsonify({"success": False, "error": f"Failed to send dose: {str(e)}"}), 500

# ==========================================
# IRRIGATION HISTORY APIS
# ==========================================
@app.route("/api/history", methods=["GET"])
def get_history():
    history = load_history_data()
    # Most recent first
    reversed_history = list(reversed(history))

    totals_by_crop = {}
    total_water_ml = 0
    for h in history:
        c = h.get("crop_name", "Other")
        vol = h.get("target_ml", 0)
        totals_by_crop[c] = totals_by_crop.get(c, 0) + vol
        total_water_ml += vol

    return jsonify({
        "success": True,
        "history": reversed_history[:50], # latest 50 records
        "summary": {
            "total_sessions": len(history),
            "total_water_liters": round(total_water_ml / 1000.0, 2),
            "totals_by_crop": totals_by_crop
        }
    })

@app.route("/api/history", methods=["DELETE"])
def clear_history():
    save_history_data([])
    return jsonify({"success": True, "message": "Irrigation history cleared"})

# ==========================================
# STATUS & GENERAL PUMP APIS
# ==========================================
@app.route("/api/status")
def get_status():
    settings = config.load_settings()
    channel_id = settings["channel_id"]
    read_key = settings["read_api_key"]

    url = f"https://api.thingspeak.com/channels/{channel_id}/feeds.json?results=50"
    if read_key:
        url += f"&api_key={urllib.parse.quote(read_key)}"

    try:
        with make_request(url) as response:
            data = json.loads(response.read().decode("utf-8"))

        feeds = data.get("feeds", [])
        channel_info = data.get("channel", {})

        latest = {
            "soil_moisture": None,
            "temperature": None,
            "humidity": None,
            "water_flow": None,
            "water_used": None,
            "pump_status": None,
            "irrigation_status": None,
            "last_command": None,
            "sensor_timestamp": None,
            "command_timestamp": None
        }

        history = {
            "timestamps": [],
            "soil_moisture": [],
            "temperature": [],
            "humidity": [],
            "water_flow": [],
            "water_used": [],
            "pump_status": []
        }

        def safe_float(v):
            try:
                return float(v) if v is not None else None
            except (ValueError, TypeError):
                return None

        now_utc = datetime.now(timezone.utc)
        latest_sensor_dt = None

        for feed in feeds:
            ts = feed.get("created_at")
            feed_dt = parse_iso(ts)

            f1 = safe_float(feed.get("field1"))
            f2 = safe_float(feed.get("field2"))
            f3 = safe_float(feed.get("field3"))
            f4 = safe_float(feed.get("field4"))
            f5 = safe_float(feed.get("field5"))
            f6 = safe_float(feed.get("field6"))
            f7 = feed.get("field7")
            f8 = safe_float(feed.get("field8"))

            if f1 is not None or f2 is not None:
                latest_sensor_dt = feed_dt
                latest["sensor_timestamp"] = ts
                latest["soil_moisture"] = f1
                latest["temperature"] = f2
                latest["humidity"] = f3
                latest["water_flow"] = f4
                latest["water_used"] = f5
                latest["pump_status"] = f6
                if f7 is not None and str(f7).strip() != "":
                    latest["irrigation_status"] = str(f7).strip()

                history["timestamps"].append(ts)
                history["soil_moisture"].append(f1)
                history["temperature"].append(f2)
                history["humidity"].append(f3)
                history["water_flow"].append(f4)
                history["water_used"].append(f5)
                history["pump_status"].append(f6)

            if f8 is not None:
                latest["last_command"] = f8
                latest["command_timestamp"] = ts

        device_online = False
        device_status_text = "Offline"
        time_since_str = "Never"

        if latest_sensor_dt:
            diff_sec = (now_utc - latest_sensor_dt).total_seconds()
            if diff_sec <= 90:
                device_online = True
                device_status_text = "Live ESP32"
                time_since_str = f"{int(diff_sec)}s ago"
            elif diff_sec < 3600:
                mins = int(diff_sec // 60)
                device_status_text = f"Offline ({mins}m ago)"
                time_since_str = f"{mins} min ago"
            else:
                hrs = int(diff_sec // 3600)
                device_status_text = f"Offline ({hrs}h ago)"
                time_since_str = f"{hrs} hrs ago"
        else:
            device_status_text = "No Sensor Data"

        cmd = latest.get("last_command")
        if cmd == 0:
            effective_mode = "MANUAL (OFF)"
        elif cmd == 1:
            effective_mode = "MANUAL (ON)"
        elif cmd == 2:
            effective_mode = "AUTO (Dose & Soak)"
        elif cmd and cmd >= 100:
            effective_mode = f"DOSING ({int(cmd)} pulses)"
        else:
            effective_mode = "AUTO (Dose & Soak)"

        return jsonify({
            "success": True,
            "channel": {
                "name": channel_info.get("name", "Smart Irrigation System"),
                "id": channel_id,
                "description": channel_info.get("description", "")
            },
            "device": {
                "online": device_online,
                "status_text": device_status_text,
                "last_seen": time_since_str,
                "sensor_timestamp": latest.get("sensor_timestamp")
            },
            "mode": effective_mode,
            "latest": latest,
            "history": history
        })

    except urllib.error.HTTPError as e:
        if e.code in (401, 404):
            return jsonify({
                "success": False,
                "needs_api_key": True,
                "error": "This ThingSpeak channel is private. Please enter your Read API Key in Settings to display live data."
            }), 401
        return jsonify({
            "success": False,
            "error": f"ThingSpeak HTTP Error: {e.code} - {e.reason}"
        }), e.code
    except urllib.error.URLError as e:
        return jsonify({
            "success": False,
            "error": f"Network Error: Unable to reach ThingSpeak ({e.reason})"
        }), 502
    except Exception as e:
        return jsonify({
            "success": False,
            "error": f"Internal Error: {str(e)}"
        }), 500

@app.route("/api/pump", methods=["POST"])
def pump_control():
    global last_command_time
    now = time.time()
    elapsed = now - last_command_time

    if elapsed < COMMAND_COOLDOWN:
        remaining = round(COMMAND_COOLDOWN - elapsed, 1)
        return jsonify({
            "success": False,
            "cooldown": True,
            "cooldown_remaining": remaining,
            "error": f"ThingSpeak rate limit: Please wait {remaining} seconds before sending another command."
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

    settings = config.load_settings()
    write_key = settings["write_api_key"]

    if not write_key:
        return jsonify({"success": False, "error": "Write API Key is missing. Please configure it in Settings."}), 400

    try:
        post_params = urllib.parse.urlencode({
            "api_key": write_key,
            "field8": str(command)
        }).encode("utf-8")

        with make_request("https://api.thingspeak.com/update", data=post_params) as resp:
            resp_text = resp.read().decode("utf-8").strip()

        if resp_text == "0":
            return jsonify({
                "success": False,
                "error": "ThingSpeak rejected the update. Please check Write Key or wait 15s."
            }), 429

        last_command_time = time.time()
        return jsonify({
            "success": True,
            "entry_id": resp_text,
            "command": command,
            "command_label": command_label,
            "cooldown_seconds": COMMAND_COOLDOWN,
            "message": f"Command '{command_label}' dispatched to ThingSpeak Field 8!"
        })

    except urllib.error.HTTPError as e:
        return jsonify({"success": False, "error": f"ThingSpeak HTTP Error: {e.code}"}), e.code
    except Exception as e:
        return jsonify({"success": False, "error": f"Failed to send command: {str(e)}"}), 500

if __name__ == "__main__":
    current = config.load_settings()
    print(f"==================================================")
    print(f"🌱 Smart Irrigation Dashboard Server Starting")
    print(f"📡 Channel ID: {current['channel_id']}")
    print(f"🌐 Access URL: http://{config.HOST}:{config.PORT}")
    print(f"==================================================")
    app.run(host=config.HOST, port=config.PORT, debug=config.DEBUG)
