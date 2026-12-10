"""验证真实纹饰投影的左右、上下方向和背面覆盖。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import trimesh
from PIL import Image
from pygltflib import GLTF2
from app.photo_surface import photo_surface,profile_mesh,apply_photo_texture,export_photo_model
from app.photo_surface import remove_specular_highlights, sample_mesh_colors
from app.front_surface import FrontSurface
from app.catalog_mouths import Mouth, build_catalog_vessel
from app.catalog_texture import texture_catalog_mesh
from app.upload_surface import (
    UPLOAD_MOUTH_CHART_WIDTH, find_opening, fit_opening, polish_opening,
    round_photographed_lip, smooth_quick_mesh, upload_texture,
)
from app.upload_body import _section_radii, round_upload_body
from app.upload_topology import _handle_holes, photo_lip, quick_handle_band, refine_upload_topology, visible_handle_holes
from app.upload_handles import find_handle_holes


class PhotoSurfaceTests(unittest.TestCase):
    def test_painted_highlight_repair_keeps_pale_decoration_and_its_outline(self):
        pixels = np.full((80, 80, 3), (95, 54, 28), dtype=np.uint8)
        mask = np.ones((80, 80), dtype=bool)
        pixels[14:18, 12:38] = (245, 244, 241)
        pixels[32:36, 43:47] = 255
        repaired = remove_specular_highlights(pixels, mask, painted=True)
        outside_glint = mask.copy()
        outside_glint[32:36, 43:47] = False
        np.testing.assert_array_equal(repaired[outside_glint], pixels[outside_glint])
        self.assertLess(int(repaired[34, 45].max()), 120)

    def test_original_detail_is_aligned_and_excluded_from_handle_holes(self):
        # Two-pixel stripes disappear from the small segmentation input.
        yy, xx = np.indices((240, 180))
        value = (100 + 50 * ((xx // 2) % 2)).astype(np.uint8)
        original = Image.fromarray(np.repeat(value[:, :, None], 3, axis=2))
        preview = original.resize((90, 120), Image.Resampling.BOX)
        mask = np.zeros((120, 90), dtype=bool)
        mask[10:110, 10:80] = True
        mask[30:60, 20:40] = False
        surface = FrontSurface(preview, mask)
        recovered = surface.texture_from_original(original)
        self.assertEqual(recovered.size, (140, 200))
        detail = np.asarray(recovered, dtype=float)
        reference = np.asarray(original, dtype=float)[20:220, 20:160]
        baseline = np.asarray(surface.atlas.resize(recovered.size, Image.Resampling.BICUBIC), dtype=float)
        interior = np.s_[110:170, 30:80]
        self.assertLess(np.abs(detail[interior] - reference[interior]).mean(),
                        np.abs(baseline[interior] - reference[interior]).mean())
        np.testing.assert_array_equal(detail[50:85, 28:49], baseline[50:85, 28:49])
        self.assertIs(surface.texture_from_original(Image.new('RGB', (300, 200))), surface.atlas)

    def test_aligned_foreground_is_resized_with_the_photo(self):
        image = Image.new('RGB', (1134, 1600), '#4160a0')
        mask = np.zeros((1600, 1134), dtype=bool)
        mask[200:1380, 250:900] = True
        surface = FrontSurface(image, mask)
        self.assertEqual(surface.atlas.size, surface.mask.shape[::-1])
        self.assertAlmostEqual(surface.width, 30 * (649 / 1179), delta=.05)

    def test_painted_front_reads_original_chart_while_side_keeps_its_wrap(self):
        image, mask = self.fixture()
        surface = FrontSurface(image, mask)
        mesh = profile_mesh([[surface.width/2, 0], [surface.width/2, 30]], segments=96)
        exterior = Image.new('RGB', (256, 160), (42, 73, 125))
        photo = Image.new('RGB', surface.atlas.size, (207, 67, 38))
        textured = upload_texture(mesh, surface, None, exterior=exterior, detail_photo=photo)

        centers = textured.triangles_center
        normals = textured.face_normals
        middle = (centers[:, 1] > 5) & (centers[:, 1] < 25)
        front = np.flatnonzero(middle & (normals[:, 2] > .98))
        side = np.flatnonzero(middle & (normals[:, 0] > .98))
        self.assertTrue(front.size and side.size)
        front_color = sample_mesh_colors(textured, centers[front], front)
        side_color = sample_mesh_colors(textured, centers[side], side)
        self.assertGreater(np.median(front_color[:, 0]), 190)
        self.assertLess(np.median(side_color[:, 0]), 65)

    def test_narrow_ear_openings_on_both_sides_are_kept(self):
        mask = np.zeros((702, 391), dtype=bool)
        mask[:, 80:311] = True
        for cy, cx in ((201, 105), (203, 287)):
            y, x = np.ogrid[:702, :391]
            mask[((x - cx) / 5.3)**2 + ((y - cy) / 10.7)**2 <= 1] = False
        holes = find_handle_holes(mask, 195)
        self.assertEqual(len(holes), 2)
        self.assertTrue(all(len(y) > 140 for y, _ in holes))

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

    def test_local_wrapped_atlas_avoids_wide_golden_fringe(self):
        mask = np.zeros((170, 480), dtype=bool)
        mask[12:158, 20:460] = True
        pixels = np.full((170, 480, 3), [208, 159, 18], np.uint8)
        pixels[18:152, 26:454] = [55, 78, 140]
        surface = FrontSurface(Image.fromarray(pixels), mask)
        mesh = profile_mesh([[surface.width / 2, y] for y in (0, 15, 30)], segments=96)
        wrapped = surface.texture(mesh)
        atlas = np.asarray(wrapped.visual.material.baseColorTexture)
        flank = atlas[256:768, 200:315].astype(int)
        self.assertGreater(np.mean(flank[..., 2] > flank[..., 0]), .99)
        uv = wrapped.visual.uv[wrapped.faces]
        self.assertLess(np.ptp(uv[..., 0], axis=1).max(), .5)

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

    def test_opening_fits_inside_a_narrow_neck_below_a_flared_rim(self):
        levels = [0, 4, 10, 18, 23, 26.5, 29, 30]
        radii = [3.2, 3.1, 5.5, 4.2, 2.15, 2., 3.3, 4.45]
        outline = np.interp(np.linspace(30, 0, 300), levels, radii)
        mask = np.abs(np.linspace(-6, 6, 121))[None, :] <= outline[:, None]
        surface = FrontSurface(Image.new('RGB', (121, 300), '#d0b88e'), mask)
        mesh = trimesh.creation.revolve([[0, 0], *zip(radii, levels), [0, 30]], sections=72)
        mesh.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
        mesh.fix_normals()

        opened, mouth, status, _, _ = refine_upload_topology(mesh, surface, 'open')

        self.assertEqual(status, 'open')
        self.assertTrue(opened.is_watertight)
        self.assertEqual(opened.euler_number, mesh.euler_number)
        self.assertIsNotNone(mouth)
        self.assertLess(mouth.floor, 24.)

    def test_top_photo_lip_correction_skips_other_vessels_and_preserves_the_body(self):
        profile = [[0, 0], [4, 0], [8, 12], [7, 24], [4.5, 27], [4.1, 30],
                   [3.55, 30], [3.25, 26], [0, 19]]
        mesh = trimesh.creation.revolve(profile, sections=96,
            transform=trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
        vertices = mesh.vertices.copy()
        vertices[:, 2] *= 1 + .25 * np.clip((vertices[:, 1] - 24) / 3, 0, 1)
        mesh.vertices = vertices
        mouth = find_opening(mesh)
        self.assertIsNotNone(mouth)
        image, mask = self.fixture()
        surface = FrontSurface(image, mask)
        self.assertIs(round_photographed_lip(mesh, surface, mouth)[0], mesh)
        surface.glaze.update(lowTexture=True, overheadOpening=True)
        for diagnosis in ({'flatProfile': True}, {'sideEvidence': {'ratio': .68}}, {'mouthMode': 'covered'}):
            self.assertIs(round_photographed_lip(mesh, surface, mouth, diagnosis=diagnosis)[0], mesh)
        oval = mesh.copy()
        oval.apply_scale([1, 1, 1.25])
        self.assertIs(round_photographed_lip(oval, surface, find_opening(oval))[0], oval)
        repaired, measured = round_photographed_lip(mesh, surface, mouth)
        np.testing.assert_array_equal(repaired.faces, mesh.faces)
        np.testing.assert_array_equal(repaired.vertices[mesh.vertices[:, 1] < 21], mesh.vertices[mesh.vertices[:, 1] < 21])
        self.assertAlmostEqual(measured.outer[1] / measured.outer[0], 1, delta=.08)
        self.assertLessEqual(measured.floor, mouth.floor + .2)

    @unittest.skipUnless('manifold' in trimesh.boolean.engines_available, 'Manifold runtime is unavailable')
    def test_polishing_shallow_mouth_widens_and_deepens_inside_existing_shell(self):
        outer = [[0, 0], [4, 0], [7, 9], [6, 20], [3.2, 24], [4.1, 30]]
        inner = [[3.2, 30], [2.25, 26], [0, 26]]
        mesh = trimesh.creation.revolve(outer + inner, sections=72,
            transform=trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
        mouth = find_opening(mesh)
        self.assertIsNotNone(mouth)

        refined, opening = polish_opening(mesh, mouth)

        self.assertTrue(refined.is_volume)
        self.assertEqual(refined.euler_number, mesh.euler_number)
        np.testing.assert_allclose(refined.bounds, mesh.bounds, atol=1.e-5)
        self.assertLess(opening.floor, mouth.floor - 3.)
        self.assertGreater(np.mean(opening.inner / opening.outer), np.mean(mouth.inner / mouth.outer) + .025)

    def test_underside_chart_keeps_the_downward_sloped_exterior_painted(self):
        vertices = [[0, 0], [5, 0], [4, 2], [4, 3.5], [6.9, 5.2],
                    [8, 10], [8, 17], [4, 25], [4, 30], [0, 30]]
        mesh = trimesh.creation.revolve(vertices, sections=64)
        mesh.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
        mesh.fix_normals()
        mask = np.ones((180, 96), dtype=bool)
        photo = FrontSurface(Image.new('RGB', (96, 180), '#4274bb'), mask)
        textured = upload_texture(mesh, photo, None)

        y = textured.triangles_center[:, 1]
        fixed = np.all(np.ptp(textured.visual.uv[textured.faces], axis=1) < 1e-10, axis=1)
        sloped = (y > 3.5) & (y < 5.2) & (textured.face_normals[:, 1] < -.32)
        self.assertTrue(sloped.any())
        self.assertFalse(fixed[sloped].any())
        self.assertTrue(fixed[y < .01].all())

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

        # The volumetric repair can reject a noisy generated surface. Recover
        # photographed ears locally while retaining the original vessel body.
        levels = np.linspace(0, 30, 121)
        profile = np.interp(levels, [0, 10, 17, 20, 24, 26, 30], [5, 10, 8, 7, 7, 3, 3])
        blocked = trimesh.creation.revolve(
            np.vstack([[0, 0], np.column_stack([profile, levels]), [0, 30]]), sections=64,
        )
        blocked.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
        blocked = surface.align_mesh(blocked)
        self.assertEqual(visible_handle_holes(blocked, surface, holes), [False, False])
        with patch('app.upload_topology._mesh_volume',
                   side_effect=lambda _mesh, x, y, z, step: np.full((len(y), len(x), len(z)), -step, np.float32)):
            recovered, mouth, state, source, restored = refine_upload_topology(
                blocked, surface, "covered", handle_band=band,
            )
        self.assertEqual((state, source, restored), ("covered", "user", 2))
        self.assertIsNone(mouth)
        self.assertTrue(recovered.is_watertight)
        self.assertEqual(visible_handle_holes(recovered, surface, holes), [True, True])
        np.testing.assert_allclose(blocked.bounds[:, 1], recovered.bounds[:, 1])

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
        pixels[24:38, 6:28] = [52, 62, 190]
        surface = FrontSurface(Image.fromarray(pixels), mask)
        mesh = surface.build_mesh()

        self.assertTrue(mesh.is_watertight)
        np.testing.assert_allclose(mesh.bounds[:, 1], [0, 30], atol=1e-5)
        x, y, _ = mesh.vertices.T
        cap = x[y > 25]
        spout = x[(y > 20) & (y < 23)]
        self.assertAlmostEqual(cap.min() - spout.min(), 8.1, delta=.25)
        self.assertAlmostEqual(cap.max(), spout.max(), delta=.05)
        textured = surface.texture(mesh)
        np.testing.assert_allclose(textured.vertices[:len(mesh.vertices)], mesh.vertices)
        np.testing.assert_allclose(textured.visual.uv[:, 1], textured.vertices[:, 1] / 30, atol=1e-6)
        flank = np.abs(textured.face_normals[:, 1]) < .7
        self.assertLess(np.ptp(textured.visual.uv[textured.faces[flank], 0], axis=1).max(), .5)
        vertices = textured.vertices
        protrusion = (vertices[:, 0] < cap.min() - 4) & (vertices[:, 1] > 19) & (vertices[:, 1] < 24)
        colors = trimesh.visual.color.uv_to_color(textured.visual.uv[protrusion], textured.visual.material.baseColorTexture)
        self.assertGreater(np.mean(colors[:, 2] > colors[:, 1]), .8)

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
