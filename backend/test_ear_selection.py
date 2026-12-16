import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from app import ear_selection as selection
from app.part_repair import PartCrop
from app.vision_agent import choose_ear_mesh
from app.providers import ProviderError


class EarSelectionTests(unittest.TestCase):
    def setUp(self):
        self.crop = PartCrop(Image.new('RGBA', (60, 90), 'white'), (.1, .1, .4, .3))
        self.parts = [selection.EarCandidate(k, 'mock', self.crop, None, .9) for k in 'ABC']
        self.surface = SimpleNamespace(width=20.)
        self.metrics = [dict(id=k, silhouette=s, score=s, aperture=a)
                        for k, s, a in zip('ABC', [.88, .86, .93], [.65, .71, .08])]

    def run_choice(self, vote):
        judge = Mock(return_value=vote)
        with patch.object(selection, '_measure', side_effect=self.metrics), \
                patch.object(selection, '_panel', return_value=b'panel') as panel:
            winner, log = selection.select_ear(self.parts, self.crop, self.surface, 'left', b'', judge, [],
                                                lambda side, data: 'panel.png')
        self.assertEqual([c.label for c in panel.call_args.args[-1]], [i['id'] for i in log['candidates']])
        self.assertEqual(log['imageUrl'], 'panel.png')
        self.assertEqual(winner.label, log['selected'])
        return winner, log, judge

    def test_vision_may_choose_runner_up_but_never_blocked_hole(self):
        winner, log, _ = self.run_choice(('B', '上端连接保留更完整'))
        self.assertIs(winner, self.parts[1])
        self.assertEqual(log['source'], 'vision')
        self.assertEqual(log['rejected'][0]['id'], 'C')
        for vote in (None, ('C', '错误编号')):
            self.assertIs(self.run_choice(vote)[0], self.parts[0])

    def test_reject_all_is_not_an_offline_fallback(self):
        with self.assertRaisesRegex(ValueError, '保留原版本'):
            self.run_choice(('reject', '两侧均有缺失'))

    def test_large_regression_or_single_candidate(self):
        self.metrics[1]['score'] = .65
        self.assertIs(self.run_choice(('B', '更光滑'))[0], self.parts[0])
        self.metrics[1]['silhouette'] = .4
        _, log, judge = self.run_choice(None)
        self.assertEqual(log['source'], 'single')
        judge.assert_not_called()
        self.metrics[0]['silhouette'] = .4
        with self.assertRaisesRegex(ValueError, '共同轮廓'):
            self.run_choice(None)

    def test_unavailable_or_malformed_visual_answer(self):
        with patch('app.vision_agent.provider_status', return_value={'visionConfigured': True}), \
                patch('app.vision_agent._visual_result', side_effect=[ProviderError('timeout'),
                       {'choice':'Z','reason':'未知'}, {'choice':'A','reason':'形状吻合'}]):
            self.assertIsNone(choose_ear_mesh('left', b'', self.metrics))
            self.assertIsNone(choose_ear_mesh('left', b'', self.metrics))
            self.assertEqual(choose_ear_mesh('left', b'', self.metrics), ('A', '形状吻合'))

    def test_source_is_visible_behind_alpha(self):
        photo = Image.new('RGBA', (20, 20), (120, 130, 140, 0))
        _, ref = selection._reference(PartCrop(photo, self.crop.bounds), self.surface)
        self.assertEqual(ref.getpixel((160, 160)), (120, 130, 140, 0))
