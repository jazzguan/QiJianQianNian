import io
import unittest

import numpy as np
import trimesh
from PIL import Image, ImageDraw

from app.front_surface import FrontSurface
from app.image_purifier import encode_image
from app.multiview_texture import apply_multiview_texture, lock_front_detail
from app.raster import Orthographic, rasterize
from app.render_critic import _render, render_closeup
from app.upload_surface import TextureRecipe


def uv_box():
    mesh = trimesh.creation.box(extents=(22, 30, 18)).apply_translation([0, 15, 0])
    all_vertices = mesh.triangles.reshape(-1, 3)
    faces = np.arange(len(all_vertices)).reshape(-1, 3)
    column = np.arange(len(faces)) % 4
    row = np.arange(len(faces)) // 4
    cells = np.column_stack((column / 4, row / 3))
    uv = (cells[:, None, :] + np.array([[.025, .025], [.225, .025], [.025, .305]])).reshape(-1, 2)
    normals = np.repeat(mesh.face_normals, 3, axis=0)
    result = trimesh.Trimesh(vertices=all_vertices, faces=faces, vertex_normals=normals, process=False)
    result.visual = trimesh.visual.TextureVisuals(uv=uv, material=trimesh.visual.material.PBRMaterial(
        baseColorTexture=Image.new('RGB', (128, 128), '#919191'),
        normalTexture=Image.new('RGB', (16, 16), (128, 128, 255)),
        metallicRoughnessTexture=Image.new('RGB', (16, 16), (255, 111, 0)),
        baseColorFactor=[1., 1., 1., 1.],
    ))
    return result


def reference(color, *, narrow=False):
    image = Image.new('RGBA', (120, 140), (240, 239, 235, 0))
    ImageDraw.Draw(image).rectangle((56 if narrow else 20, 18, 62 if narrow else 100, 125), fill=color)
    return image


class MultiviewTextureTests(unittest.TestCase):
    def test_raster_has_continuous_occluding_surface_in_all_views(self):
        mesh = uv_box()
        depth, _, _, _ = rasterize([mesh], Orthographic('front', mesh.bounds.mean(axis=0), 3., 112))
        self.assertTrue(np.isfinite(depth[15:95, 28:84]).all())
        self.assertAlmostEqual(depth[56, 56], 9.)
        grid = _render([mesh], mesh.bounds)
        self.assertEqual(grid.size, (1536, 1068))
        self.assertEqual(grid.info['leftView'].size, (512, 512))
        self.assertEqual(render_closeup([mesh], 'belly', reference('#a34134')).size, (768, 384))

    def test_fusion_changes_texels_and_downweights_nonmatching_view(self):
        mesh = uv_box()
        original = reference('#a34134')
        surface = FrontSurface(original, np.asarray(original.getchannel('A')) > 128)
        result, warnings = apply_multiview_texture(
            mesh, surface, None,
            {'right': encode_image(reference('#345fd0'), 'PNG'), 'back': encode_image(reference('#de5101', narrow=True), 'PNG'),
             'top': encode_image(reference('#ae9b47'), 'PNG')},
            TextureRecipe(side_wrap_mode='multiview'),
        )
        self.assertTrue(any('back' in warning and 'IoU' in warning for warning in warnings), warnings)
        self.assertFalse(np.array_equal(np.asarray(mesh.visual.material.baseColorTexture),
                                        np.asarray(result.visual.material.baseColorTexture)))
        self.assertIsNotNone(result.visual.material.metallicRoughnessTexture)

    def test_front_lock_keeps_back_texels_and_pbr_channels(self):
        mesh = uv_box()
        original = reference('#a34134')
        surface = FrontSurface(original, np.asarray(original.getchannel('A')) > 128)
        before = mesh.visual.material
        result = lock_front_detail(trimesh.Scene(mesh), surface, surface.atlas, TextureRecipe())
        exported = result.export(file_type='glb')
        scene = trimesh.load_scene(io.BytesIO(exported), file_type='glb', process=False)
        material = next(iter(scene.geometry.values())).visual.material
        for attribute in ('normalTexture', 'metallicRoughnessTexture'):
            np.testing.assert_array_equal(np.asarray(getattr(material, attribute)), np.asarray(getattr(before, attribute)))
        uv = mesh.visual.uv[mesh.faces].mean(axis=1)
        coordinates = np.clip((uv * [128, -128] + [0, 128]).astype(int), 0, 127)
        pixels = np.asarray(material.baseColorTexture)[coordinates[:, 1], coordinates[:, 0], :3]
        self.assertTrue((pixels[mesh.face_normals[:, 2] < -.9] == 145).all())
        self.assertTrue((pixels[mesh.face_normals[:, 2] > .9] != 145).any())


    def test_cloud_cavity_edit_retains_material_maps_and_uv(self):
        from app.interactive_refine import apply_geometry_tool
        from app.mouth_cavity import geometry_parts, inspect_mouth, welded_geometry
        from test_mouth_cavity import bottle

        mesh = bottle(flat=.66)
        mesh.visual = trimesh.visual.TextureVisuals(
            uv=mesh.vertices[:, :2] / [30., 30.] + [.5, 0.],
            material=uv_box().visual.material,
        )
        diagnosis = {'mouthMode': 'open'}
        original_material = mesh.visual.material
        scene = apply_geometry_tool(trimesh.Scene(mesh), 'open_mouth', .75, diagnosis, preserve_pbr=True)
        parts = geometry_parts(trimesh.load_scene(io.BytesIO(scene.export(file_type='glb')), file_type='glb',
                                                  process=False))
        result = welded_geometry(parts)
        self.assertEqual(inspect_mouth(result, diagnosis).state, 'open')
        self.assertTrue(result.is_watertight)
        for part in parts:
            self.assertEqual(len(part.visual.uv), len(part.vertices))
            for name in ('normalTexture', 'metallicRoughnessTexture'):
                np.testing.assert_array_equal(np.asarray(getattr(part.visual.material, name)),
                                              np.asarray(getattr(original_material, name)))
