"""Reconstruct the observed silhouette and project the original photograph onto it."""
import io

import numpy as np
import trimesh
from PIL import Image, ImageOps
from scipy.ndimage import distance_transform_edt, gaussian_filter, gaussian_filter1d
from skimage.measure import marching_cubes

from .config import DISPLAY_HEIGHT
from .mouth_cavity import inspect_mouth
from .photo_surface import (
    attach_wrapped_photo_texture, balance_glaze, glaze_cavity, inspect_glaze,
    photo_surface, remove_specular_highlights, segment_photo,
)
from .quality import section_width_profile


class FrontSurface:
    def __init__(self, image, mask=None, *, balance_lighting=True):
        image = ImageOps.exif_transpose(image).convert("RGB")
        original_size = image.size
        image.thumbnail((1024, 1536))
        self.frame_size = image.size
        if mask is None:
            mask = segment_photo(image, keep_openings=True)
        else:
            mask = np.asarray(mask, dtype=bool)
            if mask.shape != original_size[::-1]:
                raise ValueError("前景与照片尺寸不一致")
            if image.size != original_size:
                mask = np.asarray(Image.fromarray(mask).resize(image.size, Image.Resampling.NEAREST))
        rows, columns = np.where(mask)
        if not len(rows) or np.ptp(rows) < 20 or np.ptp(columns) < 10:
            raise ValueError("无法提取完整的器物轮廓，请上传器物完整入镜的正面照片。")
        left, right = int(columns.min()), int(columns.max())
        top, bottom = int(rows.min()), int(rows.max())
        self.mask = mask[top:bottom + 1, left:right + 1]
        self.width = (right - left) * DISPLAY_HEIGHT / (bottom - top)
        self.projection = {
            "version": 5,
            "geometry": "front-silhouette",
            "coverage": "symmetric-full",
            "method": "正面照片轮廓与直接纹饰投影，厚度估计",
            "sourceBounds": [left, top, right, bottom],
        }
        crop = np.asarray(image)[top:bottom + 1, left:right + 1]
        distance = distance_transform_edt(np.pad(self.mask, 1))[1:-1, 1:-1]
        inset = max(2, round(self.mask.shape[1] * .015))
        safe = np.zeros_like(self.mask)
        self._open_rows = np.zeros(self.mask.shape[0])
        for row, (foreground, clearance) in enumerate(zip(self.mask, distance)):
            boundaries = np.flatnonzero(np.diff(np.r_[False, foreground, False]))
            self._open_rows[row] = len(boundaries) > 2
            for left, right in boundaries.reshape(-1, 2):
                stroke = clearance[left:right]
                # A thin ear or rim still contributes clean center pixels.
                safe[row, left:right] = stroke >= min(inset, max(1, .75 * stroke.max()))
        self._open_rows = gaussian_filter1d(self._open_rows, 2)
        glaze = inspect_glaze(crop, self.mask)
        self.glaze = {'lowTexture': glaze['lowTexture'], 'sideShadow': glaze['sideShadow'],
                      'overheadOpening': bool(glaze['opening'].any())}
        crop = remove_specular_highlights(crop, self.mask, glaze['opening'], painted=not glaze['lowTexture'])
        glaze['light'] = np.asarray(crop, dtype=np.float32) @ np.array([.2126, .7152, .0722], dtype=np.float32)
        self.neutral_glaze = self.glaze['sideShadow'] or self.glaze['overheadOpening']
        if balance_lighting and self.neutral_glaze and safe.any():
            crop, safe = balance_glaze(crop, self.mask, safe, glaze)
        indices = distance_transform_edt(~safe, return_distances=False, return_indices=True)
        colors = (crop[tuple(indices)] if safe.any() else crop).round().astype(np.uint8)
        buffer = io.BytesIO()
        Image.fromarray(colors).save(buffer, format="JPEG", quality=95, subsampling=0)
        self.atlas = Image.open(io.BytesIO(buffer.getvalue()))

    def reference_photo(self, original):
        """Return the registered photo crop with unobserved pixels transparent."""
        photo = self.atlas.copy()
        if original is not None:
            image = ImageOps.exif_transpose(original).convert('RGB')
            sx, sy = np.asarray(image.size) / self.frame_size
            if abs(sx / sy - 1.) <= .01:
                x0, y0, x1, y1 = self.projection['sourceBounds']
                box = tuple(np.rint([x0 * sx, y0 * sy, (x1 + 1) * sx, (y1 + 1) * sy]).astype(int))
                photo = image.crop(box)
        photo = photo.convert('RGBA')
        photo.putalpha(Image.fromarray(self.mask).convert('L').resize(photo.size, Image.Resampling.LANCZOS))
        return photo

    def texture_from_original(self, original):
        """Recover registered photo detail inside the cleaned foreground only."""
        original = ImageOps.exif_transpose(original).convert("RGB")
        fw, fh = self.frame_size
        sx, sy = original.width / fw, original.height / fh
        relief = self.glaze['lowTexture'] and self.glaze['overheadOpening']
        if (min(sx, sy) <= 1.02 and not relief) or abs(sx / sy - 1) > .01:
            return self.atlas
        x0, y0, x1, y1 = self.projection["sourceBounds"]
        box = (x0 * sx, y0 * sy, min(original.width, (x1 + 1) * sx),
               min(original.height, (y1 + 1) * sy))
        crop_extent = np.array([box[2] - box[0], box[3] - box[1]])
        crop_size = tuple(np.maximum(1, np.rint(crop_extent * min(1., 2048 / crop_extent.max()))).astype(int))
        photo = original.resize(crop_size, Image.Resampling.LANCZOS, box=box)
        low = photo.resize(self.atlas.size, Image.Resampling.LANCZOS)
        clean = np.asarray(self.atlas, dtype=np.int16)
        difference = np.max(np.abs(clean - np.asarray(low)), axis=2)
        # Keep inpainted highlights, silhouettes and hole boundaries out of the detail layer.
        clearance = distance_transform_edt(np.pad(self.mask, 1))[1:-1, 1:-1]
        weight = np.clip((clearance - 2) / 3, 0, 1) * np.clip((30 - difference) / 24, 0, 1)
        weight = Image.fromarray(np.uint8(255 * weight)).resize(crop_size, Image.Resampling.BILINEAR)
        resample = Image.Resampling.BICUBIC
        cleaned = np.asarray(self.atlas.resize(crop_size, resample), dtype=np.float32)
        measured = np.asarray(photo, dtype=np.float32)
        if relief:
            # Recover broad, faint incised lines without restoring the photographed
            # cavity, directional shading or the strong specular spot.
            luma = measured @ np.array([.2126, .7152, .0722], dtype=np.float32)
            smooth = gaussian_filter(luma, .85)
            band = smooth - gaussian_filter(luma, max(2.4, luma.shape[0] * .010))
            border = Image.fromarray(np.float32(np.clip((clearance - 4) / 7, 0, 1))).resize(crop_size, resample)
            row = np.linspace(0, 1, len(luma))
            body = np.clip((row - .20) / .10, 0, 1) * np.clip((.93 - row) / .08, 0, 1)
            strong = gaussian_filter(np.float32((np.abs(band) > 9) | (luma > 220)), 1.7)
            signal = np.clip(2.5 * band, -13, 13) * (1 - np.clip(strong * 2, 0, 1))
            restored = cleaned + (signal * np.clip(np.asarray(border), 0, 1) * body[:, None])[:, :, None]
            return Image.fromarray(np.uint8(np.clip(np.rint(restored), 0, 255)))
        # Transfer the cleaned color at preview scale and retain the original's
        # registered line work. The protected regions keep their cleaned texels.
        radius = max(1., min(np.asarray(crop_size) / self.atlas.size) * .96)
        correction = gaussian_filter(cleaned - measured, (radius, radius, 0))
        restored = cleaned + (measured + correction - cleaned) * (np.asarray(weight)[:, :, None] / np.float32(255))
        return Image.fromarray(np.uint8(np.clip(np.rint(restored), 0, 255)))

    def build_mesh(self):
        mask = Image.fromarray(self.mask)
        mask.thumbnail((240, 240), Image.Resampling.NEAREST)
        silhouette = np.asarray(mask)
        width, height = mask.size
        padded = np.pad(silhouette, 2)
        distance = (distance_transform_edt(padded) - distance_transform_edt(~padded)).astype(np.float32)
        columns = np.arange(width + 4)[None, :]
        left = np.where(padded, columns, width + 4).min(axis=1)
        right = np.where(padded, columns, -1).max(axis=1)
        radius = np.maximum((right - left) / 2, 1)
        middle = (left + right) / 2
        section_depth = gaussian_filter1d(radius, 2) * .84
        lateral = (columns - middle[:, None]) / radius[:, None]
        dome = section_depth[:, None] * np.sqrt(np.maximum(1 - lateral**2, 0))
        # Taper toward the silhouette boundary, including through visible openings.
        envelope = np.minimum(
            np.maximum(dome, 1.25),
            1.25 * np.sqrt(np.maximum(distance, 0) * section_depth[:, None]),
        ).astype(np.float32)
        extent = int(np.ceil(envelope.max())) + 1
        depth = np.abs(np.arange(-extent, extent + 1, dtype=np.float32))
        volume = np.minimum(distance[:, :, None], envelope[:, :, None] - depth)
        vertices, faces, _, _ = marching_cubes(volume, level=.12, allow_degenerate=False)
        yy, xx, zz = vertices.T
        points = np.column_stack([
            ((xx - 1.5) / width - .5) * self.width,
            (yy.max() - yy) * DISPLAY_HEIGHT / np.ptp(yy),
            (zz - extent) * DISPLAY_HEIGHT / height,
        ])
        mesh = trimesh.Trimesh(vertices=points, faces=faces, process=True)
        mesh.fix_normals()
        return mesh

    def texture(self, mesh):
        _, atlas, _ = photo_surface(self.atlas, self.mask, size=1024, neutral_glaze=self.neutral_glaze)
        x, y, z = mesh.vertices.T
        height = np.clip((y - y.min()) / np.ptp(y), 0, 1)
        count, columns = self.mask.shape
        rows = (1 - height) * (count - 1)
        left = self.mask.argmax(axis=1)
        right = columns - 1 - self.mask[:, ::-1].argmax(axis=1)
        center = np.interp(rows, np.arange(count), (left + right) / 2)
        width = np.interp(rows, np.arange(count), (right - left) / 2)
        lateral = (x * (columns - 1) / self.width + (columns - 1) / 2 - center) / np.maximum(width, 1)
        depth_profile = section_width_profile(mesh.vertices, 2)
        depth = np.ptp(z) if depth_profile is None else np.interp(height, *depth_profile)
        away = (z - (z.max() + z.min()) / 2) / np.maximum(depth / 2, .05)
        angular = np.arctan2(lateral, away)
        angular = np.where((away < 0) & (angular < 0), angular + 2 * np.pi, angular)
        planar = np.arcsin(np.clip(lateral, -1, 1))
        planar = np.where(away < 0, np.pi - planar, planar)
        ears = np.interp(rows, np.arange(count), self._open_rows) * np.clip((np.abs(lateral) - .25) / .45, 0, 1)
        u = np.mod((angular + (planar - angular) * ears) / (2 * np.pi), 1)
        return attach_wrapped_photo_texture(mesh, atlas, u)

    def texture_scene(self, mesh, diagnosis):
        """Keep the photo projection on the exterior when the source has a confirmed cavity."""
        mouth = inspect_mouth(mesh, diagnosis)
        exterior_and_cavity = trimesh.Scene(self.texture(mesh))
        if mouth is not None and mouth.state == 'open':
            return glaze_cavity(exterior_and_cavity, mouth)
        return exterior_and_cavity

    def align_mesh(self, mesh):
        """Fit horizontal cross-sections to the photo while retaining the mesh's depth."""
        vertices = np.asarray(mesh.vertices)
        low, high = vertices[mesh.edges_unique].transpose(1, 0, 2)
        dy = high[:, 1] - low[:, 1]
        levels = np.linspace(.15, DISPLAY_HEIGHT - .15, 96)
        source = np.full((len(levels), 2), np.nan)
        for i, y in enumerate(levels):
            cuts = (np.minimum(low[:, 1], high[:, 1]) < y) & (y < np.maximum(low[:, 1], high[:, 1]))
            if cuts.any():
                x = low[cuts, 0] + (y - low[cuts, 1]) / dy[cuts] * (high[cuts, 0] - low[cuts, 0])
                source[i] = [x.min(), x.max()]

        if np.isfinite(source[:, 0]).sum() < len(levels) * .85:
            return None

        height, width = self.mask.shape
        target = np.full_like(source, np.nan)
        rows = np.rint((1 - levels / DISPLAY_HEIGHT) * (height - 1)).astype(int)
        for i, row in enumerate(rows):
            columns = np.flatnonzero(self.mask[row])
            if columns.size:
                target[i] = (columns[[0, -1]] / (width - 1) - .5) * self.width
        if np.isfinite(target[:, 0]).sum() < len(levels) * .85:
            return None

        def interpolate(bounds):
            valid = np.isfinite(bounds[:, 0])
            filled = np.column_stack([
                np.interp(levels, levels[valid], edge[valid]) for edge in bounds.T
            ])
            smooth = gaussian_filter1d(filled, 1.0, axis=0)
            return np.column_stack([np.interp(vertices[:, 1], levels, edge) for edge in smooth.T])

        source_left, source_right = interpolate(source).T
        target_left, target_right = interpolate(target).T
        scale = np.clip(
            (target_right - target_left) / np.maximum(source_right - source_left, .05), .55, 2,
        )
        center_offset = (target_left + target_right - source_left - source_right) / 2
        displacement = (vertices[:, 0] - (source_left + source_right) / 2) * (scale - 1) + center_offset
        aligned = mesh.copy()
        aligned.vertices[:, 0] += displacement
        return aligned
