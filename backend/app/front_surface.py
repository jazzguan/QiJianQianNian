"""Reconstruct the observed silhouette and project the original photograph onto it."""
import io

import numpy as np
import trimesh
from PIL import Image, ImageOps
from scipy.ndimage import distance_transform_edt, gaussian_filter1d
from skimage.measure import marching_cubes

from .config import DISPLAY_HEIGHT
from .photo_surface import attach_photo_texture, segment_photo


class FrontSurface:
    def __init__(self, image, mask=None, *, encode_texture=True):
        image = ImageOps.exif_transpose(image).convert("RGB")
        image.thumbnail((1024, 1536))
        self._photo_size = image.size
        mask = segment_photo(image, keep_openings=True) if mask is None else np.asarray(mask, dtype=bool)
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
        crop = image.crop((left, top, right + 1, bottom + 1))
        self.atlas = self._extend_foreground(crop, self.mask, 2)
        if encode_texture:
            buffer = io.BytesIO()
            self.atlas.save(buffer, format="JPEG", quality=95, subsampling=0)
            buffer.seek(0)
            self.atlas = Image.open(buffer)

    @staticmethod
    def _extend_foreground(crop, mask, inset):
        # Extend interior color into boundary texels to avoid sampling the background.
        safe = distance_transform_edt(np.pad(mask, 1))[1:-1, 1:-1] >= inset
        if not safe.any():
            return crop
        indices = distance_transform_edt(~safe, return_distances=False, return_indices=True)
        return Image.fromarray(np.asarray(crop)[tuple(indices)])

    def use_texture_source(self, image):
        """Project a larger rendition of the same photo onto the marked crop."""
        image = ImageOps.exif_transpose(image).convert("RGB")
        width, height = self._photo_size
        if image.width <= width or image.height <= height:
            return
        if abs(image.width * height / (image.height * width) - 1) > .01:
            raise ValueError("馆藏高清原照与建模照片的构图比例不一致。")
        source_size = image.size
        image.thumbnail((4096, 4096), Image.Resampling.LANCZOS)
        sx, sy = (image.width - 1) / (width - 1), (image.height - 1) / (height - 1)
        left, top, right, bottom = self.projection["sourceBounds"]
        crop = image.crop((round(left * sx), round(top * sy), round(right * sx) + 1, round(bottom * sy) + 1))
        mask = np.asarray(Image.fromarray(self.mask).resize(crop.size, Image.Resampling.NEAREST))
        self.texture_atlas = self._extend_foreground(crop, mask, 2 * min(sx, sy))
        self.projection["textureSourceSize"] = list(source_size)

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
        x, y, _ = mesh.vertices.T
        uv = np.clip(np.column_stack([x / self.width + .5, y / DISPLAY_HEIGHT]), 0, 1)
        return attach_photo_texture(mesh, self.atlas, uv)

    def align_mesh(self, mesh, *, match_facing=False):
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

        def fill(bounds):
            valid = np.isfinite(bounds[:, 0])
            return np.column_stack([np.interp(levels, levels[valid], edge[valid]) for edge in bounds.T])

        source, target = fill(source), fill(target)
        aligned = mesh.copy()
        if match_facing:
            # Match local asymmetries such as a spout. A slowly drifting
            # centerline (e.g. a slight tilt) is not enough to reverse the mesh.
            centers = np.stack([source.mean(axis=1), target.mean(axis=1)])
            features = gaussian_filter1d(centers, 1, axis=1) - gaussian_filter1d(centers, 5, axis=1)
            forward_error = np.mean((features[0] - features[1])**2)
            reverse_error = np.mean((features[0] + features[1])**2)
            if reverse_error < .58 * forward_error and np.max(np.abs(features[1])) > self.width * .012:
                aligned.vertices[:, [0, 2]] *= -1
                source = -source[:, ::-1]

        source = gaussian_filter1d(source, 1.0, axis=0)
        target = gaussian_filter1d(target, 1.0, axis=0)
        if match_facing:
            # Use a smooth fit for the body. Put the remaining silhouette
            # correction near its corresponding edge, away from the rear wall.
            residual = target - source
            width = np.maximum(source[:, 1] - source[:, 0], .05)
            broad = gaussian_filter1d(residual, 4, axis=0)
            broad = np.clip(broad, -.15 * width[:, None], .15 * width[:, None])
            local = np.clip(residual - broad, -.12 * width[:, None], .12 * width[:, None])
        else:
            broad, local = target - source, None

        y = aligned.vertices[:, 1]
        left, right = [np.interp(y, levels, edge) for edge in source.T]
        source_width = np.maximum(right - left, .05)
        fraction = (aligned.vertices[:, 0] - left) / source_width
        left, right = [np.interp(y, levels, edge) for edge in broad.T]
        scale = np.clip((right - left) / source_width, -.45, 1)
        aligned.vertices[:, 0] += (left + right) * .5 + (fraction - .5) * source_width * scale
        if local is not None:
            left, right = [np.interp(y, levels, edge) for edge in local.T]
            z_center = aligned.bounds[:, 2].mean()
            front = np.clip(.5 + (aligned.vertices[:, 2] - z_center) / max(aligned.extents[2] * .25, .1), 0, 1)
            edge = np.clip(fraction, 0, 1)
            aligned.vertices[:, 0] += (.35 + .65 * front) * (left * (1 - edge)**4 + right * edge**4)
        return aligned
