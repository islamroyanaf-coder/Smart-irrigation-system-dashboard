import os
import json
import time
from datetime import datetime, timezone
import urllib.request
import urllib.parse
import urllib.error
from flask import Flask, render_template, request, jsonify
import config

app = Flask(__name__)

# Track pump command cooldown (ThingSpeak free tier limit: 15s)
last_command_time = 0
COMMAND_COOLDOWN = 15.0

def make_request(url, data=None):
    """Helper to perform HTTP requests using standard urllib with headers."""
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
        # e.g. 2026-11-19T16:42:10Z
        return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
    except Exception:
        return None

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

            f1 = safe_float(feed.get("field1")) # Soil Moisture (%)
            f2 = safe_float(feed.get("field2")) # Temperature (°C)
            f3 = safe_float(feed.get("field3")) # Humidity (%)
            f4 = safe_float(feed.get("field4")) # Water Flow (L/min)
            f5 = safe_float(feed.get("field5")) # Water Used (L)
            f6 = safe_float(feed.get("field6")) # Pump Status (1=ON, 0=OFF)
            f7 = feed.get("field7")              # Field 7 (Raw ADC or Mode)
            f8 = safe_float(feed.get("field8")) # Field 8 (Command)

            # Check if this feed came from ESP32 sensors (at least f1 or f2 present)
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

                # Add sensor data points to history for charts
                history["timestamps"].append(ts)
                history["soil_moisture"].append(f1)
                history["temperature"].append(f2)
                history["humidity"].append(f3)
                history["water_flow"].append(f4)
                history["water_used"].append(f5)
                history["pump_status"].append(f6)

            # Track last command sent to Field 8
            if f8 is not None:
                latest["last_command"] = f8
                latest["command_timestamp"] = ts

        # Determine online / offline status of physical ESP32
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
                time_since_str = f"{hrs} hrs ago ({latest['sensor_timestamp'][:10]})"
        else:
            device_status_text = "No Sensor Data"

        # Determine active mode:
        # If Field 8 is 0 or 1 -> Commanded to MANUAL
        # If Field 8 is 2 -> Commanded to AUTO
        cmd = latest.get("last_command")
        if cmd == 0:
            effective_mode = "MANUAL (OFF)"
        elif cmd == 1:
            effective_mode = "MANUAL (ON)"
        elif cmd == 2:
            effective_mode = "AUTO"
        else:
            effective_mode = "AUTO"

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

    if command not in (0, 1, 2):
        return jsonify({"success": False, "error": "Command must be 1 (ON), 0 (OFF), or 2 (AUTO)"}), 400

    labels = {1: "FORCE PUMP ON", 0: "FORCE PUMP OFF", 2: "RESUME AUTO MODE"}
    command_label = labels.get(command, "UNKNOWN")

    settings = config.load_settings()
    write_key = settings["write_api_key"]

    if not write_key:
        return jsonify({"success": False, "error": "Write API Key is missing. Please configure it in Settings."}), 400

    # Send update to ThingSpeak Field 8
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
                "error": "ThingSpeak rejected the update. Please check that your Write API Key is valid or wait 15s."
            }), 429

        last_command_time = time.time()
        return jsonify({
            "success": True,
            "entry_id": resp_text,
            "command": command,
            "command_label": command_label,
            "cooldown_seconds": COMMAND_COOLDOWN,
            "message": f"Command '{command_label}' sent to ThingSpeak Field 8! ESP32 will execute it on next read cycle."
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
