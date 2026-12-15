"""Fit the round portions of a photographed vessel without replacing its mesh."""
import numpy as np
import trimesh
from scipy.ndimage import gaussian_filter1d

from .config import DISPLAY_HEIGHT


def photo_profile(surface):
    mask = surface.mask
    count, width = mask.shape
    valid = np.flatnonzero(mask.any(axis=1))
    edges = np.array([np.flatnonzero(mask[row])[[0, -1]] for row in valid])
    columns = np.column_stack([np.interp(np.arange(count), valid, edge) for edge in edges.T])
    return (columns / (width - 1) - .5) * surface.width


def _section_radii(mesh, levels, angles):
    """Measure the outermost radius even on a section containing inner walls."""
    y = mesh.vertices[:, 1]
    heights = y[mesh.faces]
    low, high = heights.min(axis=1), heights.max(axis=1)
    radii = np.full((len(levels), len(angles)), np.nan)
    centers = np.full((len(levels), 2), np.nan)
    for i, level in enumerate(levels):
        faces = np.flatnonzero((low < level) & (high > level))
        if not len(faces):
            continue
        lines = trimesh.intersections.mesh_plane(
            mesh, [0, 1, 0], [0, level, 0], local_faces=faces, cached_dots=y - level,
        )[:, :, [0, 2]]
        if not len(lines):
            continue
        endpoints = lines.reshape(-1, 2)
        center = (endpoints.max(axis=0) + endpoints.min(axis=0)) / 2
        p = lines[:, 0, :] - center
        s = lines[:, 1, :] - lines[:, 0, :]
        dx, dz = angles.T[:, :, None]
        den = dx * s[:, 1] - dz * s[:, 0]
        parallel = abs(den) < 1e-10
        den[parallel] = 1
        segment = (p[:, 0] * dz - p[:, 1] * dx) / den
        distance = (p[:, 0] * s[:, 1] - p[:, 1] * s[:, 0]) / den
        hits = np.where(~parallel & (segment >= 0) & (segment <= 1) & (distance > 0), distance, 0)
        radius = hits.max(axis=1)
        if np.all(radius > .15):
            radii[i] = radius
            centers[i] = center
    return radii, centers


def round_upload_body(mesh, surface, *, handle_band=None, protect_asymmetry=False):
    """Fit depth on round bodies while retaining the photographed frontal silhouette."""
    levels = np.linspace(.30, 28.35, 54)
    theta = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    angles = np.column_stack([np.sin(theta), np.cos(theta)])
    radii, centers = _section_radii(mesh, levels, angles)
    valid = np.isfinite(centers[:, 0])
    if valid.sum() < .65 * len(levels):
        return mesh

    rows = np.linspace(DISPLAY_HEIGHT, 0, len(surface.mask))
    left, right = np.column_stack([
        np.interp(levels, rows[::-1], edge[::-1]) for edge in photo_profile(surface).T
    ]).T
    photo_radius = (right - left) / 2
    centers = np.column_stack([np.interp(levels, levels[valid], c[valid]) for c in centers.T])
    radii = np.column_stack([np.interp(levels, levels[valid], r[valid]) for r in radii.T])
    quarter = len(angles) // 4
    x_radius = radii[:, [quarter, 3 * quarter]].mean(axis=1)
    z_radius = radii[:, [0, 2 * quarter]].mean(axis=1)
    belly = photo_radius > .68 * photo_radius.max()
    if handle_band is not None:
        _, _, handle_weight = handle_band.at_height(levels)
        belly &= handle_weight < .35
    if belly.sum() < 5:
        return mesh
    aspect = np.median(z_radius[belly] / np.maximum(x_radius[belly], .1))
    low, median, high = np.percentile(radii[belly], [10, 50, 90], axis=1)
    # Four equally spaced corners can have a unit aspect ratio too.
    corners = 2 * np.abs(np.mean(radii[belly] * np.exp(-4j * theta), axis=1)) / median
    if (not .78 <= aspect <= 1.32 or np.median((high - low) / median) > .24
            or np.median(corners) > .07):
        return mesh

    typical = np.percentile(radii, 42, axis=1)
    goal = np.minimum(photo_radius, x_radius * 1.06)
    goal = gaussian_filter1d(goal, 1.1, mode="nearest")
    obvious_handle = np.clip((photo_radius / np.maximum(typical, .1) - 1.045) / .085, 0, 1)
    visible_edge = np.clip((abs(angles[:, 0]) - .57) / .31, 0, 1)
    protect = 1 - obvious_handle[:, None] * visible_edge**2
    stable = np.clip((photo_radius / photo_radius.max() - .21) / .20, 0, 1)
    stable *= np.clip((levels - .6) / 1.8, 0, 1) * np.clip((28.35 - levels) / 2.0, 0, 1)
    if handle_band is not None:
        stable *= 1 - .93 * handle_weight
    if protect_asymmetry:
        # A spout or shoulder attachment adds width to a photo without
        # increasing the underlying body's depth at that section.
        photo_center = (left + right) / 2
        offset = abs(photo_center - gaussian_filter1d(photo_center, 4))
        offset = gaussian_filter1d(offset, 1.1)
        stable *= np.clip(1 - offset / max(.05 * photo_radius.max(), .25), 0, 1)
    stable *= np.clip((np.minimum(x_radius, z_radius) / np.maximum(x_radius, z_radius) - .60) / .20, 0, 1)

    # Keep the depth adjustment broad so that it does not reproduce local
    # sampling rings. A second, limited radial correction removes the rings.
    baseline = gaussian_filter1d(gaussian_filter1d(radii, 1.35, axis=1, mode="wrap"), 1.2, axis=0)
    scale = (goal[:, None] / baseline).clip(.75, 1.19)
    scale = 1 + .83 * stable[:, None] * protect * (scale - 1)
    scale = gaussian_filter1d(gaussian_filter1d(scale, .65, axis=1, mode="wrap"), .8, axis=0)

    v = mesh.vertices.copy()
    y = v[:, 1]
    xz = v[:, [0, 2]]
    center = np.column_stack([np.interp(y, levels, c) for c in centers.T])
    delta = xz - center
    heading = np.mod(np.arctan2(delta[:, 0], delta[:, 1]) * len(theta) / (2 * np.pi), len(theta))
    index = heading.astype(int) % len(theta)
    angle_mix = heading - np.floor(heading)
    height_index = np.interp(y, levels, np.arange(len(levels)))
    lower = height_index.astype(int)
    upper = np.minimum(lower + 1, len(levels) - 1)
    height_mix = height_index - lower
    next_angle = (index + 1) % len(theta)

    def interpolate(sample):
        bottom = sample[lower, index] * (1 - angle_mix) + sample[lower, next_angle] * angle_mix
        top = sample[upper, index] * (1 - angle_mix) + sample[upper, next_angle] * angle_mix
        return bottom * (1 - height_mix) + top * height_mix

    radius = np.linalg.norm(delta, axis=1)
    difference = interpolate(baseline) - radius
    eligible = np.interp(y, levels, stable) * np.clip((.65 - abs(difference)) / .28, 0, 1)
    correction = .84 * eligible * np.clip(difference, -.34, .34) / np.maximum(radius, .15)
    front_edge = (abs(delta[:, 0]) / np.maximum(radius, .15)).clip(0, 1)**8
    v[:, 0] += delta[:, 0] * correction * (1 - front_edge)
    v[:, 2] = center[:, 1] + delta[:, 1] * (interpolate(scale) + correction)
    result = mesh.copy()
    result.vertices = v
    return result
