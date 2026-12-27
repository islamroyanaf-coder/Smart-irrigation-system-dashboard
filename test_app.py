import unittest
import json
import os
import tempfile
from datetime import date, timedelta
import config
import db
from app import app, PLANTS_FILE

class DashboardTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.orig_db_path = db.DB_PATH
        cls.test_db_fd, cls.test_db_path = tempfile.mkstemp(suffix=".db")
        db.DB_PATH = cls.test_db_path
        db.init_db()
        cls.orig_plants_raw = None
        if os.path.exists(PLANTS_FILE):
            with open(PLANTS_FILE, "r") as f:
                cls.orig_plants_raw = f.read()
        import app as app_mod
        cls.orig_history_file = app_mod.HISTORY_FILE
        cls.test_hist_fd, cls.test_hist_path = tempfile.mkstemp(suffix=".json")
        with open(cls.test_hist_path, "w") as f:
            f.write("[]")
        app_mod.HISTORY_FILE = cls.test_hist_path

    @classmethod
    def tearDownClass(cls):
        import app as app_mod
        db.DB_PATH = cls.orig_db_path
        app_mod.HISTORY_FILE = cls.orig_history_file
        if cls.orig_plants_raw is not None:
            with open(PLANTS_FILE, "w") as f:
                f.write(cls.orig_plants_raw)
        for fd, path in ((cls.test_db_fd, cls.test_db_path), (cls.test_hist_fd, cls.test_hist_path)):
            try:
                os.close(fd)
                if os.path.exists(path):
                    os.remove(path)
            except Exception:
                pass

    def setUp(self):
        app.config['TESTING'] = True
        self.client = app.test_client()
        import app as app_mod
        app_mod.last_command_time = 0

    def test_home_page(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Smart Irrigation", response.data)

    def test_config_endpoint(self):
        response = self.client.get('/api/config')
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data)
        self.assertIn('device_token', data)
        self.assertIn('sync_interval_seconds', data)
        self.assertEqual(data['port'], 5050)

    def test_plants_api(self):
        # 1. Get plants list
        response = self.client.get('/api/plants')
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data)
        self.assertTrue(data['success'])
        self.assertGreaterEqual(len(data['plants']), 5)

        # 2. Add custom plant
        new_plant = {
            "name": "Test Avocado",
            "stage": "Sapling",
            "target_ml": 200,
            "pulses_per_ml": 21.82
        }
        res_add = self.client.post('/api/plants', data=json.dumps(new_plant), content_type='application/json')
        self.assertEqual(res_add.status_code, 200)
        added_data = json.loads(res_add.data)
        self.assertTrue(added_data['success'])
        self.assertEqual(added_data['plant']['max_pulses'], 4364) # 200 * 21.82 = 4364
        plant_id = added_data['plant']['id']

        # 3. Set active plant
        res_active = self.client.post('/api/plants/active', data=json.dumps({'plant_id': plant_id}), content_type='application/json')
        self.assertEqual(res_active.status_code, 200)

        # 4. Delete custom plant
        res_del = self.client.delete(f'/api/plants/{plant_id}')
        self.assertEqual(res_del.status_code, 200)

    def test_history_api(self):
        response = self.client.get('/api/history')
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data)
        self.assertTrue(data['success'])
        self.assertIn('history', data)
        self.assertIn('summary', data)

    def test_pump_validation(self):
        response = self.client.post(
            '/api/pump',
            data=json.dumps({'command': -5}),
            content_type='application/json'
        )
        self.assertEqual(response.status_code, 400)

    def test_device_telemetry_and_direct_status(self):
        # 1. Post telemetry from simulated ESP32
        telemetry_payload = {
            "moisture": 32.5,
            "raw": 2100,
            "temp": 24.8,
            "humidity": 65.0,
            "flow": 1.45,
            "total": 0.28,
            "pump": 1,
            "mode": "MANUAL"
        }
        res_post = self.client.post(
            '/api/device/telemetry',
            data=json.dumps(telemetry_payload),
            content_type='application/json'
        )
        self.assertEqual(res_post.status_code, 200)
        data_post = json.loads(res_post.data)
        self.assertTrue(data_post['success'])

        # 2. Get status from SQLite
        res_status = self.client.get('/api/status')
        self.assertEqual(res_status.status_code, 200)
        status_data = json.loads(res_status.data)
        self.assertTrue(status_data['success'])
        self.assertEqual(status_data['latest']['soil_moisture'], 32.5)
        self.assertEqual(status_data['latest']['temperature'], 24.8)
        self.assertTrue(status_data['device']['online'])

        # 3. Queue a dose command from UI
        res_dose = self.client.post(
            '/api/plants/dose',
            data=json.dumps({}),
            content_type='application/json'
        )
        self.assertEqual(res_dose.status_code, 200)

        # 4. ESP32 polls telemetry again and receives the queued dose command!
        res_poll = self.client.post(
            '/api/device/telemetry',
            data=json.dumps(telemetry_payload),
            content_type='application/json'
        )
        self.assertEqual(res_poll.status_code, 200)
        poll_data = json.loads(res_poll.data)
        self.assertIsNotNone(poll_data.get('command'))
        self.assertEqual(poll_data['command']['action'], 'DOSE')

        # 5. ESP32 finishes dosing and reports actual motor run duration (e.g. 8.4 seconds)
        completion_payload = dict(telemetry_payload)
        completion_payload["pump"] = 0
        completion_payload["dosing"] = False
        completion_payload["last_dose_duration"] = 8.4

        res_complete = self.client.post(
            '/api/device/telemetry',
            data=json.dumps(completion_payload),
            content_type='application/json'
        )
        self.assertEqual(res_complete.status_code, 200)

        # 6. Verify history contains the actual motor run time and COMPLETED status
        res_hist = self.client.get('/api/history')
        self.assertEqual(res_hist.status_code, 200)
        hist_data = json.loads(res_hist.data)
        self.assertTrue(hist_data['success'])
        self.assertGreater(len(hist_data['history']), 0)
        latest_session = hist_data['history'][0]
        self.assertEqual(latest_session['duration_seconds'], 8.4)
        self.assertEqual(latest_session['actual_duration_seconds'], 8.4)
        self.assertEqual(latest_session['status'], 'COMPLETED')
        self.assertIn('total_duration_seconds', hist_data['summary'])

    def test_reset_total_water(self):
        res = self.client.post('/api/water/reset')
        self.assertEqual(res.status_code, 200)
        data = json.loads(res.data)
        self.assertTrue(data['success'])
        self.assertIn('command_id', data)

        # Check that ESP32 receives RESET_WATER command
        telemetry_payload = {
            "moisture": 32.5, "raw": 2100, "temp": 24.8, "humidity": 65.0,
            "flow": 0.0, "total": 0.0, "pump": 0, "mode": "AUTO"
        }
        res_poll = self.client.post(
            '/api/device/telemetry',
            data=json.dumps(telemetry_payload),
            content_type='application/json'
        )
        self.assertEqual(res_poll.status_code, 200)
        poll_data = json.loads(res_poll.data)
        self.assertIsNotNone(poll_data['command'])
        self.assertEqual(poll_data['command']['action'], 'RESET_WATER')

    def test_auto_mode_crop_pulse_targeting(self):
        # 1. Set Chili / Pepper planting date to 40 days ago -> Flowering & Fruiting (240 mL / 5237 p)
        d40 = (date.today() - timedelta(days=40)).isoformat()
        res_date = self.client.post(
            '/api/plants/planting-date',
            data=json.dumps({'crop_name': 'Chili / Pepper', 'planting_date': d40}),
            content_type='application/json'
        )
        self.assertEqual(res_date.status_code, 200)
        date_data = json.loads(res_date.data)
        expected_pulses = int(date_data['target_pulses'])
        expected_ml = float(date_data['target_ml'])
        self.assertEqual(expected_pulses, 5237)

        # 2. ESP32 syncs telemetry and receives the exact date-resolved stage pulses
        res_telem = self.client.post(
            '/api/device/telemetry',
            data=json.dumps({'moisture': 15.0, 'raw': 2700, 'temp': 25.0, 'humidity': 60.0, 'flow': 0.0, 'total': 0.0, 'pump': 0, 'mode': 'AUTO'}),
            content_type='application/json'
        )
        self.assertEqual(res_telem.status_code, 200)
        telem_data = json.loads(res_telem.data)
        self.assertEqual(telem_data['target_pulses'], expected_pulses)
        self.assertEqual(telem_data['target_ml'], expected_ml)
        self.assertNotIn('ai_decision', telem_data)

        # 3. Resume AUTO mode command transmits exact crop stage pulses directly
        res_pump = self.client.post(
            '/api/pump',
            data=json.dumps({'command': 2}),
            content_type='application/json'
        )
        self.assertEqual(res_pump.status_code, 200)
        pump_data = json.loads(res_pump.data)
        self.assertEqual(pump_data['target_pulses'], expected_pulses)
        self.assertIn(str(expected_pulses), pump_data['message'])

    def test_planting_date_auto_stage_resolution(self):
        # 1. Planted 10 days ago -> Tomato Initial / Seedling (150 mL / 3273 p)
        d10 = (date.today() - timedelta(days=10)).isoformat()
        res1 = self.client.post(
            '/api/plants/planting-date',
            data=json.dumps({'crop_name': 'Tomato', 'planting_date': d10}),
            content_type='application/json'
        )
        self.assertEqual(res1.status_code, 200)
        data1 = json.loads(res1.data)
        self.assertEqual(data1['days_old'], 10)
        self.assertEqual(data1['active_plant']['id'], 'tomato-seedling')
        self.assertEqual(data1['target_pulses'], 3273)

        # 2. Planted 40 days ago -> Tomato Flowering / Mid-Season (280 mL / 6110 p)
        d40 = (date.today() - timedelta(days=40)).isoformat()
        res2 = self.client.post(
            '/api/plants/planting-date',
            data=json.dumps({'crop_name': 'Tomato', 'planting_date': d40}),
            content_type='application/json'
        )
        self.assertEqual(res2.status_code, 200)
        data2 = json.loads(res2.data)
        self.assertEqual(data2['days_old'], 40)
        self.assertEqual(data2['active_plant']['id'], 'tomato-flowering')
        self.assertEqual(data2['target_pulses'], 6110)

        # Verify ESP32 telemetry gets the Flowering stage target pulses (6110)
        res_telem = self.client.post(
            '/api/device/telemetry',
            data=json.dumps({'moisture': 15.0, 'raw': 2700, 'temp': 25.0, 'humidity': 60.0, 'flow': 0.0, 'total': 0.0, 'pump': 0, 'mode': 'AUTO'}),
            content_type='application/json'
        )
        self.assertEqual(res_telem.status_code, 200)
        self.assertEqual(json.loads(res_telem.data)['target_pulses'], 6110)

        # 3. Planted 80 days ago -> Tomato Ripening / Late (180 mL / 3928 p)
        d80 = (date.today() - timedelta(days=80)).isoformat()
        res3 = self.client.post(
            '/api/plants/planting-date',
            data=json.dumps({'crop_name': 'Tomato', 'planting_date': d80}),
            content_type='application/json'
        )
        self.assertEqual(res3.status_code, 200)
        data3 = json.loads(res3.data)
        self.assertEqual(data3['days_old'], 80)
        self.assertEqual(data3['active_plant']['id'], 'tomato-ripening')
        self.assertEqual(data3['target_pulses'], 3928)

        # 4. Future date must be rejected
        future = (date.today() + timedelta(days=5)).isoformat()
        res_bad = self.client.post(
            '/api/plants/planting-date',
            data=json.dumps({'crop_name': 'Tomato', 'planting_date': future}),
            content_type='application/json'
        )
        self.assertEqual(res_bad.status_code, 400)

    def test_mysql_mirror_isolation_during_tests(self):
        # Ensure temporary test DB path disables live XAMPP MySQL writes
        self.assertFalse(db._should_sync_mysql())

    def test_pwa_endpoints(self):
        res_home = self.client.get('/')
        self.assertEqual(res_home.status_code, 200)
        self.assertIn(b'/manifest.json', res_home.data)
        self.assertIn(b'apple-touch-icon', res_home.data)

        res_manifest = self.client.get('/manifest.json')
        self.assertEqual(res_manifest.status_code, 200)
        manifest = json.loads(res_manifest.data)
        self.assertEqual(manifest['display'], 'standalone')
        self.assertEqual(manifest['start_url'], '/')
        self.assertGreaterEqual(len(manifest['icons']), 2)

        res_sw = self.client.get('/sw.js')
        self.assertEqual(res_sw.status_code, 200)
        self.assertEqual(res_sw.headers.get('Service-Worker-Allowed'), '/')

        res_icon_192 = self.client.get('/static/icons/icon-192.png')
        self.assertEqual(res_icon_192.status_code, 200)
        res_icon_512 = self.client.get('/static/icons/icon-512.png')
        self.assertEqual(res_icon_512.status_code, 200)

    def test_sensor_fault_detection_and_alerts(self):
        # 1. Simulate broken/disconnected soil sensor (raw = 4095) + DHT fault + Rain sensor fault
        bad_payload = {
            "moisture": 0.0, "raw": 4095, "temp": 0.0, "humidity": 0.0,
            "flow": 0.0, "total": 0.1, "pump": 0, "mode": "AUTO",
            "soil_fault": True, "dht_fault": True, "flow_fault": False, "rain_fault": True
        }
        res_bad = self.client.post(
            '/api/device/telemetry',
            data=json.dumps(bad_payload),
            content_type='application/json'
        )
        self.assertEqual(res_bad.status_code, 200)

        # 2. Verify /api/status surfaces active sensor faults and unread alerts
        res_status = self.client.get('/api/status')
        self.assertEqual(res_status.status_code, 200)
        s_data = json.loads(res_status.data)
        self.assertTrue(s_data['sensor_health']['soil_fault'])
        self.assertTrue(s_data['sensor_health']['dht_fault'])
        self.assertTrue(s_data['sensor_health']['rain_fault'])
        self.assertGreaterEqual(len(s_data['active_alerts']), 3)
        self.assertGreaterEqual(s_data['unread_alerts_count'], 3)

        # 3. Acknowledge alerts and verify unread count resets to 0
        res_ack = self.client.post('/api/alerts/ack')
        self.assertEqual(res_ack.status_code, 200)
        res_alerts = self.client.get('/api/alerts')
        self.assertEqual(json.loads(res_alerts.data)['unread_count'], 0)

        # 4. Send healthy readings -> sensor faults recover automatically
        for _ in range(3):
            self.client.post(
                '/api/device/telemetry',
                data=json.dumps({
                    "moisture": 35.0, "raw": 2100, "temp": 26.0, "humidity": 65.0,
                    "flow": 0.0, "total": 0.1, "pump": 0, "mode": "AUTO",
                    "soil_fault": False, "dht_fault": False, "flow_fault": False, "rain_fault": False
                }),
                content_type='application/json'
            )
        s_recovered = json.loads(self.client.get('/api/status').data)
        self.assertFalse(s_recovered['sensor_health']['soil_fault'])
        self.assertFalse(s_recovered['sensor_health']['dht_fault'])
        self.assertFalse(s_recovered['sensor_health']['rain_fault'])

    def test_romanenko_et0_and_rain_persistence(self):
        from app import compute_romanenko_et0

        et0_base, f_base, thr_base = compute_romanenko_et0(25.0, 60.0)
        self.assertAlmostEqual(et0_base, 6.0, places=2)
        self.assertAlmostEqual(f_base, 1.0, places=2)
        self.assertEqual(thr_base, 30)

        et0_hot, f_hot, thr_hot = compute_romanenko_et0(34.0, 35.0)
        self.assertGreater(et0_hot, 12.0)
        self.assertEqual(f_hot, 1.35)
        self.assertEqual(thr_hot, 35)

        et0_cool, f_cool, thr_cool = compute_romanenko_et0(20.0, 80.0)
        self.assertLess(et0_cool, 3.0)
        self.assertLess(f_cool, 0.85)
        self.assertLess(thr_cool, 30)

        et0_fb, f_fb, thr_fb = compute_romanenko_et0(0.0, 0.0, dht_fault=True)
        self.assertEqual(et0_fb, 6.0)
        self.assertEqual(f_fb, 1.0)
        self.assertEqual(thr_fb, 30)

        res = self.client.post(
            '/api/device/telemetry',
            data=json.dumps({
                "moisture": 24.0, "raw": 2400, "temp": 29.0, "humidity": 50.0,
                "flow": 0.0, "total": 0.15, "pump": 0, "mode": "AUTO",
                "rain": 1, "rain_fault": False, "soil_fault": False, "dht_fault": False
            }),
            content_type='application/json'
        )
        self.assertEqual(res.status_code, 200)

        status_data = json.loads(self.client.get('/api/status').data)
        self.assertEqual(status_data['latest']['rain'], 1)
        self.assertAlmostEqual(status_data['latest']['et0'], 8.75, places=1)
        self.assertGreater(status_data['latest']['et_factor'], 1.1)
        self.assertGreater(status_data['latest']['effective_threshold'], 30)
        self.assertEqual(status_data['latest']['auto_reason'], 'SKIPPED_RAIN')
        self.assertIn('rain', status_data['history'])
        self.assertEqual(status_data['history']['rain'][-1], 1)

    def test_thingspeak_mirror_payload_and_rate_limit(self):
        from unittest.mock import patch
        import app as app_mod

        app_mod.last_thingspeak_push = 0.0
        payload = app_mod.build_thingspeak_payload(
            moisture=42.5, temp=28.0, humidity=62.0, flow=0.45, total=0.35,
            pump=1, raw=2050, rain=1, et0=7.5, et_factor=1.09, eff_thr=31, mode="AUTO"
        )
        self.assertEqual(payload["api_key"], config.THINGSPEAK_WRITE_API_KEY)
        self.assertEqual(payload["field1"], 42.5)
        self.assertEqual(payload["field2"], 28.0)
        self.assertEqual(payload["field3"], 62.0)
        self.assertEqual(payload["field4"], 0.45)
        self.assertEqual(payload["field5"], 0.35)
        self.assertEqual(payload["field6"], 1)
        self.assertEqual(payload["field7"], 2050)
        self.assertEqual(payload["field8"], 1)
        self.assertIn("ET0=7.50mm/d", payload["status"])

        with patch.object(app_mod, "_send_thingspeak_sync", return_value="101") as mock_send:
            sent1 = app_mod.maybe_push_to_thingspeak(
                42.5, 28.0, 62.0, 0.45, 0.35, 1, 2050, 1, 7.5, 1.09, 31, "AUTO", allow_testing=True
            )
            sent2 = app_mod.maybe_push_to_thingspeak(
                42.5, 28.0, 62.0, 0.45, 0.35, 1, 2050, 1, 7.5, 1.09, 31, "AUTO", allow_testing=True
            )
            import time as _time
            _time.sleep(0.05)
            self.assertTrue(sent1)
            self.assertFalse(sent2)
            self.assertEqual(mock_send.call_count, 1)

    def test_flow_fault_ignored_when_idle_and_dismissed_on_ack(self):
        # 1. Idle pump (pump=0, dosing=False) must NOT trigger a flow fault even if flow_fault=True
        self.client.post('/api/alerts/ack')
        res_idle = self.client.post(
            '/api/device/telemetry',
            data=json.dumps({
                "moisture": 80.0, "raw": 1400, "temp": 26.0, "humidity": 55.0,
                "flow": 0.0, "total": 0.0, "pump": 0, "dosing": False, "mode": "AUTO",
                "flow_fault": True, "soil_fault": False, "dht_fault": False, "rain_fault": False
            }),
            content_type='application/json'
        )
        self.assertEqual(res_idle.status_code, 200)
        s_idle = json.loads(self.client.get('/api/status').data)
        self.assertFalse(s_idle['sensor_health']['flow_fault'])

        # 2. Active pump with 0 flow + flow_fault=True SHOULD trigger flow fault
        res_run = self.client.post(
            '/api/device/telemetry',
            data=json.dumps({
                "moisture": 25.0, "raw": 2400, "temp": 26.0, "humidity": 55.0,
                "flow": 0.0, "total": 0.0, "pump": 1, "dosing": True, "mode": "AUTO",
                "flow_fault": True, "soil_fault": False, "dht_fault": False, "rain_fault": False
            }),
            content_type='application/json'
        )
        self.assertEqual(res_run.status_code, 200)
        s_run = json.loads(self.client.get('/api/status').data)
        self.assertTrue(s_run['sensor_health']['flow_fault'])

        # 3. Acknowledge alerts dismisses the latched flow fault cleanly
        self.client.post('/api/alerts/ack')
        s_ack = json.loads(self.client.get('/api/status').data)
        self.assertFalse(s_ack['sensor_health']['flow_fault'])

    def test_ai_field_advisor_endpoint_and_stress_classes(self):
        from ml.predictor import get_ai_field_advisory

        hot = get_ai_field_advisory(
            moisture=35.0, temp=35.5, humidity=38.0, et0=13.6, rain=0,
            crop_name="Tomato", stage_name="Flowering / Mid-Season", days_old=40
        )
        self.assertEqual(hot["stress_class_id"], 2)
        self.assertIn("Heat", hot["stress_label"])
        self.assertGreaterEqual(hot["confidence_pct"], 50.0)

        wet = get_ai_field_advisory(
            moisture=85.0, temp=21.0, humidity=88.0, et0=1.5, rain=1,
            crop_name="Chili / Pepper", stage_name="Initial / Vegetative", days_old=12
        )
        self.assertEqual(wet["stress_class_id"], 3)
        self.assertIn("Paused", wet["next_irrigation_eta"])

        res = self.client.get('/api/ai-advisor')
        self.assertEqual(res.status_code, 200)
        body = json.loads(res.data)
        self.assertTrue(body["success"])
        self.assertIn("stress_label", body["ai_advisor"])
        self.assertIn("field_action", body["ai_advisor"])
        self.assertIn("stage_care_tip", body["ai_advisor"])

        status_body = json.loads(self.client.get('/api/status').data)
        self.assertIn("ai_advisor", status_body)

if __name__ == '__main__':
    unittest.main()
