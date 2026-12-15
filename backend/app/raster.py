"""Orthographic triangle rasterization shared by inspection and texture baking."""
from dataclasses import dataclass

import numpy as np


CAMERAS = {
    'front': ((0, 1, 2), (1, 1, 1)),
    'right': ((2, 1, 0), (-1, 1, 1)),
    'back': ((0, 1, 2), (-1, 1, -1)),
    'left': ((2, 1, 0), (1, 1, -1)),
    'top': ((0, 2, 1), (1, 1, 1)),
    'bottom': ((0, 2, 1), (1, -1, -1)),
}


@dataclass(frozen=True)
class Orthographic:
    angle: str
    center: np.ndarray
    scale: float
    size: int

    def project(self, points):
        axes, signs = CAMERAS[self.angle]
        result = (points[..., list(axes)] - self.center[list(axes)]) * signs
        result[..., :2] *= [self.scale, -self.scale]
        result[..., :2] += self.size / 2
        return result

    def facing(self, normals):
        axes, signs = CAMERAS[self.angle]
        return normals[..., axes[2]] * signs[2]


def triangle_fragments(screen, width, height, *, chunk_pixels=300_000):
    """Yield pixel indices, face indices and barycentric coordinates."""
    low = np.ceil(screen.min(axis=1) - .5).clip(0, [width, height]).astype(int)
    high = np.floor(screen.max(axis=1) - .5).clip(-1, [width - 1, height - 1]).astype(int)
    widths, heights = np.maximum(0, high - low + 1).T
    counts = widths * heights
    a, b, c = screen.transpose(1, 0, 2)
    ab, ac = b - a, c - a
    determinant = ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]
    counts[np.abs(determinant) <= 1e-10] = 0
    end_offsets = np.cumsum(counts)
    offsets = end_offsets - counts
    for start in range(0, int(end_offsets[-1]) if len(end_offsets) else 0, chunk_pixels):
        samples = np.arange(start, min(int(end_offsets[-1]), start + chunk_pixels))
        face = np.searchsorted(end_offsets, samples, side='right')
        local = samples - offsets[face]
        x = low[face, 0] + local % widths[face]
        y = low[face, 1] + local // widths[face]
        dx, dy = x + .5 - a[face, 0], y + .5 - a[face, 1]
        u = (dx * ac[face, 1] - dy * ac[face, 0]) / determinant[face]
        v = (ab[face, 0] * dy - ab[face, 1] * dx) / determinant[face]
        hit = (u >= -1e-8) & (v >= -1e-8) & (u + v <= 1 + 1e-8)
        u, v = u[hit], v[hit]
        yield y[hit] * width + x[hit], face[hit], np.column_stack((1 - u - v, u, v))


def rasterize(parts, camera):
    size = camera.size
    depth = np.full(size * size, -np.inf)
    part_ids = np.full(size * size, -1, dtype=np.int32)
    face_ids = np.full(size * size, -1, dtype=np.int32)
    bary = np.empty((size * size, 3), dtype=np.float32)
    for i, part in enumerate(parts):
        screen = camera.project(part.triangles)
        for pixels, faces, weights in triangle_fragments(screen[..., :2], size, size):
            z = np.einsum('ij,ij->i', weights, screen[faces, :, 2])
            order = np.lexsort((-z, pixels))
            keys, first = np.unique(pixels[order], return_index=True)
            closest = order[first]
            changed = z[closest] > depth[keys]
            keys, closest = keys[changed], closest[changed]
            depth[keys], part_ids[keys], face_ids[keys], bary[keys] = z[closest], i, faces[closest], weights[closest]
    return depth.reshape((size, size)), part_ids, face_ids, bary
