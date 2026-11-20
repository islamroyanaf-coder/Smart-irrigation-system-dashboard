import os
import json

# Defaults
DEFAULT_CHANNEL_ID = 3521768
DEFAULT_WRITE_API_KEY = "2Z7N8Q6R030OFF3H"
DEFAULT_READ_API_KEY = ""

# Server Settings
HOST = "127.0.0.1"
PORT = 5050
DEBUG = False

# Path to persistent settings
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(BASE_DIR, "settings.json")

def load_settings():
    settings = {
        "channel_id": DEFAULT_CHANNEL_ID,
        "write_api_key": DEFAULT_WRITE_API_KEY,
        "read_api_key": DEFAULT_READ_API_KEY
    }
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, "r") as f:
                saved = json.load(f)
                if "channel_id" in saved and saved["channel_id"]:
                    try:
                        settings["channel_id"] = int(saved["channel_id"])
                    except (ValueError, TypeError):
                        pass
                if "write_api_key" in saved and saved["write_api_key"]:
                    settings["write_api_key"] = saved["write_api_key"].strip()
                if "read_api_key" in saved:
                    settings["read_api_key"] = saved["read_api_key"].strip()
        except Exception as e:
            print(f"Error loading settings: {e}")
    return settings

def save_settings(channel_id=None, read_api_key=None, write_api_key=None):
    current = load_settings()
    if channel_id:
        try:
            current["channel_id"] = int(channel_id)
        except (ValueError, TypeError):
            pass
    if read_api_key is not None:
        current["read_api_key"] = read_api_key.strip()
    if write_api_key is not None and write_api_key.strip():
        current["write_api_key"] = write_api_key.strip()

    try:
        with open(SETTINGS_FILE, "w") as f:
            json.dump(current, f, indent=2)
    except Exception as e:
        print(f"Error saving settings: {e}")
    return current
