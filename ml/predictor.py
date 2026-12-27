import json
import os
from datetime import datetime

import joblib
import numpy as np

ML_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(ML_DIR, "advisor_model.pkl")
METRICS_PATH = os.path.join(ML_DIR, "metrics.json")

_CACHED_ARTIFACT = None
_CACHED_METRICS = None


def _load_artifact():
    global _CACHED_ARTIFACT
    if _CACHED_ARTIFACT is None and os.path.exists(MODEL_PATH):
        _CACHED_ARTIFACT = joblib.load(MODEL_PATH)
    return _CACHED_ARTIFACT


def _load_metrics():
    global _CACHED_METRICS
    if _CACHED_METRICS is None and os.path.exists(METRICS_PATH):
        try:
            with open(METRICS_PATH, "r") as f:
                _CACHED_METRICS = json.load(f)
        except Exception:
            _CACHED_METRICS = {}
    return _CACHED_METRICS or {}


def _encode_crop(crop_name):
    name = str(crop_name or "").lower()
    return 1 if ("chili" in name or "chilli" in name or "pepper" in name) else 0


def _encode_stage(stage_name):
    s = str(stage_name or "").lower()
    if any(k in s for k in ("ripen", "late", "harvest", "matur")):
        return 2
    if any(k in s for k in ("flower", "mid", "fruit", "pollin")):
        return 1
    return 0


def _stage_field_care_tip(crop_name, stage_code, days_old):
    is_chili = _encode_crop(crop_name) == 1
    crop_lbl = "Chili" if is_chili else "Tomato"
    fruit = "chilies" if is_chili else "tomatoes"
    if stage_code == 0:
        return (
            f"{crop_lbl} Day {days_old} (Early Stage): Remove weeds around the young plants, "
            "make sure rainwater drains away from the roots, and protect small stems from strong wind."
        )
    if stage_code == 1:
        if is_chili:
            return (
                f"Chili Day {days_old} (Flowering Stage): Support heavy branches as chilies grow, "
                "keep good air flow between plants, and watch hot afternoon weather so flowers do not drop."
            )
        return (
            f"Tomato Day {days_old} (Flowering Stage): Tie plants to bamboo sticks or support wires, "
            "keep good air flow around lower leaves, and watch hot afternoon weather so flowers do not fall off."
        )
    return (
        f"{crop_lbl} Day {days_old} (Harvest Stage): Pick ripe {fruit} early in the morning so they stay fresh longer, "
        f"keep top leaves to shade the {fruit} from strong sun, and keep dry straw on the soil."
    )


def _stress_recommendation(class_id, crop_name, stage_code, temp, humidity, et0, rain):
    crop_lbl = "Chili" if _encode_crop(crop_name) == 1 else "Tomato"

    if class_id == 2:
        if stage_code in (1, 2):
            return {
                "severity": "high",
                "headline": "Heat / Flower-Drop Risk",
                "action": (
                    f"Weather is too hot ({temp:.1f}°C). {crop_lbl} flowers may fall off and fruits can get sunburned. "
                    "Cover the soil with dry straw or rice husk to keep roots cool, do not cut top leaves that give shade, "
                    "and do field work in the early morning."
                ),
            }
        return {
            "severity": "high",
            "headline": "Heat Stress Risk",
            "action": (
                f"Weather is very hot ({temp:.1f}°C) for young {crop_lbl} plants. "
                "Put dry straw or rice husk around the soil to keep the roots cool and stop water from drying too fast."
            ),
        }

    if class_id == 3:
        if rain == 1:
            return {
                "severity": "medium",
                "headline": "Wet Soil / Rain Alert",
                "action": (
                    f"It is raining and the soil is already very wet. Keep field water drains clear so extra rainwater "
                    f"flows away and does not harm the {crop_lbl} roots."
                ),
            }
        if temp <= 15.5:
            return {
                "severity": "medium",
                "headline": "Cool Weather Alert",
                "action": (
                    f"Weather is cool ({temp:.1f}°C), so {crop_lbl} plants drink water slowly. "
                    "Do not add extra manual water right now."
                ),
            }
        return {
            "severity": "medium",
            "headline": "Too Much Water in Soil",
            "action": (
                f"The soil is very wet and the air is humid ({humidity:.0f}%). "
                "Make sure water drains well from the field and let the soil dry a little before the next watering."
            ),
        }

    if class_id == 1:
        return {
            "severity": "advisory",
            "headline": "Fast Soil Drying",
            "action": (
                f"Warm and dry air ({temp:.1f}°C, {humidity:.0f}% humidity) is drying the soil quickly. "
                f"Cover the soil around {crop_lbl} plants with dry straw or rice husk to hold moisture."
            ),
        }

    return {
        "severity": "optimal",
        "headline": "Good Field Weather",
        "action": (
            f"Weather is good and comfortable for {crop_lbl} ({temp:.1f}°C, {humidity:.0f}% humidity). "
            "No special action is needed today—just check the field as usual."
        ),
    }


def _estimate_next_irrigation_eta(history_rows, current_moisture, eff_threshold, et0, rain):
    if rain == 1:
        return {"eta_text": "Paused (Rain Veto)", "eta_hours": None, "method": "rain_veto"}
    if current_moisture is None:
        return {"eta_text": "Waiting for telemetry", "eta_hours": None, "method": "no_data"}

    deficit_above_trigger = float(current_moisture) - float(eff_threshold)
    if deficit_above_trigger <= 0.5:
        return {"eta_text": "Due Now (At Trigger)", "eta_hours": 0.0, "method": "at_trigger"}

    # Try estimating real dry-down slope (%/hr) from recent non-pumping history
    observed_rate = None
    if history_rows and len(history_rows) >= 6:
        pts = []
        for r in history_rows[-30:]:
            if r.get("pump_status") in (1, True) or r.get("is_dosing") in (1, True):
                pts = []  # reset window after any watering event
                continue
            ts_str = r.get("timestamp")
            sm = r.get("soil_moisture")
            if ts_str and sm is not None:
                try:
                    dt = datetime.strptime(str(ts_str)[:19], "%Y-%m-%d %H:%M:%S")
                    pts.append((dt.timestamp(), float(sm)))
                except ValueError:
                    pass
        if len(pts) >= 4:
            dt_hours = (pts[-1][0] - pts[0][0]) / 3600.0
            dm = pts[0][1] - pts[-1][1]  # positive if drying
            if dt_hours >= 0.05 and dm > 0.5:
                rate = dm / dt_hours
                if 0.2 <= rate <= 15.0:
                    observed_rate = rate

    # Physics-based Romanenko ET0 dry-down fallback when soil was just watered or flat
    et_rate = max(0.8, min(8.0, float(et0 or 6.0) * 0.45))
    used_rate = observed_rate if observed_rate is not None else et_rate
    method = "observed_curve" if observed_rate is not None else "et0_model"

    eta_hours = round(deficit_above_trigger / used_rate, 1)
    if eta_hours >= 24.0:
        eta_text = "~24+ hrs"
    elif eta_hours < 1.0:
        mins = max(5, int(round(eta_hours * 60)))
        eta_text = f"~{mins} min"
    else:
        eta_text = f"~{eta_hours:.1f} hrs"

    return {"eta_text": eta_text, "eta_hours": eta_hours, "method": method}


def get_ai_field_advisory(
    moisture,
    temp,
    humidity,
    et0,
    rain,
    crop_name="Tomato",
    stage_name="Initial / Seedling",
    days_old=0,
    eff_threshold=30,
    history_rows=None,
):
    """Returns Stage-Aware ML Microclimate Stress prediction, Next-Irrigation ETA, and Stage Care Tip."""
    artifact = _load_artifact()
    metrics = _load_metrics()

    soil_f = float(moisture) if moisture is not None else 50.0
    temp_f = float(temp) if temp is not None else 25.0
    hum_f = float(humidity) if humidity is not None else 60.0
    et0_f = float(et0) if et0 is not None else max(0.0, (0.0018 * ((25.0 + temp_f) ** 2) * (100.0 - hum_f)) / 30.0)
    rain_i = 1 if rain in (True, 1, "1", "true", "True") else 0
    crop_code = _encode_crop(crop_name)
    stage_code = _encode_stage(stage_name)

    if artifact and artifact.get("model") is not None:
        model = artifact["model"]
        X = np.array([[soil_f, temp_f, hum_f, round(et0_f, 2), rain_i, crop_code, stage_code]], dtype=float)
        probs = model.predict_proba(X)[0]
        class_id = int(model.classes_[int(np.argmax(probs))])
        confidence_pct = round(float(np.max(probs)) * 100.0, 1)
        model_source = "RandomForest (Kaggle + Real ESP32)"
    else:
        # Clean deterministic fallback if model.pkl hasn't been trained yet
        from ml.train_advisor import assign_stress_label
        class_id = assign_stress_label(soil_f, temp_f, hum_f, et0_f, rain_i, stage_code)
        confidence_pct = 90.0
        model_source = "FAO-56 Rule Fallback"

    rec = _stress_recommendation(class_id, crop_name, stage_code, temp_f, hum_f, et0_f, rain_i)
    eta = _estimate_next_irrigation_eta(history_rows, moisture, eff_threshold, et0_f, rain_i)
    stage_tip = _stage_field_care_tip(crop_name, stage_code, int(days_old or 0))

    rf_metrics = (metrics.get("model_comparison") or {}).get("RandomForest") or {}
    return {
        "stress_class_id": class_id,
        "stress_label": rec["headline"],
        "severity": rec["severity"],
        "confidence_pct": confidence_pct,
        "field_action": rec["action"],
        "stage_care_tip": stage_tip,
        "next_irrigation_eta": eta["eta_text"],
        "next_irrigation_hours": eta["eta_hours"],
        "eta_method": eta["method"],
        "model_source": model_source,
        "real_test_accuracy": rf_metrics.get("real_esp32_test_accuracy"),
        "kaggle_test_accuracy": rf_metrics.get("kaggle_test_accuracy"),
    }
