import sqlite3
import os
import time
from datetime import datetime, timezone
import config

try:
    import pymysql
except ImportError:
    pymysql = None

DB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
DEFAULT_DB_PATH = os.path.join(DB_DIR, "irrigation.db")
DB_PATH = DEFAULT_DB_PATH


def _should_sync_mysql():
    """Returns True only when live XAMPP sync is enabled and not using a temporary test DB."""
    return (
        getattr(config, "XAMPP_MYSQL_ENABLED", False)
        and DB_PATH == DEFAULT_DB_PATH
        and pymysql is not None
    )


def _to_mysql_dt(val):
    if not val:
        return None
    s = str(val).strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return s[:19]


def get_mysql_connection(use_db=True):
    """Connects to XAMPP MySQL over TCP, falling back to the XAMPP Unix socket if needed."""
    if pymysql is None:
        return None
    kwargs = {
        "user": config.XAMPP_MYSQL_USER,
        "password": config.XAMPP_MYSQL_PASSWORD,
        "charset": "utf8mb4",
        "connect_timeout": 2,
        "read_timeout": 5,
        "write_timeout": 5,
        "autocommit": False,
    }
    if use_db:
        kwargs["database"] = config.XAMPP_MYSQL_DATABASE

    try:
        return pymysql.connect(
            host=config.XAMPP_MYSQL_HOST,
            port=config.XAMPP_MYSQL_PORT,
            **kwargs,
        )
    except Exception:
        socket_path = getattr(config, "XAMPP_MYSQL_SOCKET", "")
        if socket_path and os.path.exists(socket_path):
            return pymysql.connect(unix_socket=socket_path, **kwargs)
        raise


def init_mysql_db():
    """Ensures the XAMPP smart_irrigation database and tables exist."""
    if not _should_sync_mysql():
        return
    try:
        conn = get_mysql_connection(use_db=False)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"CREATE DATABASE IF NOT EXISTS `{config.XAMPP_MYSQL_DATABASE}` "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
                cur.execute(f"USE `{config.XAMPP_MYSQL_DATABASE}`")
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS `telemetry` (
                        `id` INT NOT NULL AUTO_INCREMENT,
                        `timestamp` DATETIME NULL DEFAULT CURRENT_TIMESTAMP,
                        `soil_moisture` DOUBLE NULL,
                        `soil_raw` INT NULL,
                        `temperature` DOUBLE NULL,
                        `humidity` DOUBLE NULL,
                        `flow_rate` DOUBLE NULL,
                        `total_water` DOUBLE NULL,
                        `pump_status` TINYINT NULL,
                        `control_mode` VARCHAR(32) NULL,
                        `is_dosing` TINYINT NULL,
                        `rain` TINYINT DEFAULT 0,
                        `et0` DOUBLE DEFAULT 6.0,
                        `et_factor` DOUBLE DEFAULT 1.0,
                        `effective_threshold` INT DEFAULT 30,
                        `auto_reason` VARCHAR(64) DEFAULT '',
                        PRIMARY KEY (`id`),
                        KEY `idx_telemetry_time` (`timestamp`)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """)
                for col_name, col_def in [
                    ("rain", "TINYINT DEFAULT 0"),
                    ("et0", "DOUBLE DEFAULT 6.0"),
                    ("et_factor", "DOUBLE DEFAULT 1.0"),
                    ("effective_threshold", "INT DEFAULT 30"),
                    ("auto_reason", "VARCHAR(64) DEFAULT ''"),
                ]:
                    cur.execute("SHOW COLUMNS FROM `telemetry` LIKE %s", (col_name,))
                    if not cur.fetchone():
                        cur.execute(f"ALTER TABLE `telemetry` ADD COLUMN `{col_name}` {col_def}")
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS `device_commands` (
                        `id` INT NOT NULL AUTO_INCREMENT,
                        `action` VARCHAR(64) NOT NULL,
                        `pulses` INT DEFAULT 0,
                        `target_ml` DOUBLE DEFAULT 0,
                        `crop_name` VARCHAR(128) DEFAULT '',
                        `stage` VARCHAR(128) DEFAULT '',
                        `status` VARCHAR(32) DEFAULT 'PENDING',
                        `created_at` DATETIME NULL DEFAULT CURRENT_TIMESTAMP,
                        `executed_at` DATETIME NULL,
                        PRIMARY KEY (`id`),
                        KEY `idx_commands_status` (`status`)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """)
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS `plants` (
                        `id` VARCHAR(128) NOT NULL,
                        `name` VARCHAR(128) NOT NULL,
                        `stage` VARCHAR(128) NOT NULL,
                        `min_day` INT DEFAULT 0,
                        `max_day` INT NULL,
                        `planting_date` VARCHAR(16) NULL,
                        `target_ml` DOUBLE NOT NULL,
                        `pulses_per_ml` DOUBLE NOT NULL,
                        `max_pulses` INT NOT NULL,
                        `is_default` TINYINT(1) DEFAULT 0,
                        `is_active` TINYINT(1) DEFAULT 0,
                        `icon` VARCHAR(64) DEFAULT '',
                        `created_at` DATETIME NULL,
                        PRIMARY KEY (`id`)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """)
                for col_name, col_def in [
                    ("min_day", "INT DEFAULT 0"),
                    ("max_day", "INT NULL"),
                    ("planting_date", "VARCHAR(16) NULL"),
                ]:
                    cur.execute("SHOW COLUMNS FROM `plants` LIKE %s", (col_name,))
                    if not cur.fetchone():
                        cur.execute(f"ALTER TABLE `plants` ADD COLUMN `{col_name}` {col_def}")
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS `irrigation_history` (
                        `row_id` INT NOT NULL AUTO_INCREMENT,
                        `session_id` VARCHAR(64) NOT NULL,
                        `crop_name` VARCHAR(128) DEFAULT '',
                        `stage` VARCHAR(128) DEFAULT '',
                        `target_ml` DOUBLE DEFAULT 0,
                        `target_pulses` INT DEFAULT 0,
                        `duration_seconds` DOUBLE DEFAULT 0,
                        `actual_duration_seconds` DOUBLE DEFAULT 0,
                        `trigger_mode` VARCHAR(64) DEFAULT '',
                        `status` VARCHAR(64) DEFAULT '',
                        `timestamp` DATETIME NULL,
                        PRIMARY KEY (`row_id`),
                        KEY `idx_irrig_hist_time` (`timestamp`)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """)
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS `sensor_alerts` (
                        `id` INT NOT NULL AUTO_INCREMENT,
                        `timestamp` DATETIME NULL DEFAULT CURRENT_TIMESTAMP,
                        `sensor_key` VARCHAR(64) NOT NULL,
                        `sensor_name` VARCHAR(128) NOT NULL,
                        `severity` VARCHAR(32) DEFAULT 'critical',
                        `message` TEXT NULL,
                        `acknowledged` TINYINT(1) DEFAULT 0,
                        PRIMARY KEY (`id`),
                        KEY `idx_alerts_time` (`timestamp`)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """)
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        print(f"[XAMPP MySQL] Warning: Could not initialize MySQL DB: {e}")


def _mirror_mysql(fn):
    """Executes a MySQL mirroring callback safely so SQLite never fails if XAMPP is stopped."""
    if not _should_sync_mysql():
        return
    try:
        conn = get_mysql_connection(use_db=True)
        try:
            with conn.cursor() as cur:
                fn(cur)
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        print(f"[XAMPP MySQL] Sync warning: {e}")


def get_connection():
    os.makedirs(DB_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    try:
        with conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS telemetry (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    soil_moisture REAL,
                    soil_raw INTEGER,
                    temperature REAL,
                    humidity REAL,
                    flow_rate REAL,
                    total_water REAL,
                    pump_status INTEGER,
                    control_mode TEXT,
                    is_dosing INTEGER,
                    rain INTEGER DEFAULT 0,
                    et0 REAL DEFAULT 6.0,
                    et_factor REAL DEFAULT 1.0,
                    effective_threshold INTEGER DEFAULT 30,
                    auto_reason TEXT DEFAULT ''
                )
            """)
            existing_cols = {
                row[1] for row in conn.execute("PRAGMA table_info(telemetry)").fetchall()
            }
            for col_name, col_def in [
                ("rain", "INTEGER DEFAULT 0"),
                ("et0", "REAL DEFAULT 6.0"),
                ("et_factor", "REAL DEFAULT 1.0"),
                ("effective_threshold", "INTEGER DEFAULT 30"),
                ("auto_reason", "TEXT DEFAULT ''"),
            ]:
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE telemetry ADD COLUMN {col_name} {col_def}")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS device_commands (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action TEXT NOT NULL,
                    pulses INTEGER DEFAULT 0,
                    target_ml REAL DEFAULT 0,
                    crop_name TEXT DEFAULT '',
                    stage TEXT DEFAULT '',
                    status TEXT DEFAULT 'PENDING',
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    executed_at DATETIME
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sensor_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    sensor_key TEXT NOT NULL,
                    sensor_name TEXT NOT NULL,
                    severity TEXT DEFAULT 'critical',
                    message TEXT,
                    acknowledged INTEGER DEFAULT 0
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_telemetry_time ON telemetry(timestamp)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_commands_status ON device_commands(status)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_alerts_time ON sensor_alerts(timestamp)")
    finally:
        conn.close()

    init_mysql_db()

def save_telemetry(
    moisture=0.0,
    raw=0,
    temp=0.0,
    hum=0.0,
    flow=0.0,
    total=0.0,
    pump=0,
    mode="AUTO",
    dosing=0,
    rain=0,
    et0=6.0,
    et_factor=1.0,
    effective_threshold=30,
    auto_reason="",
    **kwargs,
):
    if "humidity" in kwargs and not hum:
        hum = kwargs["humidity"]
    if "soil_moisture" in kwargs and not moisture:
        moisture = kwargs["soil_moisture"]
    if "soil_raw" in kwargs and not raw:
        raw = kwargs["soil_raw"]
    if "temperature" in kwargs and not temp:
        temp = kwargs["temperature"]
    if "flow_rate" in kwargs and not flow:
        flow = kwargs["flow_rate"]
    if "total_water" in kwargs and not total:
        total = kwargs["total_water"]
    if "pump_status" in kwargs and not pump:
        pump = kwargs["pump_status"]
    if "control_mode" in kwargs and mode == "AUTO":
        mode = kwargs["control_mode"]
    if "is_dosing" in kwargs and not dosing:
        dosing = kwargs["is_dosing"]

    rain_val = 1 if rain in (True, 1, "1", "true", "True") else 0
    et0_val = float(et0 or 0.0)
    et_factor_val = float(et_factor or 1.0)
    eff_thr_val = int(effective_threshold or 30)
    reason_val = str(auto_reason or "")[:64]

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    inserted_id = None
    conn = get_connection()
    try:
        with conn:
            cursor = conn.execute("""
                INSERT INTO telemetry 
                (timestamp, soil_moisture, soil_raw, temperature, humidity, flow_rate, total_water,
                 pump_status, control_mode, is_dosing, rain, et0, et_factor, effective_threshold, auto_reason)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (now_utc, moisture, raw, temp, hum, flow, total, pump, mode, dosing,
                  rain_val, et0_val, et_factor_val, eff_thr_val, reason_val))
            inserted_id = cursor.lastrowid
            
            # Keep latest 20,000 data points in SQLite
            conn.execute("""
                DELETE FROM telemetry 
                WHERE id <= (SELECT id FROM telemetry ORDER BY id DESC LIMIT 1 OFFSET 20000)
            """)
    finally:
        conn.close()

    def _write_mysql(cur):
        cur.execute("""
            INSERT INTO `telemetry`
            (`id`, `timestamp`, `soil_moisture`, `soil_raw`, `temperature`, `humidity`, `flow_rate`, `total_water`,
             `pump_status`, `control_mode`, `is_dosing`, `rain`, `et0`, `et_factor`, `effective_threshold`, `auto_reason`)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                `timestamp` = VALUES(`timestamp`),
                `soil_moisture` = VALUES(`soil_moisture`),
                `soil_raw` = VALUES(`soil_raw`),
                `temperature` = VALUES(`temperature`),
                `humidity` = VALUES(`humidity`),
                `flow_rate` = VALUES(`flow_rate`),
                `total_water` = VALUES(`total_water`),
                `pump_status` = VALUES(`pump_status`),
                `control_mode` = VALUES(`control_mode`),
                `is_dosing` = VALUES(`is_dosing`),
                `rain` = VALUES(`rain`),
                `et0` = VALUES(`et0`),
                `et_factor` = VALUES(`et_factor`),
                `effective_threshold` = VALUES(`effective_threshold`),
                `auto_reason` = VALUES(`auto_reason`)
        """, (inserted_id, now_utc, moisture, raw, temp, hum, flow, total, pump, mode, dosing,
              rain_val, et0_val, et_factor_val, eff_thr_val, reason_val))

    _mirror_mysql(_write_mysql)

def get_latest_telemetry():
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, timestamp, soil_moisture, soil_raw, temperature, humidity, 
                   flow_rate, total_water, pump_status, control_mode, is_dosing,
                   rain, et0, et_factor, effective_threshold, auto_reason
            FROM telemetry 
            ORDER BY id DESC LIMIT 1
        """)
        row = cursor.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()

def get_telemetry_history(limit=50):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, timestamp, soil_moisture, soil_raw, temperature, humidity, 
                   flow_rate, total_water, pump_status, control_mode, is_dosing,
                   rain, et0, et_factor, effective_threshold, auto_reason
            FROM telemetry 
            ORDER BY id DESC LIMIT ?
        """, (limit,))
        rows = cursor.fetchall()
        return [dict(r) for r in reversed(rows)]
    finally:
        conn.close()

def queue_command(action, pulses=0, target_ml=0, crop_name="", stage=""):
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    cmd_id = None
    conn = get_connection()
    try:
        with conn:
            conn.execute("UPDATE device_commands SET status = 'SUPERSEDED' WHERE status = 'PENDING'")
            cursor = conn.execute("""
                INSERT INTO device_commands (action, pulses, target_ml, crop_name, stage, status, created_at)
                VALUES (?, ?, ?, ?, ?, 'PENDING', ?)
            """, (action, pulses, target_ml, crop_name, stage, now_utc))
            cmd_id = cursor.lastrowid
    finally:
        conn.close()

    def _write_mysql(cur):
        cur.execute("UPDATE `device_commands` SET `status` = 'SUPERSEDED' WHERE `status` = 'PENDING'")
        cur.execute("""
            INSERT INTO `device_commands` (`id`, `action`, `pulses`, `target_ml`, `crop_name`, `stage`, `status`, `created_at`)
            VALUES (%s, %s, %s, %s, %s, %s, 'PENDING', %s)
            ON DUPLICATE KEY UPDATE
                `action` = VALUES(`action`),
                `pulses` = VALUES(`pulses`),
                `target_ml` = VALUES(`target_ml`),
                `crop_name` = VALUES(`crop_name`),
                `stage` = VALUES(`stage`),
                `status` = 'PENDING',
                `created_at` = VALUES(`created_at`)
        """, (cmd_id, action, pulses, target_ml, crop_name, stage, now_utc))

    _mirror_mysql(_write_mysql)
    return cmd_id

def get_and_consume_pending_command():
    conn = get_connection()
    cmd = None
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, action, pulses, target_ml, crop_name, stage 
            FROM device_commands 
            WHERE status = 'PENDING' 
            ORDER BY id ASC LIMIT 1
        """)
        row = cursor.fetchone()
        if row:
            cmd = dict(row)
            with conn:
                conn.execute("""
                    UPDATE device_commands 
                    SET status = 'SENT', executed_at = ? 
                    WHERE id = ?
                """, (now_utc, cmd["id"]))
    finally:
        conn.close()

    if cmd:
        def _update_mysql(cur):
            cur.execute("""
                UPDATE `device_commands`
                SET `status` = 'SENT', `executed_at` = %s
                WHERE `id` = %s
            """, (now_utc, cmd["id"]))
        _mirror_mysql(_update_mysql)

    return cmd

def ack_command(cmd_id):
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    conn = get_connection()
    try:
        with conn:
            conn.execute("""
                UPDATE device_commands 
                SET status = 'EXECUTED', executed_at = ? 
                WHERE id = ?
            """, (now_utc, cmd_id))
    finally:
        conn.close()

    def _update_mysql(cur):
        cur.execute("""
            UPDATE `device_commands`
            SET `status` = 'EXECUTED', `executed_at` = %s
            WHERE `id` = %s
        """, (now_utc, cmd_id))
    _mirror_mysql(_update_mysql)

def sync_plants_to_mysql(plants_data):
    """Mirrors crop profiles from plants.json into XAMPP MySQL `plants` table."""
    active_id = plants_data.get("active_plant_id", "")
    planting_dates = plants_data.get("planting_dates", {})
    plants = plants_data.get("plants", [])

    def _write_mysql(cur):
        cur.execute("DELETE FROM `plants`")
        if plants:
            rows = [
                (
                    p.get("id", ""),
                    p.get("name", ""),
                    p.get("stage", ""),
                    int(p.get("min_day", 0) or 0),
                    int(p["max_day"]) if p.get("max_day") is not None else None,
                    planting_dates.get(p.get("name", ""), ""),
                    float(p.get("target_ml", 0)),
                    float(p.get("pulses_per_ml", 21.82)),
                    int(p.get("max_pulses", 0)),
                    1 if p.get("is_default") else 0,
                    1 if p.get("id") == active_id else 0,
                    p.get("icon", ""),
                    _to_mysql_dt(p.get("created_at")),
                )
                for p in plants
            ]
            cur.executemany(
                """
                INSERT INTO `plants`
                (`id`, `name`, `stage`, `min_day`, `max_day`, `planting_date`, `target_ml`, `pulses_per_ml`, `max_pulses`, `is_default`, `is_active`, `icon`, `created_at`)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                rows,
            )

    _mirror_mysql(_write_mysql)


def sync_irrigation_history_to_mysql(history_data):
    """Mirrors irrigation session history into XAMPP MySQL `irrigation_history` table."""
    def _write_mysql(cur):
        cur.execute("TRUNCATE TABLE `irrigation_history`")
        if history_data:
            rows = [
                (
                    h.get("id", ""),
                    h.get("crop_name", ""),
                    h.get("stage", ""),
                    float(h.get("target_ml", 0.0) or 0.0),
                    int(h.get("target_pulses", 0) or 0),
                    float(h.get("duration_seconds", 0.0) or 0.0),
                    float(h.get("actual_duration_seconds") or 0.0),
                    h.get("trigger", ""),
                    h.get("status", ""),
                    _to_mysql_dt(h.get("timestamp")),
                )
                for h in history_data
            ]
            cur.executemany(
                """
                INSERT INTO `irrigation_history`
                (`session_id`, `crop_name`, `stage`, `target_ml`, `target_pulses`, `duration_seconds`, `actual_duration_seconds`, `trigger_mode`, `status`, `timestamp`)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                rows,
            )

    _mirror_mysql(_write_mysql)


def save_sensor_alert(sensor_key, sensor_name, severity, message):
    """Logs a sensor fault or recovery event to SQLite and mirrors to XAMPP MySQL."""
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    inserted_id = None
    conn = get_connection()
    try:
        with conn:
            cursor = conn.execute(
                """
                INSERT INTO sensor_alerts (timestamp, sensor_key, sensor_name, severity, message, acknowledged)
                VALUES (?, ?, ?, ?, ?, 0)
                """,
                (now_utc, str(sensor_key), str(sensor_name), str(severity), str(message)),
            )
            inserted_id = cursor.lastrowid
            conn.execute(
                """
                DELETE FROM sensor_alerts
                WHERE id <= (SELECT id FROM sensor_alerts ORDER BY id DESC LIMIT 1 OFFSET 500)
                """
            )
    finally:
        conn.close()

    def _write_mysql(cur):
        cur.execute(
            """
            INSERT INTO `sensor_alerts` (`id`, `timestamp`, `sensor_key`, `sensor_name`, `severity`, `message`, `acknowledged`)
            VALUES (%s, %s, %s, %s, %s, %s, 0)
            ON DUPLICATE KEY UPDATE
                `timestamp` = VALUES(`timestamp`),
                `sensor_key` = VALUES(`sensor_key`),
                `sensor_name` = VALUES(`sensor_name`),
                `severity` = VALUES(`severity`),
                `message` = VALUES(`message`),
                `acknowledged` = 0
            """,
            (inserted_id, now_utc, str(sensor_key), str(sensor_name), str(severity), str(message)),
        )

    _mirror_mysql(_write_mysql)
    return inserted_id


def get_recent_sensor_alerts(limit=30):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, timestamp, sensor_key, sensor_name, severity, message, acknowledged
            FROM sensor_alerts
            ORDER BY id DESC LIMIT ?
            """,
            (limit,),
        )
        return [dict(r) for r in cursor.fetchall()]
    finally:
        conn.close()


def acknowledge_all_sensor_alerts():
    conn = get_connection()
    try:
        with conn:
            conn.execute("UPDATE sensor_alerts SET acknowledged = 1 WHERE acknowledged = 0")
    finally:
        conn.close()

    _mirror_mysql(lambda cur: cur.execute("UPDATE `sensor_alerts` SET `acknowledged` = 1 WHERE `acknowledged` = 0"))


def clear_sensor_alerts():
    conn = get_connection()
    try:
        with conn:
            conn.execute("DELETE FROM sensor_alerts")
    finally:
        conn.close()

    _mirror_mysql(lambda cur: cur.execute("TRUNCATE TABLE `sensor_alerts`"))


# Convenient aliases
insert_telemetry = save_telemetry
get_pending_command = get_and_consume_pending_command
