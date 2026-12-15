"""验证真实纹饰投影的左右、上下方向和背面覆盖。"""
import tempfile
import unittest
from pathlib import Path
import numpy as np
from PIL import Image
from pygltflib import GLTF2
from app.photo_surface import photo_surface,profile_mesh,apply_photo_texture,export_photo_model
from app.front_surface import FrontSurface
from app.catalog_albedo import _LINEAR_RGB, _photo_reflectance
from app.catalog_mouths import Mouth, build_catalog_vessel
from app.catalog_texture import _finish_underside, texture_catalog_mesh
from app.upload_surface import UPLOAD_MOUTH_CHART_WIDTH, find_opening, fit_opening, smooth_quick_mesh, upload_texture
from app.upload_body import _section_radii, round_upload_body
from app.upload_topology import _handle_holes, photo_lip, quick_handle_band, refine_upload_topology, visible_handle_holes


class PhotoSurfaceTests(unittest.TestCase):
    @staticmethod
    def fixture():
        pixels=np.zeros((240,160,3),dtype=np.uint8)
        mask=np.zeros((240,160),dtype=bool);mask[20:220,40:120]=True
        pixels[20:220,40:80]=[240,20,20]
        pixels[20:220,80:120]=[20,20,240]
        pixels[20:60,40:120]=[20,240,20]
        return Image.fromarray(pixels),mask

    def test_photo_direction_and_mirrored_back(self):
        image,mask=self.fixture()
        profile,atlas,metadata=photo_surface(image,mask,size=257)
        pixels=np.asarray(atlas)
        # u≈.92 是模型正面左侧，u≈.08 是正面右侧。
        self.assertGreater(int(pixels[128,235,0]),200)
        self.assertGreater(int(pixels[128,20,2]),200)
        self.assertGreater(int(pixels[10,0,1]),200)
        np.testing.assert_allclose(pixels[128,20].astype(float),pixels[128,108],atol=10)
        np.testing.assert_allclose(pixels[128,236].astype(float),pixels[128,148],atol=10)
        np.testing.assert_allclose(pixels[128,0].astype(float),pixels[128,128],atol=10)
        self.assertAlmostEqual(profile[0][1],0)
        self.assertAlmostEqual(profile[-1][1],30)
        self.assertEqual(metadata['coverage'],'symmetric-full')
        self.assertGreaterEqual(metadata['version'],2)

    def test_mesh_uv_matches_vessel_coordinates(self):
        image,mask=self.fixture();profile,atlas,_=photo_surface(image,mask,size=128)
        mesh=apply_photo_texture(profile_mesh(profile,32),atlas)
        uv=mesh.visual.uv
        front=(mesh.vertices[:,2]>4)&(abs(mesh.vertices[:,0])<.01)
        self.assertTrue(front.any())
        self.assertTrue(np.all((uv[front,0]<.01)|(uv[front,0]>.99)))
        self.assertTrue(np.allclose(uv[:,1],mesh.vertices[:,1]/30))
        self.assertTrue(np.isfinite(uv).all())

    def test_side_projection_avoids_dark_silhouette_edges(self):
        image, mask = self.fixture()
        pixels = np.array(image)
        pixels[:, 40:46] = 0
        pixels[:, 114:120] = 0
        _, atlas, _ = photo_surface(Image.fromarray(pixels), mask, size=257)
        projected = np.asarray(atlas)

        self.assertGreater(int(projected[128, 64, 2]), 200)
        self.assertGreater(int(projected[128, 192, 0]), 200)
        np.testing.assert_allclose(projected[64:220, 0], projected[64:220, -1], atol=3)

    def test_side_blend_preserves_photo_projection_away_from_seam(self):
        image, mask = self.fixture()
        pixels = np.array(image)
        for x in range(40, 120):
            pixels[20:220, x] = [35, (x - 40) * 3, 50]
        _, atlas, _ = photo_surface(Image.fromarray(pixels), mask, size=721)
        projected = np.asarray(atlas)

        for degrees in (0, 35, 55, 125, 145, 180):
            x = 79.5 + 39.5 * np.sin(np.radians(degrees))
            self.assertAlmostEqual(int(projected[360, degrees * 2, 1]), (x - 40) * 3, delta=3)
        self.assertGreater(int(projected[360, 192, 1]), int(projected[360, 168, 1]) + 3)
        self.assertLess(abs(int(projected[360, 181, 1]) - int(projected[360, 179, 1])), 5)

    def test_catalog_side_keeps_separate_texture_details(self):
        image, mask = self.fixture()
        pixels = np.array(image)
        pixels[20:220, 40:120] = np.where(
            np.arange(80)[None, :, None] % 8 < 4,
            np.array([20, 65, 130]),
            np.array([220, 230, 240]),
        )
        surface = FrontSurface(Image.fromarray(pixels), mask)
        profile = [[6, 0], [6, 30]]
        mesh = apply_photo_texture(profile_mesh(profile, 32), surface.atlas)
        original_uv = mesh.visual.uv.copy()
        textured = texture_catalog_mesh(mesh, surface, size=721)
        np.testing.assert_array_equal(textured.visual.uv, original_uv)
        atlas = np.asarray(textured.visual.material.baseColorTexture)
        # A continuous strip on the turn shows both colors with clear edges.
        flank = atlas[360, 145:215, 0]
        self.assertGreater(np.count_nonzero(flank < 40), 10)
        self.assertGreater(np.count_nonzero(flank > 195), 10)
        np.testing.assert_allclose(atlas[360, 0], atlas[360, 360], atol=4)

    def test_catalog_delighting_retains_source_pigment_and_grain(self):
        rows, columns = np.indices((260, 300))
        glaze = np.array([.48, .27, .13], dtype=np.float32)
        design = np.where(columns < 150, .19, 1).astype(np.float32)
        shading = .47 + .47 * np.sin(np.pi * (columns + 12) / 325)
        light = np.repeat(shading[..., None], 3, axis=-1).astype(np.float32)
        coarse = glaze * design[..., None]
        fine = 1 + .12 * ((rows % 4) < 2) - .06
        photo = (coarse * light * fine[..., None]).astype(np.float32)
        pixels, relief = _photo_reflectance(photo, coarse, light, np.zeros_like(design),
                                           np.ones_like(design, dtype=bool), gain=1, engraving_start=None)
        restored = _LINEAR_RGB[np.asarray(pixels)]
        self.assertIsNone(relief)
        self.assertLess(np.median(restored[:, :100, 0]), .26 * np.median(restored[:, 200:, 0]))
        np.testing.assert_allclose(restored[50:72, 205:245] / photo[50:72, 205:245],
                                   np.broadcast_to(1 / light[50:72, 205:245], (22, 40, 3)), atol=.09)
        self.assertGreater(restored[60, 220, 0] - restored[62, 220, 0], .042)
        self.assertGreater(restored[:, 235, 0].mean(), .43)

    def test_catalog_underside_retains_visible_foot_band(self):
        glaze = np.array([173, 157, 132], dtype=np.uint8)
        pixels = np.tile(glaze, (240, 151, 1))
        pixels[222:229] = (65, 51, 33)
        pixels[-1, 40:80] = (2, 2, 2)
        finished = np.asarray(_finish_underside(Image.fromarray(pixels)))
        np.testing.assert_array_equal(finished[222:229], pixels[222:229])
        np.testing.assert_array_equal(finished[-1], np.broadcast_to(glaze, (151, 3)))

    def test_catalog_open_mouth_has_distinct_lip_and_deep_floor(self):
        image, mask = self.fixture()
        surface = FrontSurface(image, mask)
        mouth = Mouth(40, 119, 23, 58, 7)
        mesh = build_catalog_vessel(surface, mouth)
        self.assertTrue(mesh.is_watertight)
        x, y, z = mesh.vertices.T
        top = np.isclose(y, 30)
        radius = np.hypot(x, z)
        self.assertAlmostEqual(radius[top].min() * 2, 58 * 30 / 199, places=4)
        self.assertLess(y[np.isclose(radius, 0)].max(), 3)

        textured = texture_catalog_mesh(mesh, surface, size=361, mouth=mouth)
        atlas = np.asarray(textured.visual.material.baseColorTexture)
        strip = atlas[:, 541:]
        self.assertGreater(strip[2, 40].max(), strip[-3, 40].max() + 60)
        self.assertTrue((textured.visual.uv[:, 0] > 541 / atlas.shape[1]).any())

    def test_catalog_covered_mouth_keeps_its_top_surface(self):
        image, mask = self.fixture()
        mesh = build_catalog_vessel(FrontSurface(image, mask), Mouth(40, 119, 21))
        self.assertTrue(mesh.is_watertight)
        x, y, z = mesh.vertices.T
        self.assertAlmostEqual(y[np.isclose(np.hypot(x, z), 0)].max(), 30)

    def test_quick_cleanup_reduces_spikes_without_changing_topology(self):
        import trimesh
        mesh = trimesh.creation.icosphere(subdivisions=3, radius=10)
        mesh.vertices[::19] *= 1.045
        result = smooth_quick_mesh(mesh)
        self.assertTrue(result.is_watertight)
        np.testing.assert_array_equal(result.faces, mesh.faces)
        self.assertLess(np.percentile(result.face_adjacency_angles, 95),
                        .8 * np.percentile(mesh.face_adjacency_angles, 95))
        self.assertLessEqual(np.max(np.linalg.norm(result.vertices - mesh.vertices, axis=1)), .401)

    def test_quick_rounding_corrects_near_round_body_and_keeps_flat_vessels(self):
        import trimesh

        image, mask = self.fixture()
        surface = FrontSurface(image, mask)
        radius = surface.width / 2
        body = profile_mesh([[radius, y] for y in np.linspace(0, 30, 40)], segments=96)
        body.vertices[:, 2] *= 1.22
        result = round_upload_body(body, surface)
        np.testing.assert_array_equal(result.faces, body.faces)
        np.testing.assert_array_equal(result.vertices[:, 1], body.vertices[:, 1])
        middle = (result.vertices[:, 1] > 8) & (result.vertices[:, 1] < 22)
        x, _, z = np.ptp(result.vertices[middle], axis=0)
        self.assertAlmostEqual(x, 2 * radius, delta=.1)
        self.assertLess(z / x, 1.09)

        body.vertices[:, 2] *= .5
        np.testing.assert_array_equal(round_upload_body(body, surface).vertices, body.vertices)
        square = trimesh.creation.box(extents=[2 * radius, 30, 2 * radius])
        square.apply_translation([0, 15, 0])
        np.testing.assert_array_equal(round_upload_body(square, surface).vertices, square.vertices)

    def test_fine_mouth_distinguishes_open_and_covered_geometry(self):
        image, mask = self.fixture()
        surface = FrontSurface(image, mask)
        closed = build_catalog_vessel(surface, Mouth(40, 119, 21))
        opened = build_catalog_vessel(surface, Mouth(40, 119, 23, 58, 7))
        self.assertIsNone(find_opening(closed))
        mouth = find_opening(opened)
        self.assertIsNotNone(mouth)
        self.assertLess(mouth.floor, 20)
        fitted = fit_opening(opened, surface, mouth)
        self.assertTrue(fitted.is_watertight)
        textured = upload_texture(fitted, surface, find_opening(fitted))
        atlas = textured.visual.material.baseColorTexture
        chart_start = 1 - UPLOAD_MOUTH_CHART_WIDTH / atlas.width
        centers = textured.triangles_center
        chart = textured.visual.uv[textured.faces].mean(axis=1)[:, 0] > chart_start
        self.assertTrue(chart[(centers[:, 1] > 18) & (textured.face_normals[:, 0] * centers[:, 0] < -1)].any())
        self.assertFalse(chart[(centers[:, 1] > 8) & (centers[:, 1] < 20)
                               & (textured.face_normals[:, 0] * centers[:, 0] > 3)].any())

    def test_upload_restores_visible_handles_and_respects_mouth_choice(self):
        from PIL import ImageDraw
        import trimesh

        silhouette = Image.new("1", (180, 226))
        pattern = ImageDraw.Draw(silhouette)
        pattern.ellipse((22, 61, 158, 216), fill=1)
        pattern.rectangle((73, 12, 107, 89), fill=1)
        for bounds in ((47, 40, 82, 80), (98, 40, 133, 80)):
            pattern.ellipse(bounds, fill=1)
        for bounds in ((54, 48, 72, 69), (108, 48, 126, 69)):
            pattern.ellipse(bounds, fill=0)
        surface = FrontSurface(Image.new("RGB", silhouette.size, "#c1b789"), np.array(silhouette))
        original = trimesh.creation.revolve(
            [[0, 0], [6, 0], [10, 9], [9, 17], [2.6, 23], [2.6, 30], [0, 30]], sections=64,
        )
        original.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
        original.fix_normals()
        holes = _handle_holes(surface, photo_lip(surface))
        self.assertEqual(len(holes), 2)

        built, mouth, status, source, count = refine_upload_topology(original, surface, "open")
        self.assertTrue(built.is_watertight)
        self.assertIsNotNone(mouth)
        self.assertEqual((status, source, count), ("open", "user", 2))
        self.assertEqual(visible_handle_holes(built, surface, holes), [True, True])
        closed, mouth, status, source, count = refine_upload_topology(built, surface, "covered")
        self.assertTrue(closed.is_watertight)
        self.assertIsNone(mouth)
        self.assertEqual((status, source, count), ("covered", "user", 2))

        # An extra bulge in the undocumented direction should be trimmed
        # without plugging the two holes visible in the photograph.
        band = quick_handle_band(surface)
        self.assertIsNotNone(band)
        level = (1 - np.mean(holes[0][0]) / (len(surface.mask) - 1)) * 30
        swollen = built.copy()
        swollen.vertices[:, 2] *= 1 + 1.0 * np.exp(-((swollen.vertices[:, 1] - level) / .8)**2)
        cleaned, _, _, _, restored = refine_upload_topology(swollen, surface, "open", handle_band=band)
        self.assertEqual(restored, 2)
        self.assertTrue(cleaned.is_watertight)
        directions = np.array([[0, 1], [0, -1]])
        before, _ = _section_radii(swollen, [level], directions)
        after, _ = _section_radii(cleaned, [level], directions)
        self.assertLess(after.max(), .82 * before.max())

    def test_catalog_albedo_repeats_a_sharp_tile_and_keeps_unlit_cavity_color(self):
        from app.catalog_texture import _albedo_cavity, _angular_photo

        image, mask = self.fixture()
        surface = FrontSurface(image, mask, encode_texture=False)
        tile = np.asarray(_angular_photo(surface, None, 513, 113, None,
                                         sharpen=True, albedo=surface.atlas))
        np.testing.assert_array_equal(tile[:, :257], tile[:, 256:])
        # Both halves keep the painted blue and red instead of a wide
        # desaturated transition around the two sides.
        self.assertGreater(np.count_nonzero(tile[65, :, 0] > 190), 210)
        self.assertGreater(np.count_nonzero(tile[65, :, 2] > 190), 210)
        cavity = np.asarray(_albedo_cavity(Image.fromarray(tile), 129, 143, open_mouth=True))
        expected = np.broadcast_to(cavity[-1, 0], cavity[10:].shape)
        np.testing.assert_array_equal(cavity[10:], expected)

    def test_glaze_illumination_falloff_preserves_photo_color_and_narrow_bands(self):
        from app.catalog_albedo import _LINEAR_RGB, _source_glaze_reflectance, _srgb_image
        from scipy.ndimage import gaussian_filter

        height, width = 340, 322
        y, x = np.indices((height, width), dtype=np.float32)
        across = (x - 160) / 130
        mask = np.abs(across) < .995
        glaze = np.array([.12, .40, .33], dtype=np.float32)
        material = np.broadcast_to(glaze, (height, width, 3)).copy()
        bands = ((y > 52) & (y < 57)) | ((y > 303) & (y < 308))
        material[bands] = [.29, .13, .056]
        texture = .92 + .041 * np.sin(y * .21 + x * .15) + .018 * np.sin(x * .87 - y * .53)
        illumination = .85 * (1 - .67 * np.minimum(np.abs(across), 1)**2) * (.69 + .27 * y / height)
        photo = np.asarray(_srgb_image(material * texture[..., None] * illumination[..., None]))
        extents = np.full(height, 30), np.full(height, 290), width
        result = np.asarray(_source_glaze_reflectance(_LINEAR_RGB[photo], np.broadcast_to(glaze, material.shape),
                                                     np.zeros_like(y), mask, extents)).astype(np.int16)
        body = (y > 60) & (y < 300)
        side = body & (np.abs(across) > .83) & (np.abs(across) < .91)
        front = body & (np.abs(across) < .12)
        self.assertGreater(np.median(photo[..., 1][front]) - np.median(photo[..., 1][side]), 30)
        self.assertLess(abs(np.median(result[..., 1][front]) - np.median(result[..., 1][side])), 3)
        for row in (54, 305):
            self.assertGreater(np.median(result[row, 52:-52, 0] - result[row, 52:-52, 1]), 35)
            self.assertGreater(np.median(result[row - 4, 52:-52, 1] - result[row - 4, 52:-52, 0]), 45)
        crop = np.s_[154:195, 98:250]
        original_detail = texture[crop] - gaussian_filter(texture[crop], 2)
        restored_channel = _LINEAR_RGB[result[crop][..., 1]]
        restored_detail = restored_channel - gaussian_filter(restored_channel, 2)
        self.assertGreater(np.corrcoef(original_detail.ravel(), restored_detail.ravel())[0, 1], .8)

    def test_white_glaze_recovers_engraving_without_baking_the_highlight(self):
        from app.catalog_albedo import _restore_detail

        height, width = 300, 320
        mask = np.zeros((height, width), dtype=bool)
        mask[15:-15, 15:-15] = True
        y, x = np.indices(mask.shape)
        shading = .45 + .40 * y.astype(np.float32) / height
        highlight = (x - 140)**2 + (y - 108)**2 < 18**2
        engraving = np.abs(y - (179 + 12 * np.sin(x / 28))) < 1.6
        lightness = .56 * shading - engraving * .025 + highlight * .52
        photo = np.broadcast_to(np.rint(np.clip(1.055 * lightness**(1 / 2.4) - .055, 0, 1) * 255)
                                .astype(np.uint8)[..., None], (height, width, 3))
        model_albedo = np.full(mask.shape, .56, dtype=np.float32)
        model_albedo[highlight] = .51
        intrinsic = np.repeat(np.stack((model_albedo, shading, highlight * .52), axis=0)[..., None], 3, axis=-1)
        color, height_map = _restore_detail(photo, mask, intrinsic, (width, height), (0, 0), gain=1, engraving_start=.14)
        rgb = np.asarray(color)[27:-27, 27:-27]
        self.assertLessEqual(np.ptp(rgb), 3)
        surface = np.asarray(height_map)
        self.assertEqual(surface[108, 140], 128)
        self.assertLess(np.median(surface[engraving & (x > 40) & (x < 280)]), 110)

    def test_catalog_material_uses_lit_clearcoat_without_emission_or_occlusion(self):
        image, mask = self.fixture()
        profile, atlas, _ = photo_surface(image, mask, size=128)
        mesh = apply_photo_texture(profile_mesh(profile, 32), atlas)
        mesh.visual.material.normalTexture = Image.new('RGB', atlas.size, (128, 128, 255))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'ceramic.glb'
            export_photo_model(mesh, path, clearcoat=.5)
            glb = GLTF2().load_binary(str(path))
            material = glb.materials[0]
            self.assertEqual(glb.extensionsUsed, ['KHR_materials_clearcoat'])
            coat = material.extensions['KHR_materials_clearcoat']
            self.assertEqual(coat['clearcoatFactor'], .5)
            self.assertEqual(coat['clearcoatNormalTexture']['index'], material.normalTexture.index)
            self.assertNotEqual(material.normalTexture.index, material.pbrMetallicRoughness.baseColorTexture.index)
            self.assertIsNone(material.occlusionTexture)
            self.assertIsNone(material.emissiveTexture)
            self.assertIsNotNone(material.pbrMetallicRoughness.baseColorTexture)
            self.assertIsNotNone(glb.meshes[0].primitives[0].attributes.NORMAL)

    def test_catalog_horizontal_band_stays_level_through_both_periodic_joins(self):
        from scipy.interpolate import PchipInterpolator
        from app.catalog_texture import _angular_photo

        image, mask = self.fixture()
        landmarks = ((40, 102), (50, 109), (64, 115), (80, 117),
                     (96, 115), (110, 108), (119, 100))
        px, py = np.asarray(landmarks).T
        observed = PchipInterpolator(px, py)(np.arange(40, 120))
        distance = np.arange(image.height)[:, None] - observed
        strength = np.exp(-.25 * distance**2)
        glaze = np.array([224, 220, 211])
        paint = np.array([22, 46, 112])
        pixels = np.asarray(image).copy()
        pixels[:, 40:120] = np.rint(glaze + strength[:, :, None] * (paint - glaze))
        surface = FrontSurface(Image.fromarray(pixels), mask, encode_texture=False)
        bands = (((78, ()), (84, ()), (117, landmarks), (145, ()), (153, ())),)
        options = dict(sharpen=True, albedo=surface.atlas)

        original = np.asarray(_angular_photo(surface, None, 513, 200, None, **options))
        rectified = np.asarray(_angular_photo(surface, None, 513, 200, None, bands=bands, **options))

        expected_row = 117 - surface.projection['sourceBounds'][1]
        self.assertGreater(np.ptp(original[:, :, 0].argmin(axis=0)), 10)
        self.assertLessEqual(np.abs(rectified[:, :, 0].argmin(axis=0) - expected_row).max(), 1)
        self.assertLess(rectified[expected_row, :, 0].max(), 65)
        np.testing.assert_array_equal(rectified[:, :257], rectified[:, 256:])
        np.testing.assert_array_equal(rectified[:58], original[:58])

    def test_geometry_bake_keeps_front_marking_off_the_unseen_back(self):
        import trimesh
        from app.upload_surface import upload_hd_texture

        mask = np.ones((220, 150), dtype=bool)
        pixels = np.full((220, 150, 3), [81, 144, 96], dtype=np.uint8)
        pixels[88:131, 61:87] = [204, 36, 22]
        surface = FrontSurface(Image.fromarray(pixels), mask, encode_texture=False)
        mesh = trimesh.creation.cylinder(radius=surface.width / 2, height=30, sections=96)
        mesh.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
        mesh.apply_translation([0, 15, 0])
        mesh = mesh.subdivide()
        textured = upload_hd_texture(mesh, surface, None, size=512)
        np.testing.assert_allclose(textured.triangles, mesh.triangles)

        color = np.asarray(textured.visual.material.baseColorTexture)
        for direction, expected in (([0, 0, 1], [204, 36, 22]), ([0, 0, -1], [81, 144, 96]),
                                    ([1, 0, 0], [81, 144, 96])):
            point = np.asarray(direction) * (surface.width / 2) + [0, 15, 0]
            distance = np.linalg.norm(textured.vertices - point, axis=1)
            self.assertLess(distance.min(), .05)
            u, v = textured.visual.uv[distance.argmin()]
            x, y = np.rint(np.array([u, 1 - v]) * (len(color) - 1)).astype(int)
            np.testing.assert_allclose(color[y, x], expected, atol=4)

    def test_glb_contains_texture_and_unlit_material(self):
        image,mask=self.fixture();profile,atlas,_=photo_surface(image,mask,size=128)
        mesh=apply_photo_texture(profile_mesh(profile,32),atlas)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'photo.glb';export_photo_model(mesh,path)
            gltf=GLTF2().load_binary(str(path))
            self.assertEqual(len(gltf.images),1)
            self.assertIn('KHR_materials_unlit',gltf.extensionsUsed)
            self.assertEqual(gltf.materials[0].pbrMetallicRoughness.baseColorFactor,[1,1,1,1])
            self.assertIsNotNone(gltf.materials[0].pbrMetallicRoughness.baseColorTexture)
            primitive=gltf.meshes[0].primitives[0]
            self.assertIsNotNone(primitive.attributes.TEXCOORD_0)
            self.assertIsNone(primitive.attributes.COLOR_0)

    def test_front_surface_preserves_an_asymmetric_spout_and_photo_mapping(self):
        mask = np.zeros((96, 104), dtype=bool)
        mask[8:90, 28:88] = True
        mask[24:38, 6:28] = True
        pixels = np.zeros((*mask.shape, 3), dtype=np.uint8)
        pixels[mask] = [20, 150, 40]
        surface = FrontSurface(Image.fromarray(pixels), mask)
        mesh = surface.build_mesh()

        self.assertTrue(mesh.is_watertight)
        np.testing.assert_allclose(mesh.bounds[:, 1], [0, 30], atol=1e-5)
        x, y, _ = mesh.vertices.T
        cap = x[y > 25]
        spout = x[(y > 20) & (y < 23)]
        self.assertAlmostEqual(cap.min() - spout.min(), 8.1, delta=.25)
        self.assertAlmostEqual(cap.max(), spout.max(), delta=.05)
        u, v = surface.texture(mesh).visual.uv.T
        np.testing.assert_allclose(u, np.clip(x / surface.width + .5, 0, 1))
        np.testing.assert_allclose(v, y / 30, atol=1e-6)

    def test_fine_alignment_finds_the_photographed_side_of_a_spout(self):
        mask = np.zeros((158, 138), dtype=bool)
        mask[10:148, 36:112] = True
        mask[29:51, 14:36] = True
        surface = FrontSurface(Image.new("RGB", (138, 158), "#617249"), mask)
        source = surface.build_mesh()
        expected = source.vertices.copy()
        mesh = source.copy()
        mesh.vertices[:, [0, 2]] *= -1
        aligned = surface.align_mesh(mesh, match_facing=True)

        np.testing.assert_array_equal(aligned.faces, mesh.faces)
        np.testing.assert_allclose(aligned.vertices[:, 1:], expected[:, 1:])
        at_spout = (aligned.vertices[:, 1] > 22) & (aligned.vertices[:, 1] < 25)
        below_spout = (aligned.vertices[:, 1] > 14) & (aligned.vertices[:, 1] < 18)
        self.assertLess(aligned.vertices[at_spout, 0].min(),
                        aligned.vertices[below_spout, 0].min() - 3)
        self.assertAlmostEqual(aligned.vertices[at_spout, 0].max(),
                               aligned.vertices[below_spout, 0].max(), delta=.4)

    def test_quick_mesh_photo_alignment_keeps_original_depth_and_topology(self):
        mask = np.zeros((96, 104), dtype=bool)
        mask[8:90, 28:88] = True
        mask[24:38, 10:28] = True
        image = Image.new("RGB", (104, 96), "#716142")
        surface = FrontSurface(image, mask)
        mesh = profile_mesh([[9, y] for y in np.linspace(0, 30, 61)])
        aligned = surface.align_mesh(mesh)

        np.testing.assert_array_equal(aligned.faces, mesh.faces)
        np.testing.assert_array_equal(aligned.vertices[:, 1:], mesh.vertices[:, 1:])
        x, y, _ = aligned.vertices.T
        cap = x[(y > 25) & (y < 27)]
        spout = x[(y > 20) & (y < 22)]
        self.assertGreater(cap.min() - spout.min(), 5)
        self.assertAlmostEqual(cap.max(), spout.max(), delta=.5)

if __name__=='__main__':unittest.main()
