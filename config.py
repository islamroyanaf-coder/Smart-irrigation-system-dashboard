import os
import json

# Defaults
DEFAULT_DEVICE_TOKEN = "irrigation_secret_2026"
DEFAULT_SYNC_INTERVAL = 3  # seconds (High-speed real-time dashboard)

# Server Settings - 0.0.0.0 allows ESP32 on home Wi-Fi and Cloud servers to connect
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", 5050))
DEBUG = False

# XAMPP MySQL Live Dual-Write Configuration
XAMPP_MYSQL_ENABLED = os.environ.get("XAMPP_MYSQL_ENABLED", "1") == "1"
XAMPP_MYSQL_HOST = os.environ.get("XAMPP_MYSQL_HOST", "127.0.0.1")
XAMPP_MYSQL_PORT = int(os.environ.get("XAMPP_MYSQL_PORT", 3306))
XAMPP_MYSQL_USER = os.environ.get("XAMPP_MYSQL_USER", "root")
XAMPP_MYSQL_PASSWORD = os.environ.get("XAMPP_MYSQL_PASSWORD", "")
XAMPP_MYSQL_DATABASE = os.environ.get("XAMPP_MYSQL_DATABASE", "smart_irrigation")
XAMPP_MYSQL_SOCKET = os.environ.get(
    "XAMPP_MYSQL_SOCKET", "/Applications/XAMPP/xamppfiles/var/mysql/mysql.sock"
)

# ThingSpeak Cloud Mirroring (Background upload from Hub, respects 15s Free Tier limit)
THINGSPEAK_ENABLED = os.environ.get("THINGSPEAK_ENABLED", "1") == "1"
THINGSPEAK_CHANNEL_ID = os.environ.get("THINGSPEAK_CHANNEL_ID", "3521768")
THINGSPEAK_WRITE_API_KEY = os.environ.get("THINGSPEAK_WRITE_API_KEY", "2Z7N8Q6R030OFF3H")
THINGSPEAK_MIN_INTERVAL_SEC = int(os.environ.get("THINGSPEAK_MIN_INTERVAL_SEC", 16))

# Path to persistent settings
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(BASE_DIR, "settings.json")

def load_settings():
    settings = {
        "device_token": DEFAULT_DEVICE_TOKEN,
        "sync_interval_seconds": DEFAULT_SYNC_INTERVAL,
        "latitude": None,
        "longitude": None,
        "ntfy_enabled": True,
        "ntfy_topic": ""
    }
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, "r") as f:
                saved = json.load(f)
                if "device_token" in saved and saved["device_token"]:
                    settings["device_token"] = str(saved["device_token"]).strip()
                if "sync_interval_seconds" in saved:
                    try:
                        settings["sync_interval_seconds"] = max(1, int(saved["sync_interval_seconds"]))
                    except (ValueError, TypeError):
                        pass
                if "latitude" in saved and saved["latitude"] is not None:
                    try:
                        settings["latitude"] = float(saved["latitude"])
                    except (ValueError, TypeError):
                        pass
                if "longitude" in saved and saved["longitude"] is not None:
                    try:
                        settings["longitude"] = float(saved["longitude"])
                    except (ValueError, TypeError):
                        pass
                if "ntfy_enabled" in saved:
                    settings["ntfy_enabled"] = bool(saved["ntfy_enabled"])
                if "ntfy_topic" in saved and saved["ntfy_topic"] is not None:
                    settings["ntfy_topic"] = str(saved["ntfy_topic"]).strip()
        except Exception as e:
            print(f"Error loading settings: {e}")
    return settings

def save_settings(device_token=None, sync_interval_seconds=None, latitude=None, longitude=None, ntfy_enabled=None, ntfy_topic=None):
    current = load_settings()
    if device_token is not None and device_token.strip():
        current["device_token"] = device_token.strip()
    if sync_interval_seconds is not None:
        try:
            current["sync_interval_seconds"] = max(1, int(sync_interval_seconds))
        except (ValueError, TypeError):
            pass
    if latitude is not None:
        try:
            current["latitude"] = float(latitude) if latitude != "" else None
        except (ValueError, TypeError):
            pass
    if longitude is not None:
        try:
            current["longitude"] = float(longitude) if longitude != "" else None
        except (ValueError, TypeError):
            pass
    if ntfy_enabled is not None:
        current["ntfy_enabled"] = bool(ntfy_enabled)
    if ntfy_topic is not None:
        current["ntfy_topic"] = str(ntfy_topic).strip()

    try:
        with open(SETTINGS_FILE, "w") as f:
            json.dump(current, f, indent=2)
    except Exception as e:
        print(f"Error saving settings: {e}")
    return current
