import unittest
import json
import os
import config
from app import app

class DashboardTestCase(unittest.TestCase):
    def setUp(self):
        app.config['TESTING'] = True
        self.client = app.test_client()

    def test_home_page(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Smart Irrigation", response.data)

    def test_config_endpoint(self):
        response = self.client.get('/api/config')
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data)
        self.assertIn('channel_id', data)
        self.assertIn('write_api_key', data)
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
            "pulses_per_ml": 5.88
        }
        res_add = self.client.post('/api/plants', data=json.dumps(new_plant), content_type='application/json')
        self.assertEqual(res_add.status_code, 200)
        added_data = json.loads(res_add.data)
        self.assertTrue(added_data['success'])
        self.assertEqual(added_data['plant']['max_pulses'], 1176) # 200 * 5.88 = 1176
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

if __name__ == '__main__':
    unittest.main()
