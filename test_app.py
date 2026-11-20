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
        self.assertIn(b"Smart Irrigation Dashboard", response.data)

    def test_config_endpoint(self):
        response = self.client.get('/api/config')
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data)
        self.assertIn('channel_id', data)
        self.assertIn('write_api_key', data)
        self.assertEqual(data['port'], 5050)

    def test_settings_save_all(self):
        response = self.client.post(
            '/api/settings',
            data=json.dumps({
                'channel_id': 3521768,
                'read_api_key': 'TEST_READ_123',
                'write_api_key': 'TEST_WRITE_456'
            }),
            content_type='application/json'
        )
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data)
        self.assertTrue(data['success'])

        saved = config.load_settings()
        self.assertEqual(saved['channel_id'], 3521768)
        self.assertEqual(saved['read_api_key'], 'TEST_READ_123')
        self.assertEqual(saved['write_api_key'], 'TEST_WRITE_456')

    def test_pump_validation(self):
        response = self.client.post(
            '/api/pump',
            data=json.dumps({'command': 99}),
            content_type='application/json'
        )
        self.assertEqual(response.status_code, 400)

if __name__ == '__main__':
    unittest.main()
