"""Offline regressions for vessel-independent planning and evidence gates."""
import io
import json
import unittest
from unittest.mock import patch

import numpy as np
import trimesh
from PIL import Image, ImageDraw

from app.agent_pipeline import (
    _can_open_mouth, _check_depth, _check_front_projection, _regularize_round, _same_locked_geometry, _shape_views,
    _plan_single_photo, _single_photo_trial,
)
from app.hanging_rings import (
    RingProfile, _check_profile, _measure_annulus, _passes_lug, independent_rings, split_textured,
)
from app.image_purifier import encode_image, right_anchor, usable_reference
from app.mouth_cavity import geometry_parts, open_mouth, welded_geometry
from app.part_repair import _relief_outline
from app.providers import AgentStepResult, ProviderFormatError
from app.reconstruction_engine import TURBO_ENGINE, agent_engine
from app.structure import paired_holes, structure_state
from app.upload_surface import _unseen_glaze
from app.vision_agent import CHECKLISTS, _arguments, _stage_tools, normalize_plan, plan_reconstruction, run_agent_loop
from app.vision_diagnose import normalize_diagnosis
from test_mouth_cavity import bottle


def step(name, **args):
    call = dict(id='fixture', type='function', function=dict(name=name, arguments=json.dumps(args)))
    return AgentStepResult('', [call], None)


class PlanningTests(unittest.TestCase):
    def test_single_photo_limits_cost_and_honors_director_abstention(self):
        engines = ['hunyuan', TURBO_ENGINE]
        for condition, proposed, available, directed, expected in [
            ('intact', ['top', 'left', 'back', 'right'], engines, True, ['left']),
            ('intact', [], engines, True, []), ('unknown', ['right'], engines, True, []),
            ('damaged', ['right'], engines, True, []), ('intact', ['right'], engines, False, []),
            ('intact', ['right'], ['hunyuan'], True, []),
        ]:
            raw = dict(condition=condition, generateAngles=proposed)
            recipe = vars(normalize_plan(raw, normalize_diagnosis({}), {})).copy()
            _plan_single_photo(recipe, raw, available, directed)
            self.assertEqual(recipe['generateAngles'], expected)
            self.assertEqual(recipe['useAiMultiview'], bool(expected))

    def test_single_photo_compares_real_silhouettes_and_falls_back_without_an_operator(self):
        from types import SimpleNamespace
        surface = SimpleNamespace(width=18., mask=np.ones((300, 180), dtype=bool))
        for width, score, used in [(18., 88, True), (10., 99, False), (18., 60, False),
                                   (18., None, False), (None, 93, False)]:
            def generate(task, version, engine, front, views, refs, **opts):
                refs['shapeInputAngles'] = ['front', *views]
                extent = width if engine == TURBO_ENGINE else 15.
                if extent is None:
                    raise RuntimeError('candidate failed')
                box = trimesh.creation.box([extent, 30., 12.]).apply_translation([0., 15., 0.])
                return trimesh.Scene(box)
            report = dict(angle='right')
            meta = dict(source='ai_inferred', consistent=True, score=score)
            refs = dict(recipe=dict(singlePhotoCheck=report, attachmentType='none'), viewMeta=dict(right=meta))
            with patch('app.agent_pipeline._generate', side_effect=generate) as calls:
                scene, engine = _single_photo_trial('id', None, {'right': b'inferred'}, refs, {}, surface, None)
            self.assertEqual(report['used'], used, report)
            self.assertEqual(engine, TURBO_ENGINE if used else 'hunyuan')
            self.assertEqual(refs['shapeInputAngles'], ['front', 'right'] if used else ['front'])
            self.assertEqual(calls.call_count, 2 if score and score >= 70 else 1)
            self.assertFalse(usable_reference(meta, texture=True))
            self.assertAlmostEqual(scene.extents[0], 18. if used else 15.)

    def test_depth_requires_an_improvement_against_a_paired_measurement(self):
        def assessed(ratio):
            return ({'measurements': {'depthRatio': ratio}},)
        for hint in ({'depthRatio': .7}, {'sideEvidence': {'source': 'unverified', 'ratio': .7}}):
            with self.assertRaisesRegex(ValueError, '正侧面'):
                _check_depth(assessed(.9), assessed(.7), hint)
        pair = {'sideEvidence': {'source': 'photo-pair', 'ratio': .7}}
        _check_depth(assessed(.9), assessed(.8), pair)
        for ratio in (.9, 1., .43, None):
            with self.assertRaisesRegex(ValueError, '厚宽比'):
                _check_depth(assessed(.9), assessed(ratio), pair)

    def test_frontal_symmetry_alone_does_not_authorize_rounding(self):
        with patch('app.agent_pipeline.eligible_round_vessel') as detect:
            self.assertIsNone(_regularize_round(None, None, None, None, None, None,
                                                {'axisSymmetric': True}, None, None))
            detect.assert_not_called()

    def test_local_loss_cannot_hide_behind_better_global_overlap(self):
        photo = np.zeros((384, 256), bool)
        photo[:, 28:228] = True
        before = photo.copy()
        before[200:340, 28:38] = False
        after = photo.copy()
        after[44:72, 213:228] = False
        with self.assertRaisesRegex(ValueError, '右侧.*局部轮廓'):
            _check_front_projection(photo, before, after)
        with self.assertRaisesRegex(ValueError, '没有更贴近'):
            _check_front_projection(photo, photo, photo, require_improvement=True)
        _check_front_projection(photo, before, photo, require_improvement=True)

    def test_no_automatic_mirroring_or_implicit_generated_views(self):
        patch_recipe = {'side_wrap_mode': 'mirror'}
        recipe = normalize_plan({'textureRecipe': patch_recipe}, normalize_diagnosis({}), {})
        self.assertNotEqual(recipe.textureRecipe.side_wrap_mode, 'mirror')
        with self.assertRaisesRegex(ValueError, '镜像'):
            _arguments('retexture', dict(recipe_patch=patch_recipe, region='back',
                                         observation='无背面', root_cause='仅正面'))
        names = {t['name'] for t in _stage_tools('skin', {'canGenerateViews': False})}
        self.assertTrue(names.isdisjoint({'regenerate_view', 'rerun_3d_generation'}))
        self.assertIn('retexture', names)

    def test_broken_wall_overrides_ear_guess_and_generation(self):
        recipe = normalize_plan(dict(condition='damaged', attachmentType='open_ears', generateAngles=['back']),
                                normalize_diagnosis({}), {})
        self.assertEqual(recipe.attachmentType, 'unknown')
        self.assertFalse(recipe.useAiMultiview)
        self.assertIn('belly', recipe.watchRegions)
        state = structure_state(None, None, vars(recipe), {}, {}, {'mouthState': 'sealed'}, True)
        self.assertEqual({t['name'] for t in _stage_tools('bone', state)},
                         {'inspect_closeup', 'finish', 'defer', 'rollback'})
        self.assertFalse(_can_open_mouth(dict(condition='damaged', mouthEvidence='front'), None, {}, {}))
        with self.assertRaisesRegex(ValueError, '残损'):
            open_mouth(trimesh.Scene(bottle()), .55, vars(recipe))

    def test_short_retry_preserves_evidence_but_cannot_request_new_views(self):
        photo = encode_image(Image.new('RGB', (70, 90), '#739288'))
        retry = AgentStepResult('', [], dict(condition='intact', attachmentType='hanging_rings',
                                             viewRoles={'RIGHT': 'shape_only'}))
        with patch('app.vision_agent.vision_agent_step', side_effect=[ProviderFormatError('truncated'), retry]) as model:
            recipe, _ = plan_reconstruction(photo, photo, use_vision=True, strict=True)
        self.assertEqual(model.call_count, 2)
        self.assertEqual(recipe.viewRoles, {'right': 'shape_only'})
        self.assertEqual(recipe.generateAngles, ())
        self.assertEqual(recipe.attachmentType, 'hanging_rings')

    def test_failed_planning_disables_unreviewed_generation(self):
        photo = encode_image(Image.new('RGB', (72, 92), '#739288'))
        with patch('app.vision_agent.vision_agent_step', side_effect=ProviderFormatError('truncated')):
            recipe, observed = plan_reconstruction(photo, use_vision=True)
        self.assertFalse(observed)
        self.assertFalse(recipe.useAiMultiview)
        self.assertEqual(recipe.attachmentType, 'unknown')

    def test_plan_can_choose_only_usable_angles_and_engines(self):
        plan = dict(watchRegions=['foot', 'foot', {}, 'invalid'], generateAngles=['top', 'back', 'right'],
                    preferredEngine=TURBO_ENGINE, viewRoles={'LEFT': 'exclude', 'top': 'invalid'})
        recipe = normalize_plan(plan, normalize_diagnosis({}), {'left': b'a', 'right': b'b'})
        self.assertEqual(recipe.watchRegions, ('foot',))
        self.assertEqual(recipe.generateAngles, ('back', 'top'))
        self.assertEqual(recipe.viewRoles, {'left': 'exclude'})
        meta = dict(left={'role': 'exclude'}, right={'role': 'reference_only'},
                    back={'source': 'ai_inferred', 'consistent': True, 'score': 60})
        views = dict.fromkeys((*meta, 'top'), b'image')
        self.assertFalse(_shape_views(views, meta))
        meta['right'] = dict(source='real_photo', role='shape_only')
        self.assertEqual(list(_shape_views(views, meta)), ['right'])
        self.assertIsNone(right_anchor(views, meta, 'back'))
        self.assertFalse(usable_reference({'source': 'ai_inferred'}, texture=True))
        self.assertTrue(usable_reference(dict(source='ai_inferred', score=82, consistent=True), texture=True))
        with patch('app.reconstruction_engine._available', return_value=True):
            self.assertEqual(agent_engine('auto', multiview=True, preferred=recipe.preferredEngine), TURBO_ENGINE)
            self.assertNotEqual(agent_engine('auto', multiview=False, preferred=TURBO_ENGINE), TURBO_ENGINE)
            self.assertNotEqual(agent_engine('auto', multiview=True, high_quality=True, preferred=TURBO_ENGINE), TURBO_ENGINE)
            self.assertEqual(agent_engine('hunyuan', multiview=True, preferred=TURBO_ENGINE), 'hunyuan')

    def test_only_paired_holes_and_real_side_can_enable_separation(self):
        class Surface:
            mask = np.ones((100, 100), dtype=bool)

        recipe = dict(attachmentType='hanging_rings', condition='intact')
        left, right = (np.full(8, 26), np.arange(22, 30)), (np.full(8, 27), np.arange(70, 78))
        with patch('app.structure.photo_lip'), patch('app.structure._handle_holes', return_value=[left]) as holes, \
                patch('app.structure.registered_handle_passages', return_value=[True, True]):
            self.assertEqual(paired_holes(Surface(), recipe), [])
            holes.return_value = [left, right]
            self.assertEqual(len(paired_holes(Surface(), recipe)), 2)
            self.assertEqual(paired_holes(Surface(), {'attachmentType': 'none'}), [])
            for source, role, supported, enabled in [
                ('real_photo', 'shape_only', True, True), ('real_photo', 'reference_only', True, False),
                ('real_photo', 'exclude', True, False), ('ai_inferred', 'shape_texture', True, False),
                ('real_photo', 'shape_texture', False, False),
            ]:
                state = structure_state(bottle(), Surface(), recipe, {'left': b'photo'},
                                        {'left': dict(source=source, role=role)}, {}, False, can_split=supported)
                self.assertIn('attachments', state['geometryIssues'])
                names = {t['name'] for t in _stage_tools('bone', state)}
                self.assertEqual('separate_rings' in names, enabled)
                self.assertNotIn('repair_part', names)

    def test_missing_checklist_or_known_issue_cannot_be_declared_passed(self):
        finish = dict(accept_version='v1', summary='外观通过')
        complete = dict.fromkeys(CHECKLISTS['bone'], 'pass')
        for issues, check in [({}, {}), ({'mouth_cavity': '封口'}, complete)]:
            trace = []
            calls = [step('finish', **finish, checklist=check), step('defer', reason='证据不足', next_step='补俯视图')]
            with patch('app.vision_agent.vision_agent_step', side_effect=calls):
                passed = run_agent_loop(lambda: (dict(version='v1', geometryIssues=issues), []),
                                        lambda *_: self.fail('不允许执行'), trace.append, stage='bone')
            self.assertFalse(passed)
            self.assertEqual(trace[0]['status'], 'rejected')
            self.assertIs(trace[-1]['stagePassed'], False)

    def test_truncated_history_requires_a_fresh_complete_review(self):
        for value, passed in [('minor', True), ('fail', False)]:
            replies = [ProviderFormatError('truncated'), AgentStepResult('', [], {
                'summary': '核对口沿与器足完成', 'checklist': dict.fromkeys(CHECKLISTS['bone'], value)})]
            trace = []
            with patch('app.vision_agent.vision_agent_step', side_effect=replies) as service, \
                    patch('app.vision_agent.provider_status', return_value={'vlmProvider': 'chat-completions'}):
                result = run_agent_loop(lambda: (dict(version='v2'), [b'current grid']),
                                        lambda *_: self.fail('不得再次修改'), trace.append, stage='bone')
            self.assertEqual(result, passed)
            self.assertTrue(trace[-1]['snapshotReview'])
            self.assertEqual(trace[-1]['version'], 'v2')
            self.assertEqual(service.call_args.args[1][0]['name'], 'submit_review')


class GeometryTests(unittest.TestCase):
    def test_same_outer_diameter_different_strands_and_occluded_crown(self):
        for inner in (36, 48, 64):
            photo = Image.new('RGB', (200, 200), '#535853')
            draw = ImageDraw.Draw(photo)
            draw.ellipse((20, 20, 180, 180), fill='#acc2a9')
            draw.ellipse((100 - inner, 100 - inner, 100 + inner, 100 + inner), fill='#535853')
            draw.rectangle((78, 0, 122, 78), fill='#789370')
            profile = _measure_annulus(np.asarray(photo), 103, 98, 78)
            self.assertAlmostEqual(profile.width_ratio, (80 - inner) / 160, delta=.013)
        draw.ellipse((20, 20, 180, 180), fill='#acc2a9')
        with self.assertRaises(ValueError):
            _measure_annulus(np.asarray(photo), 103, 98, 78)

    def test_closed_thin_ring_cannot_pass_by_matching_outer_diameter_alone(self):
        profile = RingProfile(outer=5., inner=3.)
        for width, allowed in [(1., True), (.65, False), (1.35, False)]:
            ring = trimesh.creation.torus(major_radius=5 - width, minor_radius=width)
            ring.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0]))
            self.assertTrue(ring.is_volume)
            if allowed:
                self.assertAlmostEqual(_check_profile(ring, profile)['widthRatio'], .20, places=3)
            else:
                with self.assertRaisesRegex(ValueError, '粗细'):
                    _check_profile(ring, profile)

    def test_unseen_glaze_keeps_front_motif_without_mirroring_it_behind(self):
        pixels = np.full((96, 361, 3), [104, 140, 130], dtype=np.uint8)
        for x in (12, 90, 168, 240):
            pixels[40:55, x:x+7] = [212, 70, 40]
        result = np.asarray(_unseen_glaze(Image.fromarray(pixels)))
        np.testing.assert_array_equal(result[:, :46], pixels[:, :46])
        for x in (90, 168, 240):
            np.testing.assert_array_equal(result[47, x + 3], [104, 140, 130])

    def test_collapsed_faces_are_removed_on_copy_without_filling_a_gap(self):
        source = bottle()
        source.faces = np.vstack((source.faces, [[0, 0, 1], [1, 1, 2]]))
        count = len(source.faces)
        self.assertFalse(source.is_watertight)
        edited, mouth = open_mouth(trimesh.Scene(source), .55)
        self.assertEqual(mouth.state, 'open')
        self.assertTrue(welded_geometry(geometry_parts(edited)).is_volume)
        self.assertEqual(len(source.faces), count)
        source.update_faces(np.arange(count) > 0)
        with self.assertRaises(ValueError):
            open_mouth(trimesh.Scene(source), .55)

    def test_non_gilded_attachment_needs_continuous_edges(self):
        pixels = np.full((90, 96, 4), [146, 170, 175, 255], dtype=np.uint8)
        mask = pixels[..., 3] > 0
        self.assertIsNone(_relief_outline(pixels, mask))
        pixels[4:86, 30:66, :3] = [100, 136, 146]
        edge = _relief_outline(pixels, mask)
        self.assertTrue(edge[45, 47])
        self.assertFalse(edge[45, 5])

    def test_crown_must_enter_a_lug_and_lower_crossing_must_clear_body(self):
        mask = np.zeros((101, 101), bool)
        mask[20:65, 10:90] = True
        mask[25:35, 65:75] = False
        self.assertTrue(_passes_lug(np.array([[6, 21, 0], [9, 6, 0]]), mask))
        self.assertFalse(_passes_lug(np.array([[6, 21, 0], [9, 15, 0]]), mask))
        self.assertFalse(_passes_lug(np.array([[0, 21, 0], [9, 6, 0]]), mask))

    def test_textured_rings_stay_separate_after_glb_roundtrip(self):
        parts = [bottle(), *(trimesh.creation.torus(major_radius=2, minor_radius=.3).apply_translation([x, 21, 0])
                             for x in (-10, 10))]
        original = trimesh.Scene(parts)
        combined = welded_geometry(parts)
        combined.visual = trimesh.visual.TextureVisuals(uv=np.zeros((len(combined.vertices), 2)),
                                                       image=Image.new('RGB', (8, 8), '#779088'))
        scene = split_textured(combined, parts)
        out = trimesh.load_scene(io.BytesIO(scene.export(file_type='glb')), file_type='glb', process=False)
        self.assertEqual(set(out.geometry), {'vessel', 'ring_left', 'ring_right'})
        self.assertEqual(independent_rings(welded_geometry(geometry_parts(out))), 2)
        self.assertTrue(_same_locked_geometry(original, out))
        out.geometry['ring_left'].vertices[0, 1] += .01
        self.assertFalse(_same_locked_geometry(original, out))


if __name__ == '__main__':
    unittest.main()
