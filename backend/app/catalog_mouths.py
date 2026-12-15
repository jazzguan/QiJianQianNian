"""Rim and foot landmarks for the photographed vessels."""
from dataclasses import dataclass

import numpy as np
import trimesh
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d

from .config import DISPLAY_HEIGHT


@dataclass(frozen=True)
class RimProfile:
    # Depth below the lip crest and radius, in resized photo pixels.
    outer: tuple[tuple[float, float], ...]
    inner: tuple[tuple[float, float], ...]
    # Depth below the crest and corresponding row on the front of the vessel.
    front: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class Mouth:
    left: int
    right: int
    front_row: int
    opening: int = 0
    wall: int = 8
    inner_row: int | None = None
    profile: RimProfile | None = None


# Outer rim edges, exterior sampling row at the lip, opening diameter, and
# estimated body wall thickness, in the resized catalog photo's pixel units.
CATALOG_MOUTHS = {
    'cma-94820': Mouth(283, 532, 153, 215, 10),
    'cma-111799': Mouth(270, 529, 178, 229, 12, profile=RimProfile(
        outer=((0, 126.5), (2.5, 129), (7, 129.2), (25, 129.2), (47, 130),
               (59, 133), (65, 141), (74, 164.5), (88, 185)),
        inner=((0, 116.5), (3, 113.5), (8, 112.8), (22, 114), (43, 116),
               (54, 118), (65, 129), (76, 151)),
        front=((0, 176.8), (3, 180), (11, 187), (24, 199), (42, 215),
               (57, 228), (78, 249), (97, 268)),
    )),
    'cma-119577': Mouth(304, 631, 161, 272, 13),
    'cma-125996': Mouth(260, 660, 154, 350, 12),
    'cma-284746': Mouth(306, 411, 115, 84, 8, inner_row=112, profile=RimProfile(
        outer=((0, 50), (1, 51.2), (3, 51.6), (7, 51.1), (13, 50.7), (18, 51.3), (22, 52.4),
               (25, 52.6), (28, 51.9), (31, 50.4), (34, 49.2), (38, 49.4), (44, 51.1), (50, 53.8),
               (56, 57.8), (63, 65.5), (72, 85.0)),
        inner=((0, 50), (1, 46.5), (3, 43.2), (5.5, 42.0), (12, 41.4), (19, 42.1), (26, 43.4),
               (33, 41.8), (40, 41.4), (49, 45.6), (57, 50.3), (67, 61.5)),
        front=((0, 115), (2, 116.3), (9, 122.2), (18, 131.2), (24, 137.0), (29, 141.5),
               (34, 146.8), (40, 151.9), (49, 160.1), (57, 167.0), (64, 174.1), (73, 182.0)),
    )),
    'cma-119681': Mouth(293, 398, 157, 83, 9),
    'cma-134979': Mouth(260, 398, 108, 116, 8, inner_row=101, profile=RimProfile(
        outer=((0, 66.5), (3, 69), (7, 69), (12, 67.5), (21, 65.5), (33, 65), (42, 66.5),
               (50, 73), (58, 89), (68, 119), (76, 142)),
        inner=((0, 66.5), (2, 62.8), (5, 59.5), (10, 57.8), (17, 57.6), (28, 57.2), (38, 57.5),
               (46, 61.5), (57, 79), (71, 116)),
        front=((0, 108), (4, 111), (8, 115), (13, 120), (21, 124), (33, 132), (42, 140),
               (50, 145), (58, 152), (67, 160), (76, 168)),
    )),
    'cma-153286': Mouth(305, 373, 137),  # The photo shows the lid in place.
    'cma-311692': Mouth(308, 421, 198, 99, 8, inner_row=192, profile=RimProfile(
        outer=((0, 53.4), (1, 55.3), (3, 56.4), (5, 56.6), (8, 56.0), (11, 54.6), (14.5, 52.0),
               (18, 48.4), (22, 45.4), (28, 42.7), (34, 41.6), (39, 41.8), (44, 43.4), (48, 47.2),
               (52, 54.2), (58, 68.2), (66, 84.0)),
        inner=((0, 53.4), (1, 51.7), (3, 50.3), (6, 49), (10, 47.4), (14, 45.6), (18, 42.1),
               (23, 38.7), (29, 36.7), (35, 35.1), (42, 35.3), (47, 39.5), (53, 47.1), (61, 66.1)),
        front=((0, 198.0), (2, 198.7), (6, 201.8), (11, 206.6), (15, 209.0), (20, 212.5),
               (27, 218.6), (34, 224.9), (41, 231.2), (48, 236.8), (54, 240.6), (63, 248.5),
               (72, 257.0)),
    )),
    'cma-149955': Mouth(242, 422, 108, 144, 11),
    'cma-137198': Mouth(329, 577, 152, 220, 11),
    'cma-140187': Mouth(252, 434, 169, 153, 8, inner_row=156, profile=RimProfile(
        outer=((0, 86), (2.5, 90), (5, 90.5), (9, 88), (14, 84), (20, 80),
               (26, 76), (36, 71.5), (50, 67), (65, 64), (78, 63)),
        inner=((0, 78), (3, 76.7), (7, 75.5), (12, 73.3), (18, 70.5),
               (25, 67), (36, 63.5), (50, 59.5), (65, 55)),
        front=((0, 166.5), (4, 171), (9, 177), (16, 184), (25, 194),
               (45, 208), (66, 225), (91, 242)),
    )),
    'cma-122443': Mouth(231, 348, 96, 96, 8),
    'cma-140168': Mouth(290, 406, 147, 86, 8, inner_row=142, profile=RimProfile(
        outer=((0, 54.5), (2, 57), (5, 58), (8, 57.7), (13, 55.7), (18, 53.5), (27, 51.3),
               (36, 51), (45, 53), (54, 62), (66, 90), (79, 123)),
        inner=((0, 54.5), (2, 50), (4, 46.5), (7, 43.5), (13, 42.5), (22, 42.5), (33, 43),
               (45, 45), (55, 54), (70, 91)),
        front=((0, 147), (5, 151), (13, 156), (18, 162), (27, 170), (36, 176), (45, 184),
               (54, 191), (66, 202), (80, 216)),
    )),
    'cma-76524': Mouth(311, 589, 297, 246, 11, inner_row=254, profile=RimProfile(
        outer=((0, 131), (1, 135), (4, 138), (9, 139), (17, 140), (23, 143),
               (31, 155), (42, 177), (55, 199), (72, 221), (92, 236), (112, 245)),
        inner=((0, 131), (1, 127.5), (4, 124), (8, 123), (14, 123.5),
               (21, 126), (30, 137), (42, 160), (55, 184), (72, 208)),
        front=((0, 297), (8, 302), (18, 311), (30, 321),
               (48, 334), (72, 353), (94, 370)),
    )),
    'cma-94798': Mouth(241, 357, 111, 98, 8),
    'cma-154732': Mouth(235, 390, 122, 128, 9),
    'cma-84460': Mouth(256, 442, 207, 160, 8, inner_row=197),
    'cma-93946': Mouth(219, 459, 139, 211, 8, inner_row=132, profile=RimProfile(
        outer=((0, 115.5), (2, 119.5), (4.5, 118), (8, 113), (13, 106),
               (20, 98), (27, 90), (38, 83), (51, 78), (65, 76), (79, 73)),
        inner=((0, 109), (2.5, 107), (6, 104), (12, 98), (19, 90),
               (27, 82), (40, 74), (55, 69)),
        front=((0, 138.5), (2, 140), (5, 142.7), (11, 148.3), (18, 157),
               (27, 165), (42, 177), (58, 188), (80, 209)),
    )),
    'cma-94847': Mouth(292, 382, 166, 72, 9),
}


# Height above the support plane and measured outer radius in source photo pixels.
# The projected bottom ellipse does not taper to a point in the actual vessel.
CATALOG_FEET = {
    'cma-134979': ((0, 117.5), (1.4, 119), (5, 120), (12, 120.5), (22, 121), (36, 121.5),
                   (47, 122.5), (58, 123)),
    'cma-140168': ((0, 116.5), (1.5, 119), (5, 120), (11, 121), (20, 121.5), (33, 122),
                   (46, 123.2), (60, 124.2)),
    'cma-284746': ((0, 102.5), (1.4, 103.8), (4, 105.0), (10, 105.6), (20, 106.2), (30, 107.3),
                   (42, 108.6), (54, 110.2), (67, 113.7), (79, 118.2)),
    'cma-311692': ((0, 113.3), (1.2, 115.0), (3.3, 116.7), (8, 117.5), (16, 118.1), (26, 118.1),
                   (36, 117.8), (46, 116.8), (56, 115.1), (65, 114.0), (73, 114.3)),
    'cma-111799': ((0, 105), (2, 110), (6, 113), (12, 114), (22, 114.5),
                   (33, 114), (44, 114.5), (55, 116), (62, 118)),
    'cma-140187': ((0, 83), (2, 87.5), (5, 90), (11, 92), (20, 93),
                   (32, 93.5), (44, 95)),
    'cma-93946': ((0, 90), (2, 94), (5, 95), (12, 95.5), (21, 96),
                  (34, 96), (48, 99)),
}


# Radius ratio and depth measured from the available museum underside views.
CATALOG_FOOT_RECESSES = {
    'cma-134979': (.86, 4.8),
    'cma-140168': (.865, 3.4),
    'cma-311692': (.84, 5.0),
}

# Front trough row and peak-to-trough radial relief for the thrown green vase.
CATALOG_RIBS = {
    'cma-134979': ((173, 0.48), (190, 0.51), (220, 0.64), (240, 0.45), (260, 0.67), (278, 0.74),
                   (304, 0.9), (325, 1.01), (345, 1.19), (367, 1.4), (393, 1.1), (412, 1.46),
                   (432, 1.5), (456, 1.44), (478, 1.37), (496, 1.21), (514, 1.04), (534, 0.83),
                   (555, 1.26), (570, 0.93), (594, 1.61), (612, 1.5), (634, 1.57), (659, 1.7),
                   (682, 1.46), (701, 1.58), (723, 1.74), (747, 1.18), (771, 1.27), (798, 1.01)),
}


def exterior_source_rows(rows, top, mouth):
    """Move past the photographed opening to sample the front of the rim."""
    shift = max(0, mouth.front_row - top)
    weight = np.clip(1 - (rows - top) / max(28, 3.5 * shift), 0, 1)
    sampled = rows + shift * weight**2 * (3 - 2 * weight)
    if mouth.profile:
        depths, photo_rows = np.asarray(mouth.profile.front).T
        sampled = blend_rim_profile(rows - top, sampled, depths, photo_rows)
    return sampled


def blend_rim_profile(depth, original, stations, values):
    """Follow the measured section before merging back into the photo-derived body."""
    weight = np.clip((stations[-1] - depth) / (stations[-1] - stations[-2]), 0, 1)
    weight = weight**2 * (3 - 2 * weight)
    measured = PchipInterpolator(stations, values)(np.clip(depth, 0, stations[-1]))
    return original + (measured - original) * weight


def calibrated_rim(rows, left, right, top, mouth):
    """Keep the photographed width at the lip and blend into the neck."""
    sampled = exterior_source_rows(rows, top, mouth)
    left = np.interp(sampled, rows, left)
    right = np.interp(sampled, rows, right)
    span = max(8, (mouth.right - mouth.left) * .065)
    weight = np.clip(1 - (rows - top) / span, 0, 1)
    weight = weight**2 * (3 - 2 * weight)
    return left + (mouth.left - left) * weight, right + (mouth.right - right) * weight


def interior_radius(depth, outer_radius, mouth):
    """Estimate the wall from the lip measurement and taper it into the body."""
    if not mouth.opening:
        return np.zeros_like(outer_radius)
    lip_wall = (mouth.right - mouth.left - mouth.opening) / 2
    blend = np.exp(-depth / max(lip_wall, 6))
    thickness = mouth.wall + (lip_wall - mouth.wall) * blend
    radius = np.maximum(outer_radius - thickness, outer_radius * .45)
    if mouth.profile:
        depths, measured = np.asarray(mouth.profile.inner).T
        radius = blend_rim_profile(depth, radius, depths, measured)
    return radius


def interior_floor(top, bottom, mouth):
    return bottom - max(2 * mouth.wall, .047 * (bottom - top))


def rim_section(rows, centers, radius, top, mouth):
    depths, measured = np.asarray(mouth.profile.outer).T
    depth = np.maximum(rows - top, 0)
    radius = blend_rim_profile(depth, radius, depths, measured)
    lip_center = (mouth.left + mouth.right) / 2
    weight = np.clip((52 - depth) / 28, 0, 1)
    return centers + (lip_center - centers) * weight**2 * (3 - 2 * weight), radius


def foot_section(rows, centers, radius, bottom, foot):
    heights, measured = np.asarray(foot).T
    height = np.maximum(bottom - rows, 0)
    radius = blend_rim_profile(height, radius, heights, measured)
    center = np.interp(bottom - heights[-2], rows, centers)
    weight = np.clip(1 - height / heights[-1], 0, 1)
    return centers + (center - centers) * weight**2 * (3 - 2 * weight), radius


def mouth_sections(surface, mouth, *, foot=None):
    """Trace the photographed exterior for vessels without local attachments."""
    left, top, _, bottom = surface.projection['sourceBounds']
    photo_rows = np.flatnonzero(surface.mask.any(axis=1))
    edges = np.array([np.flatnonzero(surface.mask[row])[[0, -1]] + left for row in photo_rows])
    rows = np.linspace(top, bottom, 161)
    outer_left, outer_right = (
        gaussian_filter1d(np.interp(rows, photo_rows + top, edge), .9)
        for edge in edges.T
    )
    outer_left, outer_right = calibrated_rim(rows, outer_left, outer_right, top, mouth)
    centers = (outer_left + outer_right) / 2
    radius = (outer_right - outer_left) / 2
    if mouth.profile:
        detailed_rows = np.r_[top + np.arange(25), rows[rows > top + 25]]
        centers, radius = rim_section(detailed_rows, np.interp(detailed_rows, rows, centers),
                                      np.interp(detailed_rows, rows, radius), top, mouth)
        rows = detailed_rows
    if foot:
        detailed_rows = np.unique(np.r_[rows, bottom - np.asarray(foot)[:, 0]])
        centers, radius = foot_section(detailed_rows, np.interp(detailed_rows, rows, centers),
                                       np.interp(detailed_rows, rows, radius), bottom, foot)
        rows = detailed_rows
    return rows, centers, radius


def build_catalog_vessel(surface, mouth, *, device='cpu', high_detail=False, foot=None,
                         recess=None, ribs=None):
    """Revolve the outer wall, continuous lip, inner wall and vessel floor."""
    left, top, right, bottom = surface.projection['sourceBounds']
    rows, centers, outer = mouth_sections(surface, mouth, foot=foot)
    floor = interior_floor(top, bottom, mouth)
    floor_radius = np.interp(floor, rows, outer)
    exterior_rows, exterior = rows, outer
    if ribs:
        troughs, excursion = np.asarray(ribs).T
        peaks = (troughs[1:] + troughs[:-1]) / 2
        exterior_rows = np.unique(np.r_[rows, troughs, peaks])
        phase = np.interp(exterior_rows, troughs, np.arange(len(troughs)))
        strength = np.clip(np.minimum(exterior_rows - troughs[0], troughs[-1] - exterior_rows) / 27, 0, 1)
        offset = -.5 * np.cos(2 * np.pi * phase) * np.interp(exterior_rows, troughs, excursion)
        exterior = np.interp(exterior_rows, rows, outer) + offset * strength**2 * (3 - 2 * strength)
    outer_path = np.column_stack([exterior[::-1], bottom - exterior_rows[::-1]])
    underside = [[0, 0]]
    if recess:
        ratio, depth = recess
        lip = outer[-1] * ratio
        underside = [[0, depth], [lip - 2, depth], [lip, depth * .65], [lip + 1.8, 0]]
    if mouth.opening:
        inner_rows = np.r_[rows[rows < floor], floor]
        thickness = interior_radius(inner_rows - top, np.r_[outer[rows < floor], floor_radius], mouth)
        inner_path = np.column_stack([thickness, bottom - inner_rows])
        if np.isclose(thickness[0], outer[0]):
            # A rounded rim can share the crest across the two profiles.
            inner_path = inner_path[1:]
        section = np.vstack([underside, outer_path, inner_path, [0, bottom - floor]])
    else:
        section = np.vstack([underside, outer_path, [0, bottom - top]])
    if high_detail:
        return _dense_revolve(section, rows, centers, left, right, top, bottom, device)
    mesh = trimesh.creation.revolve(section, sections=128)
    old_x, old_y, old_z = mesh.vertices.T.copy()
    offset = np.interp(bottom - old_z, rows, centers) - (left + right) / 2
    mesh.vertices = np.column_stack([old_x + offset, old_z, -old_y]) * (DISPLAY_HEIGHT / (bottom - top))
    mesh.fix_normals()
    return mesh


def _dense_revolve(section, rows, centers, left, right, top, bottom, device):
    # Two triangles per ring and angular sector, including the pair of caps.
    ring_count, sectors = 625, 800
    path = section[1:-1]
    path = path[np.r_[True, np.linalg.norm(np.diff(path, axis=0), axis=1) > 1e-6]]
    lengths = np.linalg.norm(np.diff(path, axis=0), axis=1)
    arc = np.r_[0, np.cumsum(lengths)]
    # Keep the measured rim and floor stations and spend the extra samples
    # along the longer segments of the exterior and interior meridians.
    desired = (ring_count - len(path)) * lengths / arc[-1]
    extra = desired.astype(int)
    order = np.argsort(extra - desired, kind='stable')
    extra[order[:ring_count - len(path) - extra.sum()]] += 1
    samples = np.concatenate([
        *(np.linspace(a, b, n + 1, endpoint=False) for a, b, n in zip(arc[:-1], arc[1:], extra)),
        arc[-1:],
    ])
    radius, height = PchipInterpolator(arc, path)(samples).T
    center = np.interp(bottom - height, rows, centers) - (left + right) / 2
    heights = section[[0, -1], 1]
    pole_x = np.interp(bottom - heights, rows, centers) - (left + right) / 2
    scale = DISPLAY_HEIGHT / (bottom - top)

    xp, options = np, {}
    if device == 'cuda':
        import torch as xp
        options = {'device': device}
    rad, y, cx = xp.asarray(np.stack((radius, height, center)), dtype=xp.float32, **options)
    theta = xp.arange(sectors, dtype=xp.float32, **options) * (2 * np.pi / sectors)
    c, s = xp.cos(theta)[None, :], xp.sin(theta)[None, :]
    grid = rad[:, None] * c
    rings = xp.stack((grid + cx[:, None], xp.broadcast_to(y[:, None], grid.shape), -rad[:, None] * s), -1)
    poles = xp.asarray(np.column_stack((pole_x, heights, np.zeros(2))), dtype=xp.float32, **options)
    vertices = xp.concatenate((poles[:1], rings.reshape(-1, 3), poles[1:])) * scale

    indices = xp.arange(1, 1 + ring_count * sectors, dtype=xp.int32, **options).reshape(ring_count, sectors)
    next_sector = xp.roll(indices, -1, 1)
    last_pole = xp.full_like(indices[-1], len(vertices) - 1)
    faces = xp.concatenate((
        xp.stack((xp.zeros_like(indices[0]), next_sector[0], indices[0]), -1),
        xp.stack((indices[:-1], next_sector[:-1], next_sector[1:]), -1).reshape(-1, 3),
        xp.stack((indices[:-1], next_sector[1:], indices[1:]), -1).reshape(-1, 3),
        xp.stack((last_pole, indices[-1], next_sector[-1]), -1),
    ))

    dr, dy, dx = xp.asarray(np.gradient(np.stack((radius, height, center)), samples, axis=1),
                           dtype=xp.float32, **options)
    directions = xp.stack((dy[:, None] * c, -dr[:, None] - dx[:, None] * c, -dy[:, None] * s), -1)
    normals = directions / xp.sqrt(xp.sum(directions**2, -1, keepdims=True)).clip(1e-8)
    pole_normals = xp.asarray([[0, -1, 0], [0, 1, 0]], dtype=xp.float32, **options)
    normals = xp.concatenate((pole_normals[:1], normals.reshape(-1, 3), pole_normals[1:]))
    if device == 'cuda':
        vertices, faces, normals = (array.cpu().numpy() for array in (vertices, faces, normals))
    return trimesh.Trimesh(vertices=vertices, faces=faces, vertex_normals=normals, process=False)
