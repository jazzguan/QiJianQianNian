import base64
import os
import unittest
from unittest.mock import patch

import httpx
import numpy as np
from PIL import Image

from app.image_gen import GeneratedImage, generate_view, image_gen_status
from app.image_purifier import encode_image, synthesize
from app.providers import ProviderError
from app.vision_diagnose import diagnose


class ImageGenerationTests(unittest.TestCase):
    def setUp(self):
        self.jpeg = encode_image(Image.new('RGB', (80, 100), '#3e78d0'))
        self.env = patch.dict(os.environ, {'QJQN_OFFLINE_DEMO': '0', 'QJQN_IMAGE_PROVIDER': 'auto',
                                          'GEMINI_API_KEY': '', 'OPENAI_API_KEY': '', 'TOKENHUB_API_KEY': ''})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_openai_multipart_and_auto_fallback(self):
        calls = []

        def service(request):
            calls.append(request)
            self.assertEqual(request.url.path, '/v1/images/edits')
            self.assertEqual(request.content.count(b'name="image[]"'), 2)
            self.assertIn(b'1024x1024', request.content)
            self.assertEqual(request.headers['authorization'], 'Bearer mock-openai')
            return httpx.Response(200, json={'data': [{'b64_json': base64.b64encode(self.jpeg).decode()}]})

        with patch.dict(os.environ, {'GEMINI_API_KEY': 'mock-gemini', 'QJQN_GEMINI_IMAGE_MODEL': 'mock-model',
                                     'OPENAI_API_KEY': 'mock-openai', 'OPENAI_BASE_URL': 'https://api.openai.com/v1'}):
            self.assertEqual(image_gen_status()['imageProvider'], 'gemini')
            client = httpx.Client(transport=httpx.MockTransport(service))
            with patch('app.image_gen.post_json', side_effect=ProviderError('fixture')), \
                 patch('app.image_gen.httpx.Client', return_value=client):
                result = generate_view('生成右侧图', [self.jpeg, self.jpeg])
            self.assertEqual(result.provider, 'openai')
            self.assertEqual(result.data, self.jpeg)
            self.assertEqual(len(calls), 1)

    def test_tokenhub_keeps_hosted_reference(self):
        url = 'https://fixture.cos.ap-guangzhou.tencentcos.cn/reference.jpg'
        with patch.dict(os.environ, {'TOKENHUB_API_KEY': 'mock-token',
                                     'QJQN_TOKENHUB_IMAGE_MODEL': 'hy-image-v3.5-preview'}), \
             patch('app.image_gen.tokenhub_image_engine.edit', return_value=(self.jpeg, url)):
            result = generate_view('生成俯视图', [self.jpeg])
        self.assertEqual((result.provider, result.hosted_url), ('tokenhub', url))

    def test_synthesis_uses_side_photo_and_retries_top_once(self):
        image = Image.new('RGBA', (80, 100), '#3e78d0')
        y, x = np.indices((100, 80))
        mask = ((x - 40) / 25) ** 2 + ((y - 50) / 36) ** 2 < 1
        image.putalpha(Image.fromarray(np.uint8(mask * 255)))
        diagnosis = diagnose(self.jpeg, use_vision=False)
        judgments = [
            {'score': 92, 'consistent': True, 'defects': [], 'retryGuidance': ''},
            {'score': 93, 'consistent': True, 'defects': [], 'retryGuidance': ''},
            {'score': 60, 'consistent': False, 'defects': ['瓶口被封'], 'retryGuidance': '看见内壁'},
            {'score': 89, 'consistent': True, 'defects': [], 'retryGuidance': ''},
        ]
        native = {}

        def save_source(angle, photo):
            native[angle] = photo
            return f'{angle}.source.png'

        with patch('app.image_purifier.image_edit_configured', return_value=True), \
             patch('app.image_purifier._segment', return_value=(mask, 'BiRefNet', [])), \
             patch('app.image_purifier.generate_view', return_value=GeneratedImage(self.jpeg, None, 'gemini', 'fixture')) as gen, \
             patch('app.vision_agent.validate_generated_view', side_effect=judgments):
            views, _, meta = synthesize(image, diagnosis, side=image, recipe={'mouthExpected': 'open', 'hasGoldRim': True},
                                        save_part_source=save_source)
        self.assertEqual(set(views), {'right', 'back', 'left', 'top'})
        self.assertEqual(meta['right']['source'], 'real_photo')
        self.assertEqual({angle: photo.size for angle, photo in native.items()}, {'right': (80, 100), 'left': (80, 100)})
        self.assertEqual(meta['left']['partSourceUrl'], 'left.source.png')
        self.assertNotIn('partSourceUrl', meta['back'])
        self.assertEqual(meta['top']['attempts'], 2)
        self.assertEqual(meta['top']['score'], 89)
        self.assertEqual(gen.call_count, 4)
        self.assertTrue(all(len(call.args[1]) == 2 for call in gen.call_args_list))
        self.assertIn('看见内壁', gen.call_args.args[0])
        self.assertIn('窄金边', gen.call_args.args[0])
