import base64
import io
import unittest
from unittest.mock import patch

import numpy as np
import trimesh
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.main import app
from app.profile_geometry import height_from_catalog
from app import profile_study


def vase(width):
    image = Image.new('RGBA', (200, 230))
    painter = ImageDraw.Draw(image)
    painter.polygon([(74, 29), (126, 29), (126, 59), (100 + width, 90), (100 + width, 162),
                     (128, 205), (72, 205), (100 - width, 162), (100 - width, 90), (74, 59)],
                    fill=(165, 183, 169, 255))
    output = io.BytesIO()
    image.save(output, 'PNG')
    return output.getvalue()


class ProfileGeometryTest(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_profile_calibrates_mesh_and_leaves_hidden_measurements_unknown(self):
        result = self.client.post('/api/profiles/reconstruct',
                                  files={'front': ('front.png', vase(67), 'image/png'),
                                         'side': ('side.png', vase(34), 'image/png')},
                                  data={'scale_mm': 180, 'mouth': 'open'})
        self.assertEqual(result.status_code, 200, result.text[:160])
        payload = result.json()
        profile = payload['profile']
        self.assertEqual(profile['unit'], 'mm')
        self.assertAlmostEqual(profile['measurements']['bellyDepthWidthRatio']['value'], .5, delta=.035)
        self.assertIsNone(profile['measurements']['capacity']['value'])
        self.assertTrue(all(row['evidence'] == 'unobserved' for row in profile['innerProfile']))
        self.assertAlmostEqual(sum(profile['evidenceCoverage'].values()), 1, delta=.002)
        model = io.BytesIO(base64.b64decode(payload['modelUrl'].split(',', 1)[1]))
        scene = trimesh.load(model, file_type='glb', force='scene')
        self.assertAlmostEqual(scene.extents[1], .18, places=4)
        self.assertIn('180', payload['diagram']['svg'] + str(profile['outerProfile'][-1]['y']))
        self.assertIn('$INSUNITS\n70\n4', payload['diagram']['dxf'])

    def test_scale_anchor_and_corrupt_input(self):
        self.assertEqual(height_from_catalog('Diameter: 12 cm; Overall: 32.1 cm (12 5/8 in.)'), 321)
        self.assertEqual(height_from_catalog('Overall: 13.9 x 16.4 cm (5 1/2 in.)'), 139)
        result = self.client.post('/api/profiles/reconstruct', files={'front': ('bad.jpg', b'invalid', 'image/jpeg')})
        self.assertEqual(result.status_code, 422)

    def test_catalogue_projection_and_shape_search(self):
        listing = self.client.get('/api/profiles/catalog').json()
        self.assertTrue(listing['items'])
        item = self.client.get(f"/api/profiles/catalog/{listing['items'][0]['id']}").json()
        points = [[point['r'], point['y']] for point in item['profile']['outerProfile']]
        result = self.client.post('/api/profiles/search', json={'points': points}).json()
        self.assertEqual(result['matches'][0]['id'], item['item']['id'])
        self.assertTrue(np.isfinite(result['position']).all())

    def test_profile_routes_are_available_after_a_direct_refresh(self):
        from pathlib import Path
        if not (Path(__file__).resolve().parents[1] / 'dist' / 'index.html').exists():
            self.skipTest('Run npm run build to verify the production frontend.')
        for route in ('/reconstruction', '/shape-reconstruction', '/shape-space', '/shape-learning', '/shape-study'):
            self.assertEqual(self.client.get(route).status_code, 200, route)
        for route in ('/shape-evolution', '/shape-lab', '/comparison', '/quality', '/engine-compare'):
            self.assertEqual(self.client.get(route).status_code, 404, route)

    def test_shape_explanation_keeps_only_numbered_claims_and_museum_evidence(self):
        items = self.client.get('/api/profiles/catalog').json()['items']
        meiping = next(item for item in items if item['category'] == '梅瓶' and item['dynasty'] == '明')
        with patch('app.profile_routes.text_completion',
                   return_value='馆方编目可以核对年代[1]。这句没有出处。口径是 500 [1]。无效出处[99]。'):
            response = self.client.post('/api/profiles/compare/explain',
                                        json={'ids': [meiping['id']], 'question': '这件器物的形制如何？'})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['answer'], '馆方编目可以核对年代[1]。')
        self.assertIsNone(data['facts'][0]['right'])
        self.assertEqual({citation['kind'] for citation in data['citations']},
                         {'catalogue', 'measurement', 'neighbor', 'reading'})

    def test_study_resumes_and_checks_sus(self):
        with patch.object(profile_study.secrets, 'choice', return_value='B'), patch.object(profile_study, 'LEARNING_SECONDS', 0):
            token = self.client.post('/api/profiles/study/start').json()['token']
            url = '/api/profiles/study/' + token
            correct = [question[2] for question in profile_study.QUESTIONS]
            self.assertEqual(self.client.get(url).json()['stage'], 'pre')
            self.assertEqual(self.client.post(url + '/answers', json={'choices': correct}).json()['stage'], 'learn')
            self.assertEqual(self.client.post(url + '/continue').json()['stage'], 'post')
            self.assertEqual(self.client.post(url + '/answers', json={'choices': correct[::-1]}).json()['stage'], 'sus')
            self.assertEqual(self.client.post(url + '/answers', json={'choices': [5, 1] * 5}).json()['stage'], 'completed')
            self.assertEqual(self.client.get(url).json()['result']['sus'], 100)
