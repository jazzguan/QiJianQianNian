"""Exercise authenticated Agent3D reconstruction, refinement and downstream APIs."""
import os
import math
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import trimesh
import httpx
import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

from app import config, storage
from app.main import app
from app.image_purifier import encode_image
from app.providers import ProviderError
from app import hunyuan_cloud_engine, tripo_cloud_engine
from app.render_critic import _render, review
from app.tokenhub_image_engine import _image_url
from app.vision_diagnose import diagnose

SAMPLE = Path(__file__).parent / 'data' / 'images' / 'cma-111799.jpg'


def pbr_fixture():
    mesh = trimesh.creation.box()
    mesh.visual = trimesh.visual.TextureVisuals(
        uv=np.tile([.5, .5], (len(mesh.vertices), 1)),
        material=trimesh.visual.material.PBRMaterial(
            baseColorTexture=Image.new('RGB', (8, 8), (67, 104, 179)),
            metallicRoughnessTexture=Image.new('RGB', (8, 8), (255, 112, 0)),
            normalTexture=Image.new('RGB', (8, 8), (128, 128, 255)),
        ),
    )
    return trimesh.Scene(mesh).export(file_type='glb')


class AgenticApiTest(unittest.TestCase):
    def test_auto_single_photo_exhausts_one_angle_then_finishes_on_the_real_photo(self):
        from app.image_gen import GeneratedImage
        from app.providers import AgentStepResult
        from app.vision_agent import CHECKLISTS
        from test_mouth_cavity import bottle

        photo = encode_image(Image.new('RGB', (120, 140), '#315cc0'))
        y, x = np.indices((140, 120))
        mask = ((x - 60) / 35) ** 2 + ((y - 75) / 53) ** 2 < 1
        scene = trimesh.Scene(bottle())

        def director(messages, tools):
            if not tools:
                return AgentStepResult('', [], dict(vesselType='罐', condition='intact', attachmentType='none',
                                                    generateAngles=['left', 'back'], mouthExpected='covered'))
            self.assertTrue({'regenerate_view', 'rerun_3d_generation'}.isdisjoint(t['name'] for t in tools))
            stage = 'bone' if '当前阶段 bone' in messages[0]['content'] else 'skin'
            return AgentStepResult('', [], dict(summary='实拍复核', checklist=dict.fromkeys(CHECKLISTS[stage], 'pass')))

        with tempfile.TemporaryDirectory(dir=config.OUTPUT_DIR) as directory, \
             patch.object(storage, 'DB_PATH', str(Path(directory) / 'test.sqlite3')), \
             patch.object(config, 'OUTPUT_DIR', directory), \
             patch.dict(os.environ, {'QJQN_PRELOAD_MODELS': 'false', 'QJQN_OFFLINE_DEMO': '0',
                                     'GEMINI_API_KEY': 'mock', 'QJQN_IMAGE_PROVIDER': 'gemini',
                                     'QJQN_VISION_PROVIDER': 'gemini', 'QJQN_AGENT_MAX_STEPS': '4'}), \
             patch('app.reconstruction_engine._available', side_effect=lambda n: n in ('hunyuan', 'hunyuan_mv_turbo')), \
             patch('app.image_purifier._segment', return_value=(mask, 'fixture', [])), \
             patch('app.image_purifier.generate_view', return_value=GeneratedImage(photo, None, 'gemini', 'mock')) as gen, \
             patch('app.vision_agent.vision_agent_step', side_effect=director), \
             patch('app.vision_agent.validate_generated_view', return_value=dict(
                 consistent=False, score=55., defects=['复制了正面'], retryGuidance='修正视角')) as validate, \
             patch('app.agent_pipeline.reconstruct', return_value=(scene.to_geometry(), 'hunyuan')), \
             patch('app.agent_pipeline.reconstruct_turbo') as turbo, \
             patch('app.render_critic.vision_completion', return_value={'score': 85, 'defects': []}), \
             TestClient(app) as client:
            client.post('/api/auth/register', json={'username': 'single-test', 'password': 'single-test-pass'}).raise_for_status()
            response = client.post('/api/reconstruct/agentic', files={'file': ('front.jpg', photo, 'image/jpeg')},
                                   data={'engine': 'auto', 'aiMultiview': 'true'})
            self.assertEqual(response.status_code, 202, response.text)
            data = self.await_task(client, response.json()['taskId'], lambda d: d['status'] != 'processing')
            self.assertEqual(data['status'], 'success', data.get('error'))
            self.assertEqual(data['shapeInputAngles'], ['front'])
            self.assertFalse(data['recipe']['singlePhotoCheck']['used'])
            self.assertEqual(data['viewMeta']['left']['role'], 'exclude')
            self.assertEqual([c.args[2] for c in validate.call_args_list], ['left', 'left'])
            self.assertEqual(gen.call_count, 2)
            self.assertIn('修正视角', gen.call_args.args[0])
            turbo.assert_not_called()

    def test_file_ticket_accepts_compact_task_id_for_owner(self):
        with tempfile.TemporaryDirectory(dir=config.OUTPUT_DIR) as folder, \
             patch.object(storage, 'DB_PATH', str(Path(folder) / 'test.sqlite3')), \
             patch.object(config, 'OUTPUT_DIR', folder), \
             patch.dict(os.environ, {'QJQN_PRELOAD_MODELS': 'false', 'QJQN_OFFLINE_DEMO': '1'}), \
             TestClient(app) as client:
            user = client.post('/api/auth/register', json={
                'username': 'ticket-owner', 'password': 'ticket-owner-pass',
            }).raise_for_status().json()
            task_id = uuid4().hex
            storage.save_reconstruction(task_id, {'status': 'success', 'mode': 'agentic'}, user['id'])
            model_folder = Path(folder, f'{task_id}.agent')
            model_folder.mkdir()
            glb = pbr_fixture()
            (model_folder / 'v3.glb').write_bytes(glb)

            path = f'/files/{task_id}/v3.glb'
            ticket = client.get('/api/files/access', params={'path': path}).raise_for_status().json()['url']
            client.cookies.clear()
            self.assertEqual(client.get(path).status_code, 401)
            self.assertEqual(client.get(ticket).raise_for_status().content, glb)
            client.post('/api/auth/register', json={
                'username': 'ticket-stranger', 'password': 'ticket-stranger-pass',
            }).raise_for_status()
            self.assertEqual(client.get('/api/files/access', params={'path': path}).status_code, 404)

    def test_local_pipeline_preserves_sealed_and_repaired_versions_with_top_views(self):
        from test_mouth_cavity import bottle

        scene = trimesh.Scene(bottle(flat=.66))
        front = encode_image(Image.new('RGB', (120, 140), '#315cc0'))
        y, x = np.indices((140, 120))
        foreground = ((x - 60) / 35) ** 2 + ((y - 75) / 53) ** 2 < 1
        with tempfile.TemporaryDirectory(dir=config.OUTPUT_DIR) as folder, \
             patch.object(storage, 'DB_PATH', str(Path(folder) / 'test.sqlite3')), \
             patch.object(config, 'OUTPUT_DIR', folder), \
             patch.dict(os.environ, {'QJQN_OFFLINE_DEMO': '1', 'QJQN_PRELOAD_MODELS': 'false'}), \
             patch('app.image_purifier._segment', return_value=(foreground, 'test', [])), \
             patch('app.reconstruction_engine._available', side_effect=lambda name: name == 'hunyuan'), \
             patch('app.agent_pipeline._generate', return_value=scene), TestClient(app) as client:
            client.post('/api/auth/register', json={'username': 'mouth-test', 'password': 'mouth-test-pass'}).raise_for_status()
            response = client.post('/api/reconstruct/agentic', files={'file': ('front.jpg', front, 'image/jpeg')},
                                   data={'engine': 'hunyuan', 'mouth': 'open', 'maxRefineRounds': '0'})
            self.assertEqual(response.status_code, 202, response.text)
            result = self.await_task(client, response.json()['taskId'], lambda row: row['status'] != 'processing')
            self.assertEqual(result['status'], 'success', result.get('error'))
            self.assertFalse(storage.reconstruction(response.json()['taskId'])['aiMultiview'])
            original, repaired = result['versions']
            self.assertEqual(original['assessment']['measurements']['mouthState'], 'sealed')
            self.assertEqual(repaired['assessment']['measurements']['mouthState'], 'open')
            self.assertEqual(repaired['parentId'], original['id'])
            self.assertTrue(repaired['geometry']['report']['watertight'])
            self.assertEqual(result['currentVersion'], repaired['id'])
            for version in (original, repaired):
                rendered = client.get(version['topViewUrl'])
                self.assertEqual(rendered.status_code, 200)
                self.assertEqual(rendered.headers['content-type'], 'image/png')

    def test_optional_side_photo_replaces_preview_estimate_and_calibrates_flat_vessel_only(self):
        heights = np.linspace(0, 30, 101)
        radii = np.interp(heights, [0, 2, 6, 12, 16, 21, 23, 28, 30], [4, 4, 8, 11, 10, 4, 2.5, 2.5, 3])
        profile = np.vstack([[0, 0], np.column_stack([radii, heights]), [0, 30]])
        scene = trimesh.Scene(trimesh.creation.revolve(profile, sections=48,
                              transform=trimesh.transformations.rotation_matrix(-math.pi / 2, [1, 0, 0])))
        front = encode_image(Image.new('RGB', (200, 240), '#315cc0'))
        flat = encode_image(Image.new('RGB', (200, 240), '#e53030'))
        round_side = encode_image(Image.new('RGB', (200, 240), '#314faa'))
        top = encode_image(Image.new('RGB', (200, 240), '#70ba33'))

        def foreground(image):
            y, x = np.indices((image.height, image.width))
            width = 27 if image.getpixel((0, 0))[0] > 180 else 67
            body = ((x - 100) / width) ** 2 + ((y - 128) / 88) ** 2 < 1
            neck = (abs(x - 100) < 10) & (y > 24) & (y < 67)
            return body | neck, 'BiRefNet', []

        with tempfile.TemporaryDirectory(dir=config.OUTPUT_DIR) as folder, \
             patch.object(storage, 'DB_PATH', str(Path(folder) / 'test.sqlite3')), \
             patch.object(config, 'OUTPUT_DIR', folder), \
             patch.dict(os.environ, {'QJQN_PRELOAD_MODELS': 'false', 'QJQN_OFFLINE_DEMO': '1'}), \
             patch('app.image_purifier._segment', side_effect=foreground), \
             patch('app.reconstruction_engine._available', side_effect=lambda name: name == 'hunyuan'), \
             patch('app.agent_pipeline._generate', side_effect=lambda *args, **kwargs: scene.copy()) as generate, TestClient(app) as client:
            client.post('/api/auth/register', json={'username': 'pair-test', 'password': 'pair-test-pass'}).raise_for_status()
            for photo, was_flat in [(flat, True), (round_side, False)]:
                files = {'file': ('front.jpg', front, 'image/jpeg'),
                         'side_image': ('side.jpg', round_side, 'image/jpeg'),
                         'top_image': ('top.jpg', top, 'image/jpeg')}
                if was_flat:
                    files['right_image'] = ('right.jpg', photo, 'image/jpeg')
                response = client.post('/api/reconstruct/agentic', files=files,
                                       data={'engine': 'hunyuan', 'aiMultiview': 'false', 'maxRefineRounds': '0',
                                             'depth_width_ratio_hint': '.69', 'capture_risks': 'glare,reflection'})
                self.assertEqual(response.status_code, 202, response.text)
                task = response.json()['taskId']
                data = self.await_task(client, task, lambda row: row['status'] != 'processing')
                self.assertEqual(data['status'], 'success', data.get('error'))
                pair = data['diagnosis']['sideEvidence']
                self.assertEqual(pair['source'], 'photo-pair', pair)
                self.assertEqual(len(data['diagnosis']['captureRisks']), 2)
                self.assertAlmostEqual(pair['ratio'], .40 if was_flat else 1, delta=.025)
                self.assertEqual(pair['hint'], .69)
                self.assertEqual(data['viewMeta']['right']['source'], 'real_photo')
                self.assertEqual(data['viewMeta']['top']['source'], 'real_photo')
                self.assertEqual(client.get(data['multiviewUrls']['top']).status_code, 200)
                self.assertEqual(client.get(pair['originalUrl']).status_code, 200)
                self.assertEqual(client.get(pair['purifiedUrl']).status_code, 200)
                self.assertEqual(data['currentVersion'], 'v2' if was_flat else 'v1')
                self.assertEqual(len(data['versions']), 2 if was_flat else 1)
                if was_flat:
                    v1, v2 = data['versions']
                    self.assertEqual(v2['source'], 'side-calibrated')
                    self.assertAlmostEqual(v2['sideCalibration']['after'], .40, delta=.04)
                    self.assertTrue(v2['geometry']['report']['watertight'])
                    self.assertAlmostEqual(v1['assessment']['measurements']['neckDepthRatio'],
                                           v2['assessment']['measurements']['neckDepthRatio'], delta=.05)
            missing_photo = client.post('/api/reconstruct/agentic', files={'file': ('front.jpg', front, 'image/jpeg')},
                                        data={'engine': 'hunyuan', 'depth_width_ratio_hint': '.69'})
            self.assertEqual(missing_photo.status_code, 422)
            self.assertEqual(generate.call_count, 2)

    def test_visible_mesh_rejects_anomalous_vision_score_and_defects(self):
        mesh = trimesh.creation.icosphere(subdivisions=3)
        mesh.visual = trimesh.visual.TextureVisuals(
            uv=mesh.vertices[:, [0, 1]] / 2 + .5, material=trimesh.visual.material.PBRMaterial(
                baseColorTexture=Image.new('RGB', (8, 8), '#528472')))
        scene = trimesh.Scene(mesh)
        diagnosis = diagnose(None, use_vision=False)
        for score in (0, 10):
            with self.subTest(score=score), patch('app.render_critic.vision_completion', return_value={
                'score': score, 'critical': True, 'defects': ['空模'], 'repair': '重新生成',
            }):
                assessment, *_ = review(scene, None, diagnosis, 'external-glb', None, use_vision=True, allow_redraw=True)
            self.assertGreaterEqual(assessment['geometryScore'], 50)
            self.assertEqual(assessment['score'], assessment['geometryScore'])
            self.assertIsNone(assessment['visualScore'])
            self.assertIsNone(assessment['redraw'])
            self.assertNotIn('空模', assessment['defects'])
            self.assertIn('视觉模型返回异常分值', assessment['note'])
        blank = Image.new('RGB', (528, 572), '#f2efe8')
        with patch('app.render_critic._render', return_value=blank), \
             patch('app.render_critic.vision_completion', return_value={'score': 0, 'critical': True}):
            assessment, *_ = review(scene, None, diagnosis, 'external-glb', None, use_vision=True, allow_redraw=False)
        self.assertEqual(assessment['visualScore'], 0)
        self.assertTrue(assessment['critical'])

    def test_external_glb_v1_retains_material_and_photo_assets(self):
        mesh = trimesh.creation.revolve([[0, 0], [4, 0], [7, 8], [6, 18], [3, 24], [3, 30], [0, 30]],
                                       transform=trimesh.transformations.rotation_matrix(-math.pi / 2, [1, 0, 0]))
        mesh.visual = trimesh.visual.TextureVisuals(
            uv=(mesh.vertices[:, [0, 1]] / [16, 30] + [.5, 0]),
            material=trimesh.visual.material.PBRMaterial(baseColorTexture=Image.new('RGB', (4, 4), '#44766b')))
        glb = trimesh.Scene(mesh).export(file_type='glb')
        with tempfile.TemporaryDirectory(dir=config.OUTPUT_DIR) as directory, \
             patch.object(storage, 'DB_PATH', str(Path(directory) / 'test.sqlite3')), \
             patch.object(config, 'OUTPUT_DIR', directory), \
             patch.dict(os.environ, {'QJQN_PRELOAD_MODELS': 'false', 'QJQN_OFFLINE_DEMO': '1',
                                     'QJQN_LOCAL_VISION_URL': 'http://127.0.0.1:11439/v1', 'QJQN_LOCAL_VISION_MODEL': 'local'}), \
             patch('app.render_critic.vision_completion', return_value={'score': 90}) as vision, TestClient(app) as client:
            client.post('/api/auth/register', json={'username': 'glb-import', 'password': 'agent3d-glb-test'}).raise_for_status()
            wrong = client.post('/api/reconstruct/import', files={'model': ('invalid.glb', b'bad', 'application/octet-stream')})
            self.assertEqual(wrong.status_code, 422)
            accepted = client.post('/api/reconstruct/import', files={'model': ('瓷器.glb', glb, 'model/gltf-binary')})
            self.assertEqual(accepted.status_code, 202, accepted.text)
            task_id = accepted.json()['taskId']
            data = self.await_task(client, task_id, lambda status: status['status'] != 'processing')
            self.assertEqual(data['status'], 'success', data)
            self.assertEqual(data['importStats']['sourceFaces'], len(mesh.faces))
            first, = data['versions']
            self.assertEqual(first['source'], 'imported')
            for key in ('modelUrl', 'renderUrl', 'heatmapUrl'):
                self.assertEqual(client.get(first[key]).status_code, 200)
            def foreground(image):
                y, x = np.indices((image.height, image.width))
                return ((x / image.width - .5) / .3) ** 2 + ((y / image.height - .5) / .43) ** 2 < 1, 'fixture', []

            with patch('app.image_purifier._segment', side_effect=foreground):
                photo_import = client.post('/api/reconstruct/import', files={
                    'model': ('配照片.glb', glb, 'model/gltf-binary'),
                    'photo': ('photo.jpg', SAMPLE.read_bytes(), 'image/jpeg'),
                }).raise_for_status()
                paired = self.await_task(client, photo_import.json()['taskId'], lambda status: status['status'] != 'processing')
            self.assertEqual(paired['status'], 'success', paired)
            self.assertEqual(client.get(paired['originalImageUrl']).status_code, 200)
            self.assertEqual(client.get(paired['purifiedImageUrl']).status_code, 200)
            vision.assert_not_called()

    def test_tokenhub_image_extractor_accepts_stream_and_json(self):
        url = 'https://reference-123456.cos.ap-guangzhou.myqcloud.com/side.jpg'
        image = {'choices': [{'delta': {'type': 'image', 'image': {'url': url}}}]}
        self.assertEqual(_image_url(httpx.Response(200, json=image)), url)
        stream = '\n'.join([
            'data: {"choices":[{"delta":{"type":"text","text":"preparing"}}]}',
            'data: ' + json.dumps(image),
            'data: [DONE]',
        ])
        response = httpx.Response(200, headers={'Content-Type': 'text/event-stream'}, text=stream)
        self.assertEqual(_image_url(response), url)

    def await_task(self, client, task_id, done):
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            response = client.get(f'/api/task/{task_id}')
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()
            if done(data):
                return data
            time.sleep(.25)
        self.fail(f'Task did not finish: {data}')

    def test_offline_reconstruction_history_and_downstream(self):
        image = SAMPLE
        with tempfile.TemporaryDirectory(dir=config.OUTPUT_DIR) as folder, \
             patch.object(storage, 'DB_PATH', str(Path(folder) / 'test.sqlite3')), \
             patch.object(config, 'OUTPUT_DIR', folder), \
             patch.dict(os.environ, {'QJQN_PRELOAD_MODELS': 'false', 'QJQN_BIREFNET_ONNX': '', 'U2NET_HOME': folder, 'QJQN_OFFLINE_DEMO': '1'}), \
             patch('app.reconstruction_engine._available', side_effect=lambda name: name == 'hunyuan'), \
             patch('app.hunyuan_engine.model_status', return_value={'status': 'idle', 'device': 'cuda'}), \
             patch('app.agent_pipeline.reconstruct', return_value=(trimesh.creation.icosphere(subdivisions=3), 'hunyuan')), \
             TestClient(app) as client:
            registered = client.post('/api/auth/register', json={'username': 'agent3d-test', 'password': 'agent3d-test-pass'})
            self.assertEqual(registered.status_code, 200, registered.text)
            health = client.get('/health')
            self.assertEqual(health.status_code, 200, health.text)
            self.assertIn({'name': 'hunyuan', 'available': True}, health.json()['singleImageEngines'])
            for route, code in (('/api/reconstruct', 400), ('/api/reconstruct/agentic', 422)):
                for retired in ('silhouette', 'triposr'):
                    rejected = client.post(route, data={'engine': retired},
                                           files={'file': ('vessel.jpg', image.read_bytes(), 'image/jpeg')})
                    self.assertEqual(rejected.status_code, code, rejected.text)
            request = client.post('/api/reconstruct/agentic', data={'engine': 'hunyuan'},
                                  files={'file': ('vessel.jpg', image.read_bytes(), 'image/jpeg')})
            self.assertEqual(request.status_code, 202, request.text)
            task_id = request.json()['taskId']
            status = self.await_task(client, task_id, lambda data: data['status'] != 'processing')
            self.assertEqual(status['status'], 'success', status.get('error'))
            self.assertEqual(status['diagnosis']['source'], 'unavailable')
            self.assertEqual(status['currentVersion'], 'v1')
            for key in ('modelUrl', 'renderUrl', 'heatmapUrl'):
                response = client.get(status['versions'][0][key])
                self.assertEqual(response.status_code, 200, response.text[:100])
            purified = status['purifiedImageUrl']
            self.assertEqual(client.get(purified).headers['content-type'], 'image/png')
            ticket = client.get('/api/files/access', params={'path': purified}).json()['url']
            with TestClient(app, base_url='http://testserver') as stranger:
                self.assertEqual(stranger.get(purified).status_code, 401)
                self.assertEqual(stranger.get(ticket).status_code, 200)
            self.assertEqual(client.get(f'/files/{task_id}/evidence.png').status_code, 404)

            first, = status['versions']
            response = client.post(f'/api/models/{task_id}/refine', json={'instruction': '保持侧背面釉色与纹饰'})
            self.assertEqual(response.status_code, 503, response.text)
            model = client.get(f'/api/model/{task_id}').json()
            self.assertEqual(model['modelUrl'], first['modelUrl'])
            for route in ('/api/measure', '/api/quality'):
                result = client.post(route, json={'modelUrl': model['modelUrl']})
                self.assertEqual(result.status_code, 200, result.text)
            result = client.post('/api/fingerprint/search', json={'modelUrl': model['modelUrl'], 'top': 2})
            self.assertEqual(result.status_code, 200, result.text)
            historical = client.get(f'/api/model/{task_id}', params={'version': 'v1'}).raise_for_status().json()
            self.assertEqual((historical['selectedVersion'], historical['currentVersion']), ('v1', 'v1'))
            self.assertEqual(historical['porcelain']['params'], first['geometry']['params'])
            self.assertEqual(client.get(f'/api/model/{task_id}', params={'version': 'v999'}).status_code, 404)
            self.assertEqual(client.get('/api/models?mode=agentic&summary=true').json()['items'][0]['currentVersion'], 'v1')
            self.assertEqual(client.delete(f'/api/models/{task_id}').status_code, 200)
            self.assertEqual(client.get(first['modelUrl']).status_code, 404)

    def test_cloud_preview_redraw_tool_use_and_manual_refinement(self):
        from app.image_gen import GeneratedImage
        from app.providers import AgentStepResult
        from test_mouth_cavity import bottle

        front = encode_image(Image.new('RGB', (120, 140), '#315cc0'))
        side = encode_image(Image.new('RGB', (120, 140), '#4274c7'))
        y, x = np.indices((140, 120))
        foreground = ((x - 60) / 35) ** 2 + ((y - 75) / 53) ** 2 < 1
        glb = trimesh.Scene(bottle(flat=.92)).export(file_type='glb')
        inspect = ('inspect_closeup', {'region': 'belly', 'reason': '检查腹部'})
        evidence = {'region': 'belly', 'observation': '器腹厚度偏差', 'root_cause': '侧视比例'}
        bone = iter([inspect, ('edit_geometry', {**evidence, 'action': 'adjust_depth', 'value': .88}),
                     inspect, ('edit_geometry', {**evidence, 'action': 'adjust_depth', 'value': .96}),
                     ('finish', {'accept_version': 'v2', 'summary': '回滚后核验当前版本'}),
                     inspect, ('edit_geometry', {**evidence, 'action': 'adjust_depth', 'value': .89}),
                     ('finish', {'accept_version': 'v5', 'summary': '腹部已轻微调薄'})])
        skin = iter([('finish', {'accept_version': 'v4', 'summary': '保留初始贴图'}),
                     ('finish', {'accept_version': 'v6', 'summary': '贴图检查完成'})])
        opinions = iter([True, False, True])
        observed_closeups = []

        def director(messages, tools, **_):
            prompt = str(messages[0]['content'])
            if tools:
                names = {item['name'] for item in tools}
                if names != {'finish', 'defer'}:
                    self.assertNotEqual('edit_geometry' in names, 'retexture' in names)
                stage = 'bone' if '当前阶段 bone' in prompt else 'skin'
                name, args = next(bone if stage == 'bone' else skin)
                if name in ('edit_geometry', 'finish'):
                    from app.vision_agent import CHECKLISTS
                    args = {**args, 'checklist': dict.fromkeys(CHECKLISTS[stage], 'pass')}
                    if name == 'edit_geometry':
                        args['checklist']['silhouette'] = 'fail'
                if name == 'edit_geometry':
                    observed_closeups.extend(part['image_url']['url'] for msg in messages
                                             if isinstance(msg.get('content'), list) and 'image_url' in msg['content'][-1]
                                             for part in msg['content'] if part.get('type') == 'image_url')
                return AgentStepResult('', [{'id': 'tool-fixture', 'type': 'function',
                                            'function': {'name': name, 'arguments': json.dumps(args)}}], None)
            if '输出重建配方' in prompt:
                return AgentStepResult('', [], {'vesselType': '青花瓶', 'mouthExpected': 'covered',
                                                 'surfaceClass': 'painted_fine', 'reasoning': '保留彩绘纹饰'})
            if '第一张实拍正面' in prompt:
                return AgentStepResult('', [], {'score': 95, 'consistent': True, 'defects': [],
                                                 'mouthExpected': 'covered', 'retryGuidance': ''})
            return AgentStepResult('', [], {'improved': next(opinions)})

        with tempfile.TemporaryDirectory(dir=config.OUTPUT_DIR) as directory, \
             patch.object(storage, 'DB_PATH', str(Path(directory) / 'test.sqlite3')), \
             patch.object(config, 'OUTPUT_DIR', directory), \
             patch.dict(os.environ, {'QJQN_PRELOAD_MODELS': 'false', 'GEMINI_API_KEY': 'mock-vlm',
                                     'QJQN_OFFLINE_DEMO': '0', 'QJQN_VISION_PROVIDER': 'gemini',
                                     'QJQN_IMAGE_PROVIDER': 'gemini', 'QJQN_GEMINI_IMAGE_MODEL': 'mock-image',
                                     'TOKENHUB_API_KEY': '', 'QJQN_AGENT_MAX_STEPS': '4'}), \
             patch('app.reconstruction_engine._available', side_effect=lambda name: name == 'hunyuan_cloud'), \
             patch('app.image_purifier._segment', return_value=(foreground, 'BiRefNet', [])), \
             patch('app.image_purifier.generate_view', return_value=GeneratedImage(front, None, 'gemini', 'mock-image')) as image, \
             patch('app.vision_agent.vision_agent_step', side_effect=director), \
             patch('app.agent_pipeline.reconstruct_cloud', return_value=glb) as cloud, \
             patch('app.render_critic.vision_completion', return_value={'score': 83, 'defects': []}), \
             TestClient(app) as client:
            self.assertEqual(client.post('/api/auth/register', json={
                'username': 'agent3d-cloud', 'password': 'agent3d-test-pass',
            }).status_code, 200)
            # Both automatic edits approach the provided measurement. The visual reviewer vetoes the second.
            response = client.post('/api/reconstruct/agentic', data={'aiMultiview': 'true', 'reviewViewsBefore3d': 'true',
                                                                     'depth_width_ratio_override': '.65'},
                                   files={'file': ('front.jpg', front, 'image/jpeg'),
                                          'side_image': ('side.jpg', side, 'image/jpeg')})
            self.assertEqual(response.status_code, 202, response.text)
            task_id = response.json()['taskId']
            path = f'/api/models/{task_id}'
            data = self.await_task(client, task_id, lambda status: status['status'] != 'processing')
            self.assertEqual(data['status'], 'awaiting_review', data.get('error'))
            self.assertEqual(data['recipe']['vesselType'], '青花瓶')
            self.assertEqual(set(data['multiviewUrls']), {'right', 'back', 'left', 'top'})
            self.assertEqual(data['viewMeta']['right']['source'], 'real_photo')
            self.assertEqual(image.call_count, 3)
            cloud.assert_not_called()
            self.assertEqual(client.post(f'{path}/regenerate-view', json={'angle': 'right'}).status_code, 409)
            old_top = data['multiviewUrls']['top']
            self.assertEqual(client.post(f'{path}/regenerate-view', json={'angle': 'top', 'guidance': '保留盖钮'}).status_code, 202)
            data = self.await_task(client, task_id, lambda status: status['viewOperation']['status'] != 'processing')
            self.assertEqual(data['viewOperation']['status'], 'success', data['viewOperation'])
            self.assertNotEqual(data['multiviewUrls']['top'], old_top)
            self.assertIn('保留盖钮', image.call_args.args[0])
            self.assertEqual(client.post(f'{path}/confirm-views').status_code, 202)
            self.assertEqual(client.post(f'{path}/confirm-views').status_code, 409)
            data = self.await_task(client, task_id, lambda status: status['status'] != 'processing')
            self.assertEqual(data['status'], 'success', data.get('error'))
            self.assertEqual(data['currentVersion'], 'v4')
            self.assertEqual([v['id'] for v in data['versions']], ['v1', 'v2', 'v4'])
            self.assertEqual(set(cloud.call_args.args[3]), {'right', 'back', 'left'})
            cloud.assert_called_once()
            closeup = next(entry for entry in data['toolTrace'] if entry['tool'] == 'inspect_closeup')
            self.assertTrue(observed_closeups)
            self.assertEqual(client.get(closeup['imageUrl']).status_code, 200)
            compare = next(item for item in data['toolTrace'] if item.get('outcome') == 'rolled_back')
            self.assertEqual(compare['retainedVersion'], 'v2')
            self.assertEqual(client.get(compare['tripletUrl']).status_code, 200)
            result = client.post(f'{path}/refine', json={'instruction': '保持青花纹饰，仅轻微削薄腹部', 'baseVersion': 'v4', 'mode': 'fast'})
            self.assertEqual(result.status_code, 202, result.text)
            data = self.await_task(client, task_id, lambda status: status['refinement']['status'] != 'processing')
            self.assertEqual(data['refinement']['status'], 'success', data['refinement'])
            self.assertEqual(data['currentVersion'], 'v6')
            self.assertEqual(data['versions'][-1]['parentId'], 'v5')
            initial = client.get(f'/api/model/{task_id}', params={'version': 'v1'}).raise_for_status().json()
            self.assertEqual((initial['selectedVersion'], initial['currentVersion']), ('v1', 'v6'))
            self.assertEqual(initial['modelUrl'], data['versions'][0]['modelUrl'])

    def test_cloud_request_contracts(self):
        glb = pbr_fixture()
        references = {'right': b'right', 'back': b'back', 'left': b'left', 'top': b'top'}

        def tencent_api(request):
            if request.method == 'GET':
                self.assertNotIn('authorization', request.headers)
                return httpx.Response(200, content=glb)
            self.assertTrue(request.headers['authorization'].startswith('TC3-HMAC-SHA256 Credential=test-id/'))
            body = json.loads(request.content)
            if request.headers['x-tc-action'] == 'SubmitHunyuanTo3DProJob':
                self.assertTrue(body['EnablePBR'])
                self.assertEqual(body['ImageBase64'], 'ZnJvbnQ=')
                self.assertEqual([entry['ViewType'] for entry in body['MultiViewImages']], ['left', 'back', 'right'])
                return httpx.Response(200, json={'Response': {'JobId': 'test-job'}})
            self.assertEqual(body, {'JobId': 'test-job'})
            return httpx.Response(200, json={'Response': {
                'Status': 'DONE', 'ResultFile3Ds': [{'Type': 'GLB', 'Url': 'https://cos.ap-guangzhou.myqcloud.com/result.glb'}],
            }})

        uploaded = []
        uploaded_images = []
        def tripo_api(request):
            if request.url.host == 'cdn.tripo3d.ai':
                self.assertNotIn('authorization', request.headers)
                return httpx.Response(200, content=glb)
            self.assertEqual(request.headers['authorization'], 'Bearer test-token')
            if request.url.path == '/v3/files':
                uploaded_images.append(request.content.split(b'\r\n\r\n', 1)[1].split(b'\r\n', 1)[0])
                uploaded.append(f'test-token-{len(uploaded) + 1}')
                return httpx.Response(200, json={'code': 0, 'data': {'file_token': uploaded[-1]}})
            if request.method == 'POST':
                self.assertTrue(request.url.path.endswith('/multiview-to-model'))
                body = json.loads(request.content)
                self.assertEqual(body['inputs'], uploaded)
                self.assertEqual(uploaded_images, [b'front', b'left', b'back', b'right'])
                self.assertTrue(body['pbr'])
                return httpx.Response(200, json={'code': 0, 'data': {'task_id': 'test-job'}})
            return httpx.Response(200, json={'code': 0, 'data': {
                'status': 'success', 'output': {'model_url': 'https://cdn.tripo3d.ai/result.glb'},
            }})

        for engine, handler, environment in (
            (hunyuan_cloud_engine, tencent_api, {'TENCENTCLOUD_SECRET_ID': 'test-id', 'TENCENTCLOUD_SECRET_KEY': 'test-key', 'TOKENHUB_API_KEY': ''}),
            (tripo_cloud_engine, tripo_api, {'TRIPO_API_KEY': 'test-token'}),
        ):
            with self.subTest(engine=engine.__name__), patch.dict(os.environ, environment):
                client = httpx.Client(transport=httpx.MockTransport(handler))
                with patch.object(engine.httpx, 'Client', return_value=client):
                    self.assertEqual(engine.reconstruct(b'front', lambda *args: None, views=references), glb)

    def test_pbr_service_rejects_untextured_glb(self):
        from app.cloud_3d import validate_pbr_glb

        with self.assertRaises(ProviderError):
            validate_pbr_glb(trimesh.Scene(trimesh.creation.box()).export(file_type='glb'))
        validate_pbr_glb(pbr_fixture())

    def test_tokenhub_submits_pbr_and_keeps_key_off_cos(self):
        glb = pbr_fixture()
        calls = []

        def api(request):
            calls.append((request.url.host, request.url.path))
            if request.method == 'GET':
                self.assertNotIn('authorization', request.headers)
                return httpx.Response(200, content=glb)
            self.assertEqual(request.headers['authorization'], 'Bearer tokenhub-test-key')
            self.assertEqual(request.url.host, 'tokenhub.tencentmaas.com')
            payload = json.loads(request.content)
            if request.url.path.endswith('/submit'):
                self.assertEqual(payload, {
                    'model': 'hy-3d-3.1', 'image_base64': 'ZnJvbnQ=', 'enable_pbr': True, 'face_count': 120000,
                    'multi_view_images': [{'view_type': 'right', 'view_image_url': 'https://asset.cos.ap-guangzhou.tencentcos.cn/right.jpg'}],
                })
                return httpx.Response(200, json={'id': 'job-1', 'status': 'queued'})
            self.assertEqual(payload, {'model': 'hy-3d-3.1', 'id': 'job-1'})
            return httpx.Response(200, json={
                'status': 'completed', 'data': [{'type': 'glb', 'url': 'https://asset.cos.ap-guangzhou.tencentcos.cn/result.glb'}],
            })

        with patch.dict(os.environ, {
            'TOKENHUB_API_KEY': 'tokenhub-test-key',
            'QJQN_TOKENHUB_ENDPOINT': 'https://tokenhub.tencentmaas.com',
            'QJQN_TOKENHUB_3D_MODEL': 'hy-3d-3.1',
        }):
            self.assertTrue(hunyuan_cloud_engine.is_available())
            self.assertTrue(hunyuan_cloud_engine.uses_hosted_views())
            client = httpx.Client(transport=httpx.MockTransport(api))
            with patch.object(hunyuan_cloud_engine.httpx, 'Client', return_value=client):
                self.assertEqual(hunyuan_cloud_engine.reconstruct(
                    b'front', lambda *_: None, views={'right': 'https://asset.cos.ap-guangzhou.tencentcos.cn/right.jpg'},
                ), glb)
        self.assertEqual(calls, [
            ('tokenhub.tencentmaas.com', '/v1/api/3d/submit'),
            ('tokenhub.tencentmaas.com', '/v1/api/3d/query'),
            ('asset.cos.ap-guangzhou.tencentcos.cn', '/result.glb'),
        ])

    def test_critic_renders_pbr_base_color(self):
        mesh = trimesh.creation.box()
        mesh.visual = trimesh.visual.TextureVisuals(
            uv=np.zeros((len(mesh.vertices), 2)),
            material=trimesh.visual.material.PBRMaterial(
                baseColorTexture=Image.new('RGB', (4, 4), (15, 45, 230)),
                baseColorFactor=[1., 1., 1., 1.],
            ),
        )
        pixels = np.asarray(_render([mesh], mesh.bounds), dtype=int)
        self.assertGreater(int((pixels[:, :, 2] - pixels[:, :, 0] > 100).sum()), 10000)


if __name__ == '__main__':
    unittest.main()
