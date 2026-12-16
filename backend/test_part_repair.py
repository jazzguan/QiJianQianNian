import unittest
from unittest.mock import patch

import numpy as np
import trimesh
from PIL import Image, ImageDraw

from app.agent_pipeline import _can_open_mouth, _guard_geometry, _same_locked_geometry, _set_mouth_evidence
from app.front_surface import FrontSurface
from app.image_purifier import encode_image, open_reference
from app.part_repair import (
    PartCrop, _check_ear_crop, _ear_inputs, _ear_root_mask, _rebuild_ears, _same_attachment, _side_crop, _smooth_matte, _two_view_ear_hull,
    _ear_attempts, _guided_boundary, _refine_mount, repair_part,
)
from app.render_critic import render_ab_triplet, render_gray_6view
from app.upload_surface import apply_repaired_part_texture, upload_texture
from app.upload_topology import _handle_holes, frontal_coverage, photo_lip, registered_handle_passages
from test_mouth_cavity import bottle


def checked(mesh):
    return {'measurements': {}}, None, None, mesh


class PartRepairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        body = bottle()
        attachment = trimesh.creation.torus(major_radius=1.8, minor_radius=.55)
        right = attachment.copy().apply_translation([4.05, 24.7, 0])
        left = attachment.copy().apply_translation([-4.05, 24.7, 0])
        cls.good = trimesh.boolean.union([body, left, right], engine='manifold')
        plugs = [trimesh.creation.box([3., 3., .85]).apply_translation([x, 24.7, 0]) for x in (-4.05, 4.05)]
        cls.bad = trimesh.boolean.union([cls.good, *plugs], engine='manifold')
        cls.part = attachment
        mask = frontal_coverage(cls.good, (600, 360), 18)
        image = Image.new('RGB', (360, 600), '#7797bb')
        cls.surface = FrontSurface(image, mask)
        cls.holes = _handle_holes(cls.surface, photo_lip(cls.surface))

    def test_plugged_original_and_plugged_candidate_are_rejected(self):
        self.assertEqual(len(self.holes), 2)
        self.assertEqual(registered_handle_passages(self.bad, self.surface, self.holes), [False, False])
        self.assertEqual(registered_handle_passages(self.good, self.surface, self.holes), [True, True])
        with self.assertRaisesRegex(ValueError, '原照可见耳孔'):
            _guard_geometry(checked(self.bad), checked(self.bad.copy()), self.surface)
        with self.assertRaisesRegex(ValueError, '原网格的贯通耳孔'):
            _guard_geometry(checked(self.good), checked(self.bad), None)
        _guard_geometry(checked(self.bad), checked(self.good), self.surface)

    def test_loose_ear_box_is_rejected_even_when_both_holes_reopen(self):
        with patch('app.part_repair.reconstruct_part', return_value=self.part) as generate:
            welded, masks, zones, crops, _ = repair_part(
                self.bad, self.surface, None, part_type='pair_ears', bbox=[.60, .09, .92, .29],
                mirror=True, engine='hunyuan',
            )
        self.assertTrue(all(registered_handle_passages(welded, self.surface, self.holes)))
        with self.assertRaisesRegex(ValueError, '局部轮廓'):
            _guard_geometry(checked(self.bad), checked(welded), self.surface)

    def test_rebuild_weld_and_texture_preserve_locked_geometry(self):
        # Use the projected ear height of the fixture, excluding the shoulder below it.
        with patch('app.part_repair.reconstruct_part', return_value=self.part) as generate:
            welded, masks, zones, crops, _ = repair_part(
                self.bad, self.surface, None, part_type='pair_ears', bbox=[.60, .098, .90, .254],
                mirror=True, engine='hunyuan',
            )
        self.assertTrue(welded.is_watertight)
        generate.assert_called_once()
        self.assertEqual(sum(mask.any() for mask in masks), 2)
        _guard_geometry(checked(self.bad), checked(welded), self.surface)
        textured = upload_texture(welded, self.surface, None, texture_height=256)
        patched = apply_repaired_part_texture(textured, self.surface, list(zip(zones, (crop.photo for crop in crops))))
        self.assertTrue(_same_locked_geometry(trimesh.Scene(welded), trimesh.Scene(patched)))
        self.assertGreater(patched.visual.material.baseColorTexture.width, textured.visual.material.baseColorTexture.width)
        self.assertEqual(render_ab_triplet([self.bad], [welded], 'ear_right', self.surface.atlas, gray_mode=True).size,
                         (1152, 384))
        self.assertEqual(render_gray_6view([welded], 96).size, (288, 236))

    def test_ai_top_does_not_create_open_mouth_evidence(self):
        metadata = {'top': {'source': 'ai_inferred', 'mouthExpected': 'open', 'score': 99, 'consistent': True}}
        diagnosis = {'mouthMode': 'auto', 'mouthObservation': 'open'}
        _set_mouth_evidence(diagnosis, None, {'top': b'image'}, metadata, 'top')
        self.assertFalse(_can_open_mouth(diagnosis, None, {'top': b'image'}, metadata))
        self.assertIsNone(diagnosis['mouthObservation'])
        metadata['top']['source'] = 'real_photo'
        self.assertFalse(_can_open_mouth(diagnosis, None, {'top': b'image'}, metadata))
        _set_mouth_evidence(diagnosis, None, {'top': b'image'}, metadata, 'top')
        self.assertTrue(_can_open_mouth(diagnosis, None, {'top': b'image'}, metadata))
        self.assertFalse(_can_open_mouth({'mouthMode': 'covered'}, None, {'top': b'image'}, metadata))
        self.assertTrue(_can_open_mouth({'mouthMode': 'open'}, None, {}, {}))

    def test_local_evidence_uses_photo_pixels_and_transparent_holes(self):
        original = Image.new('RGB', self.surface.frame_size, '#123456')
        evidence = np.asarray(self.surface.reference_photo(original))
        np.testing.assert_array_equal(evidence[..., 3] > 128, self.surface.mask)
        np.testing.assert_array_equal(evidence[0, 0, :3], [18, 52, 86])

    def test_side_reference_excludes_surrounding_short_motifs(self):
        pixels = np.full((180, 120, 4), [224, 224, 224, 255], dtype=np.uint8)
        pixels[25:145, 53:68, :3] = [210, 138, 25]
        pixels[60:75, 43:49, :3] = [210, 138, 25]
        bbox = [.1, .1, .9, .9]
        isolated = _side_crop(encode_image(Image.fromarray(pixels), 'PNG'), bbox)
        alpha = open_reference(isolated).getchannel('A')
        width, height = alpha.crop(alpha.getbbox()).size
        self.assertLess(width / height, .16)
        pixels[25:145, 53:68, :3] = 224
        self.assertIsNone(_side_crop(encode_image(Image.fromarray(pixels), 'PNG'), bbox))

    def test_front_reference_keeps_photographic_opening_and_antialiases_seam(self):
        foreground = Image.new('L', (124, 180))
        draw = ImageDraw.Draw(foreground)
        draw.rectangle((57, 0, 123, 179), fill=255)
        draw.ellipse((12, 18, 79, 161), fill=255)
        draw.ellipse((24, 88, 43, 133), fill=0)
        photo = Image.new('RGB', foreground.size, '#c79445')
        draw = ImageDraw.Draw(photo)
        draw.rectangle((58, 0, 123, 179), fill='#ded8cd')
        draw.ellipse((24, 88, 43, 133), fill='#b68830')
        mask = _ear_root_mask(photo, np.asarray(foreground) > 128, np.full(photo.height, 57.), -1, compact=False)
        alpha = np.asarray(_smooth_matte(mask))
        self.assertEqual(alpha[110, 32], 0)
        self.assertEqual(alpha[110, 48], 255)
        self.assertEqual(alpha[110, 68], 0)
        self.assertTrue(((alpha > 0) & (alpha < 255)).any())
        blocked = mask.copy()
        blocked[88:134, 24:44] = True
        self.assertFalse(_same_attachment(mask, blocked))

    def test_severed_mount_is_recut_once_without_filling_the_opening(self):
        box = (.1, .1, .4, .3)
        photo = Image.new('RGBA', (80, 160))
        draw = ImageDraw.Draw(photo)
        draw.ellipse((40, 8, 65, 40), fill='white')
        draw.ellipse((10, 53, 64, 145), fill='white')
        draw.ellipse((18, 86, 35, 125), fill=(0, 0, 0, 0))
        broken = PartCrop(photo.copy(), box)
        draw.rectangle((48, 28, 55, 78), fill='white')
        intact = PartCrop(photo, box)
        self.assertIs(_check_ear_crop(broken, lambda: intact), intact)
        self.assertEqual(intact.photo.getpixel((24, 110))[3], 0)
        with patch('app.part_repair.reconstruct_part') as generate, \
             patch('app.part_repair._ear_inputs', return_value=([broken], [{'left': b'side'}])):
            with self.assertRaisesRegex(ValueError, '分离区域'):
                _rebuild_ears(self.bad, self.surface, [broken], [], [box], [-1], {},
                              alternate_crop=lambda _: broken)
            generate.assert_not_called()

    def test_mount_follows_photographed_seam_and_leaves_free_edge_alone(self):
        rows, cols = np.ogrid[:240, :120]
        seam = 80 - .0004 * (rows - 120) ** 2
        rgb = np.where((cols < seam)[..., None], [130, 55, 32], [154, 163, 170])
        photo = Image.fromarray(rgb.astype('uint8'))
        mask = (cols >= 15) & (cols < seam + 4 * np.sign(np.sin(rows / 6)))
        mask[105:151, 30:53] = False
        photo.putalpha(Image.fromarray(np.uint8(mask) * 255))
        for side in (-1, 1):
            src = photo if side == -1 else photo.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            result = _refine_mount(src, np.ones_like(mask), side)
            actual = np.asarray(result.getchannel('A'))[:, ::-side] > 128
            self.assertTrue(np.array_equal(actual[:, :60], mask[:, :60]))
            self.assertLess(np.mean(abs(actual.sum(1) - mask.sum(1))), 7)
            self.assertLess(np.std(np.diff(actual.sum(1))), np.std(np.diff(mask.sum(1))))
            self.assertEqual(result.convert('RGB').tobytes(), src.convert('RGB').tobytes())
        blank = Image.new('RGBA', photo.size, 'white')
        blank.putalpha(photo.getchannel('A'))
        self.assertIs(_refine_mount(blank, np.ones_like(mask), -1), blank)
        crop = PartCrop(photo, (0., 0., 1., 1.), foreground=np.ones_like(mask))
        attempts = _ear_attempts(crop, -1, None, False)
        with patch('app.part_repair._refine_mount') as refine:
            self.assertIs(next(attempts)[0], crop)
            refine.assert_not_called()
        self.assertEqual(next(attempts)[1], 'refined_mount_two_view')

    def test_band_guidance_changes_only_requested_edge_and_keeps_hole(self):
        photo = Image.new('RGBA', (100, 200), (120, 95, 21, 0))
        draw = ImageDraw.Draw(photo)
        draw.rectangle((20, 14, 74, 185), fill=(120, 95, 21, 255))
        draw.ellipse((30, 82, 46, 120), fill=(120, 95, 21, 0))
        initial = np.asarray(photo.getchannel('A')) > 128
        foreground = np.ones_like(initial)
        foreground[:, 80:] = False
        moves = [dict(band=2, edge='right', delta=4, reason='保留上端'),
                 dict(band=7, edge='right', delta=-3, reason='去掉颈壁'),
                 dict(band=5, edge='left', delta=-2, reason='禁改外缘'),
                 dict(band=8, edge='right', delta=50, reason='越界')]
        result, log = _guided_boundary({'base': photo}, 'base', dict(choice='base', moves=moves),
                                       foreground, ('right',))
        self.assertEqual(log['status'], 'adjusted')
        self.assertEqual(len(log['moves']), 2)
        mask = np.asarray(result.getchannel('A')) > 128
        self.assertTrue(mask[50, 78])
        self.assertFalse(mask[150, 73])
        self.assertFalse(mask[100, 38])
        self.assertFalse(mask[:, 80:].any())
        self.assertTrue(np.array_equal(mask[:, :50], initial[:, :50]))
        self.assertEqual(result.convert('RGB').tobytes(), photo.convert('RGB').tobytes())

    def test_director_can_recover_a_severed_mount_before_generation(self):
        box = (.1, .1, .4, .3)
        photo = Image.new('RGBA', (100, 200), (120, 95, 21, 0))
        draw = ImageDraw.Draw(photo)
        draw.rectangle((60, 14, 70, 39), fill='white')
        draw.rectangle((20, 53, 70, 185), fill='white')
        front = PartCrop(photo, box, foreground=np.ones((200, 100), dtype=bool))
        side = Image.new('RGBA', photo.size, 'white')
        def plan(cases):
            self.assertEqual(set(cases), {'left-front', 'left-side'})
            return {'left-front': dict(choice='base', moves=[
                dict(edge='right', band=2, delta=3, reason='保留上端连接')])}
        with patch('app.part_repair._side_photo', return_value=(side, front.foreground)):
            crops, _ = _ear_inputs([front], [box], [-1], {'left': b'side'}, plan)
        self.assertEqual(crops[0].guidance['front']['status'], 'adjusted')
        self.assertIs(_check_ear_crop(crops[0]), crops[0])
        self.assertGreater(crops[0].photo.getpixel((72, 46))[3], 128)

    def test_two_view_inputs_use_selected_and_local_fallback_crops(self):
        box = (.1, .1, .4, .3)
        base, seam, crown = [Image.new('RGBA', (30, 60), color) for color in ('gold', 'brown', 'blue')]
        prepared = PartCrop(base, box, {'seam': seam}, 'seam')
        matte = np.ones((60, 30), dtype=bool)
        with patch('app.part_repair._side_photo', return_value=(base, matte)), \
             patch('app.part_repair._side_crop_options', return_value=({'crown': crown}, 'base')):
            crops, sides = _ear_inputs([prepared], [box], [-1], {'left': b'side'},
                                       lambda _: {'left-side': 'base'})
            self.assertEqual(crops[0].photo.getpixel((1, 1)), seam.getpixel((1, 1)))
            picked = open_reference(sides[0]['left']).getpixel((512, 512))
            self.assertEqual(picked, base.getpixel((1, 1)))

    def test_two_view_fallback_preserves_photographic_opening(self):
        front = Image.new('RGBA', (80, 120))
        draw = ImageDraw.Draw(front)
        draw.ellipse((12, 8, 66, 108), fill='white')
        draw.ellipse((28, 40, 50, 82), fill=(0, 0, 0, 0))
        side = Image.new('RGBA', (80, 120))
        ImageDraw.Draw(side).ellipse((25, 8, 55, 108), fill='white')
        mesh = _two_view_ear_hull(front, side, 'left')
        self.assertTrue(mesh.is_volume)
        self.assertEqual(mesh.body_count, 1)
        self.assertEqual(mesh.euler_number, 0)

    def test_turbo_rebuilds_both_ears_with_their_own_references(self):
        left, right = [.1, .1, .4, .3], [.6, .1, .9, .3]
        images = [Image.new('RGBA', (45, 65), color) for color in ('red', 'blue')]
        crops = [PartCrop(image, box) for image, box in zip(images, (left, right))]
        walls = [np.array([[0., side, 0.], [30., side, 0.]]) for side in (-1, 1)]
        with (
            patch('app.part_repair._side_crop', side_effect=lambda data, _: data),
            patch('app.part_repair._trim_ear_sector', side_effect=lambda host, wall, _: (host, wall)),
            patch('app.part_repair._align_part', side_effect=lambda *args, **kwargs: (self.part.copy(), .9)),
            patch('app.part_repair.weld_part_to_body', return_value=self.good),
            patch('app.part_repair.reconstruct_part', return_value=self.part) as generate,
        ):
            _, _, _, methods, _ = _rebuild_ears(self.bad, self.surface, crops, walls, [left, right], [-1, 1],
                                                 {'left': b'left-side', 'right': b'right-side'})
        self.assertEqual(methods, ['independent_two_view', 'independent_two_view'])
        self.assertEqual([c.kwargs['views'] for c in generate.call_args_list],
                         [{'left': b'left-side'}, {'right': b'right-side'}])
        self.assertNotEqual(generate.call_args_list[0].args[0], generate.call_args_list[1].args[0])
