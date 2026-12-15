"""Verify Turbo consumes the named views and publishes a white mesh."""
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

import test_agentic_api
from test_mouth_cavity import bottle
from app import config, storage
from app.hunyuan_mv_turbo_engine import prepare_inputs
from app.image_purifier import encode_image
from app.main import app
from app.reconstruction_engine import TURBO_ENGINE, agent_engine


class HunyuanMultiviewTurboTest(unittest.TestCase):
    def test_turbo_reads_named_images_and_requires_more_than_the_front(self):
        front = encode_image(Image.new('RGBA', (32, 40), 'red'), 'PNG')
        side = encode_image(Image.new('RGBA', (32, 40), 'blue'), 'PNG')
        with self.assertRaises(ValueError):
            prepare_inputs(front, {'top': side})
        result = prepare_inputs(front, {'top': side, 'right': side})
        self.assertEqual(list(result), ['front', 'right'])
        self.assertEqual(result['right'].getpixel((4, 4)), (0, 0, 255, 255))

    def test_explicit_route_leaves_cloud_first_auto_order(self):
        with patch('app.reconstruction_engine._available', side_effect=lambda name: name in {TURBO_ENGINE, 'hunyuan'}):
            self.assertEqual(agent_engine(TURBO_ENGINE), TURBO_ENGINE)
            self.assertEqual(agent_engine('auto'), 'hunyuan')

    def test_agentic_upload_passes_real_left_and_back_into_shape_and_exports_untextured(self):
        colors = {'file': '#315cc0', 'left_image': '#544aa9', 'back_image': '#4a68a9'}
        images = {key: (key + '.jpg', encode_image(Image.new('RGB', (96, 112), color)), 'image/jpeg')
                  for key, color in colors.items()}
        y, x = np.indices((112, 96))
        mask = ((x - 48) / 30) ** 2 + ((y - 57) / 41) ** 2 < 1
        mesh = bottle()
        with tempfile.TemporaryDirectory(dir=config.OUTPUT_DIR) as directory, (
            patch.object(storage, 'DB_PATH', str(Path(directory) / 'test.sqlite3'))
        ), patch.object(config, 'OUTPUT_DIR', directory), (
            patch.dict(os.environ, {'QJQN_PRELOAD_MODELS': 'false', 'QJQN_OFFLINE_DEMO': '1'})
        ), patch('app.reconstruction_engine._available', side_effect=lambda name: name == TURBO_ENGINE), (
            patch('app.image_purifier._segment', return_value=(mask, 'fixture', []))
        ), patch('app.agent_pipeline.reconstruct_turbo', return_value=mesh) as generate, TestClient(app) as client:
            client.post('/api/auth/register', json={'username': 'turbo-view-test', 'password': 'test-password'}).raise_for_status()
            endpoint = '/api/reconstruct/agentic'
            response = client.post(endpoint, data={'engine': TURBO_ENGINE}, files={'file': images['file']})
            self.assertEqual(response.status_code, 422)
            response = client.post(endpoint, data={'engine': TURBO_ENGINE}, files=images)
            self.assertEqual(response.status_code, 202, response.text)
            task_id = response.json()['taskId']
            task = test_agentic_api.AgenticApiTest.await_task(self, client, task_id, lambda status: status['status'] != 'processing')
            self.assertEqual(task['status'], 'success', task.get('error'))
            self.assertEqual(task['shapeInputAngles'], ['front', 'left', 'back'])
            self.assertEqual(set(generate.call_args.args[2]), {'left', 'back'})
            self.assertEqual(task['viewMeta']['left']['source'], 'real_photo')
            self.assertEqual(len(task['versions']), 1)
            model = client.get(f'/api/model/{task_id}').raise_for_status().json()
            glb = client.get(model['modelUrl']).raise_for_status().content
            chunk_size = struct.unpack_from('<I', glb, 12)[0]
            manifest = json.loads(glb[20:20 + chunk_size])
            self.assertFalse(manifest.get('textures'))
