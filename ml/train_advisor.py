import csv
import json
import os
import sqlite3
from datetime import datetime, timezone

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ML_DIR = os.path.dirname(os.path.abspath(__file__))
KAGGLE_CSV = os.path.join(ML_DIR, "data", "cropdata_updated.csv")
SQLITE_DB = os.path.join(BASE_DIR, "data", "irrigation.db")
MODEL_PATH = os.path.join(ML_DIR, "advisor_model.pkl")
METRICS_PATH = os.path.join(ML_DIR, "metrics.json")

FEATURE_NAMES = [
    "soil_moisture",
    "temperature",
    "humidity",
    "et0",
    "rain",
    "crop_code",
    "stage_code",
]

CLASS_LABELS = {
    0: "Optimal Field Climate",
    1: "High Evaporative Demand",
    2: "Heat / Blossom-Drop Stress",
    3: "Cold / Wet-Root Stress",
}

STAGE_MAP = {
    "germination": 0,
    "seedling stage": 0,
    "vegetative growth / root or tuber development": 0,
    "flowering": 1,
    "pollination": 1,
    "fruit/grain/bulb formation": 1,
    "maturation": 2,
    "harvest": 2,
}


def compute_et0(temp, hum):
    return max(0.0, (0.0018 * ((25.0 + temp) ** 2) * (100.0 - hum)) / 30.0)


def assign_stress_label(soil, temp, hum, et0, rain, stage_code):
    """
    Stage-aware FAO-56 microclimate stress labeler for open-field Tomato & Chili:
      2 = Heat / Blossom-Drop Stress (stage-amplified in Flowering/Ripening)
      3 = Cold / Wet-Root Stress (cool soil uptake or prolonged rain/saturation)
      1 = High Evaporative Demand (elevated Romanenko ET0)
      0 = Optimal Field Climate
    """
    # Heat / Blossom-Drop Stress (Tomato & Chili flowers drop >= 32C)
    if stage_code in (1, 2):
        if temp >= 32.0 or (temp >= 30.0 and et0 >= 10.5):
            return 2
    else:
        if temp >= 34.0 or (temp >= 32.0 and soil <= 32.0):
            return 2

    # Cold / Wet-Root Stress
    if temp <= 15.5 or (rain == 1 and soil >= 65.0) or (soil >= 82.0 and hum >= 75.0):
        return 3

    # High Evaporative Demand
    if et0 >= 8.0 or (temp >= 29.0 and hum <= 48.0):
        return 1

    return 0


def load_kaggle_tomato_chili(csv_path):
    X, y = [], []
    if not os.path.exists(csv_path):
        return np.empty((0, 7)), np.empty((0,), dtype=int)

    with open(csv_path, "r", encoding="utf-8", errors="ignore") as f:
        for row in csv.DictReader(f):
            crop = (row.get("crop ID") or "").strip().lower()
            if crop not in ("tomato", "chilli", "chili"):
                continue
            try:
                soil = float(row["MOI"])
                temp = float(row["temp"])
                hum = float(row["humidity"])
            except (KeyError, ValueError, TypeError):
                continue

            stage_raw = (row.get("Seedling Stage") or "").strip().lower()
            stage_code = STAGE_MAP.get(stage_raw, 0)
            crop_code = 0 if crop == "tomato" else 1
            et0 = compute_et0(temp, hum)
            rain = 1 if (hum >= 86.0 and soil >= 72.0 and temp <= 26.0) else 0
            label = assign_stress_label(soil, temp, hum, et0, rain, stage_code)
            X.append([soil, temp, hum, round(et0, 2), rain, crop_code, stage_code])
            y.append(label)

    return np.array(X, dtype=float), np.array(y, dtype=int)


def generate_rain_and_edge_cases(n_samples=800, seed=42):
    """Physics-grounded edge cases for Rain Veto & cold/wet/heatwave regimes."""
    rng = np.random.default_rng(seed)
    X, y = [], []
    for i in range(n_samples):
        regime = i % 4
        crop_code = int(rng.integers(0, 2))
        stage_code = int(rng.integers(0, 3))

        if regime == 0:  # Rainy / Wet-root field event
            temp = float(rng.uniform(16.0, 27.0))
            hum = float(rng.uniform(76.0, 96.0))
            soil = float(rng.uniform(62.0, 96.0))
            rain = 1
        elif regime == 1:  # Cold night / morning stress
            temp = float(rng.uniform(10.0, 15.8))
            hum = float(rng.uniform(55.0, 92.0))
            soil = float(rng.uniform(25.0, 85.0))
            rain = int(rng.choice([0, 1], p=[0.7, 0.3]))
        elif regime == 2:  # Heatwave / Blossom-drop stress
            temp = float(rng.uniform(31.5, 42.0))
            hum = float(rng.uniform(20.0, 55.0))
            soil = float(rng.uniform(12.0, 60.0))
            rain = 0
        else:  # High evaporative demand (warm dry afternoon)
            temp = float(rng.uniform(28.5, 31.8))
            hum = float(rng.uniform(28.0, 50.0))
            soil = float(rng.uniform(20.0, 68.0))
            rain = 0

        et0 = compute_et0(temp, hum)
        label = assign_stress_label(soil, temp, hum, et0, rain, stage_code)
        # Add realistic DHT11/capacitive sensor jitter to inputs
        noisy_soil = float(np.clip(soil + rng.normal(0, 1.5), 0.0, 100.0))
        noisy_temp = float(np.clip(temp + rng.normal(0, 0.5), 5.0, 50.0))
        noisy_hum = float(np.clip(hum + rng.normal(0, 1.5), 10.0, 100.0))
        noisy_et0 = round(compute_et0(noisy_temp, noisy_hum), 2)
        X.append([noisy_soil, noisy_temp, noisy_hum, noisy_et0, rain, crop_code, stage_code])
        y.append(label)

    return np.array(X, dtype=float), np.array(y, dtype=int)


def load_real_esp32_telemetry(db_path, max_rows=2000):
    """Loads chronological real ESP32 readings from SQLite for fine-tuning + held-out real evaluation."""
    if not os.path.exists(db_path):
        return np.empty((0, 7)), np.empty((0,), dtype=int)

    conn = sqlite3.connect(db_path)
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(telemetry)").fetchall()}
        has_rain = "rain" in cols
        query = (
            "SELECT soil_moisture, temperature, humidity"
            + (", rain" if has_rain else ", 0")
            + " FROM telemetry WHERE temperature > 0 AND humidity > 0 ORDER BY id ASC"
        )
        rows = conn.execute(query).fetchall()
    finally:
        conn.close()

    if not rows:
        return np.empty((0, 7)), np.empty((0,), dtype=int)

    # Evenly subsample chronologically so we capture full temporal variation
    step = max(1, len(rows) // max_rows)
    sampled = rows[::step][:max_rows]

    X, y = [], []
    for soil, temp, hum, rain in sampled:
        soil_f = float(soil or 0.0)
        temp_f = float(temp or 0.0)
        hum_f = float(hum or 0.0)
        rain_i = 1 if rain else 0
        et0 = compute_et0(temp_f, hum_f)
        crop_code = 0   # Real prototype crop: Tomato
        stage_code = 0  # Initial / Seedling
        label = assign_stress_label(soil_f, temp_f, hum_f, et0, rain_i, stage_code)
        X.append([soil_f, temp_f, hum_f, round(et0, 2), rain_i, crop_code, stage_code])
        y.append(label)

    return np.array(X, dtype=float), np.array(y, dtype=int)


def train_and_save():
    X_kag, y_kag = load_kaggle_tomato_chili(KAGGLE_CSV)
    X_syn, y_syn = generate_rain_and_edge_cases(800, seed=42)
    X_real, y_real = load_real_esp32_telemetry(SQLITE_DB, max_rows=2000)

    # Stratified split on Kaggle data (80% train, 20% unseen Kaggle test)
    X_kag_tr, X_kag_te, y_kag_tr, y_kag_te = train_test_split(
        X_kag, y_kag, test_size=0.20, random_state=42, stratify=y_kag
    )

    # Chronological 70/30 split on Real ESP32 telemetry (zero temporal leakage!)
    real_split = int(len(X_real) * 0.70)
    X_real_tr, y_real_tr = X_real[:real_split], y_real[:real_split]
    X_real_te, y_real_te = X_real[real_split:], y_real[real_split:]

    # Combine training data (with higher weight on real ESP32 calibration samples)
    X_train = np.vstack([X_kag_tr, X_syn, X_real_tr]) if len(X_real_tr) else np.vstack([X_kag_tr, X_syn])
    y_train = np.concatenate([y_kag_tr, y_syn, y_real_tr]) if len(y_real_tr) else np.concatenate([y_kag_tr, y_syn])
    sample_weights = np.concatenate([
        np.ones(len(X_kag_tr)),
        np.ones(len(X_syn)),
        np.full(len(X_real_tr), 2.0),
    ]) if len(X_real_tr) else np.ones(len(X_train))

    models = {
        "RandomForest": RandomForestClassifier(
            n_estimators=120, max_depth=12, min_samples_leaf=2, random_state=42, n_jobs=-1
        ),
        "DecisionTree": DecisionTreeClassifier(max_depth=10, random_state=42),
        "LogisticRegression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=42)),
    }

    comparison = {}
    best_rf = None

    for name, clf in models.items():
        if name == "LogisticRegression":
            clf.fit(X_train, y_train, logisticregression__sample_weight=sample_weights)
        else:
            clf.fit(X_train, y_train, sample_weight=sample_weights)

        pred_kag = clf.predict(X_kag_te)
        kag_acc = round(float(accuracy_score(y_kag_te, pred_kag)), 4)
        kag_f1 = round(float(f1_score(y_kag_te, pred_kag, average="macro")), 4)

        real_acc = None
        if len(X_real_te):
            pred_real = clf.predict(X_real_te)
            real_acc = round(float(accuracy_score(y_real_te, pred_real)), 4)

        comparison[name] = {
            "kaggle_test_accuracy": kag_acc,
            "kaggle_test_macro_f1": kag_f1,
            "real_esp32_test_accuracy": real_acc,
        }
        if name == "RandomForest":
            best_rf = clf

    rf_pred_kag = best_rf.predict(X_kag_te)
    cm_kag = confusion_matrix(y_kag_te, rf_pred_kag, labels=[0, 1, 2, 3]).tolist()
    feat_imp = {
        fname: round(float(imp), 4)
        for fname, imp in zip(FEATURE_NAMES, best_rf.feature_importances_)
    }

    artifact = {
        "model": best_rf,
        "feature_names": FEATURE_NAMES,
        "class_labels": CLASS_LABELS,
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }
    joblib.dump(artifact, MODEL_PATH)

    metrics = {
        "trained_at": artifact["trained_at"],
        "dataset_counts": {
            "kaggle_tomato_chilli_total": int(len(X_kag)),
            "kaggle_train": int(len(X_kag_tr)),
            "kaggle_test": int(len(X_kag_te)),
            "synthetic_edge_cases": int(len(X_syn)),
            "real_esp32_train": int(len(X_real_tr)),
            "real_esp32_heldout_test": int(len(X_real_te)),
        },
        "model_comparison": comparison,
        "selected_model": "RandomForest",
        "feature_importance": feat_imp,
        "kaggle_confusion_matrix_0_1_2_3": cm_kag,
    }
    with open(METRICS_PATH, "w") as f:
        json.dump(metrics, f, indent=2)

    print("=== AI Field Advisor Training Complete ===")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    train_and_save()
