"""Geometry-guided photo baking for single-image reconstruction."""

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt, gaussian_filter, gaussian_filter1d, map_coordinates

from .config import DISPLAY_HEIGHT


def _smoothstep(value):
    value = np.clip(value, 0, 1)
    return value * value * (3 - 2 * value)


def _rasterize(xy, priority, width, height):
    """Rasterize triangles and keep the nearest triangle and its barycentric weights."""
    low = np.maximum(np.ceil(xy.min(axis=1)), 0).astype(np.int32)
    high = np.minimum(np.floor(xy.max(axis=1)), [width - 1, height - 1]).astype(np.int32)
    extent = np.maximum(high - low + 1, 0)
    a, b = (xy[:, :2] - xy[:, 2:3]).transpose(1, 0, 2)
    area = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    triangles = np.flatnonzero((np.abs(area) > 1e-6) & (extent.prod(axis=1) > 0))
    counts = extent[triangles].prod(axis=1)
    end = np.r_[0, np.cumsum(counts)]
    depth = np.full(width * height, -np.inf, dtype=np.float32)
    winner = np.full(width * height, -1, dtype=np.int32)
    weights = np.zeros((width * height, 3), dtype=np.float32)
    start = 0
    while start < len(triangles):
        stop = max(start + 1, np.searchsorted(end, end[start] + 350_000, side='right') - 1)
        face = np.repeat(triangles[start:stop], counts[start:stop])
        offset = np.arange(end[start], end[stop]) - np.repeat(end[start:stop], counts[start:stop])
        columns, rows = extent[face, 0], low[face, 1]
        x = low[face, 0] + offset % columns
        y = rows + offset // columns
        px = x.astype(np.float32) - xy[face, 2, 0]
        py = y.astype(np.float32) - xy[face, 2, 1]
        u = (px * b[face, 1] - py * b[face, 0]) / area[face]
        v = (a[face, 0] * py - a[face, 1] * px) / area[face]
        w = 1 - u - v
        inside = (u >= -1e-5) & (v >= -1e-5) & (w >= -1e-5)
        pixel = (y * width + x)[inside]
        face = face[inside]
        barycentric = np.column_stack([u[inside], v[inside], w[inside]])
        z = np.einsum('ij,ij->i', priority[face], barycentric)
        np.maximum.at(depth, pixel, z)
        front = z == depth[pixel]
        pixel = pixel[front]
        winner[pixel] = face[front]
        weights[pixel] = barycentric[front]
        start = stop
    return depth.reshape(height, width), winner.reshape(height, width), weights.reshape(height, width, 3)


def _photo_coordinates(points, surface):
    return np.stack([points[..., 0] / surface.width + .5, 1 - points[..., 1] / DISPLAY_HEIGHT], axis=-1)


def _body_projection(mesh, surface, chart, width, height):
    """Build a UV position map and reject grazing, occluded and unphotographed texels."""
    _, indices, faces, uv = chart
    points = np.asarray(mesh.vertices, dtype=np.float32)
    # The observed photograph looks along +Z in the aligned mesh coordinates.
    view_width = max(96, round(1000 * surface.mask.shape[1] / max(surface.mask.shape)))
    view_height = max(96, round(1000 * surface.mask.shape[0] / max(surface.mask.shape)))
    view_xy = _photo_coordinates(points, surface) * np.float32([view_width - 1, view_height - 1])
    front_depth, _, _ = _rasterize(view_xy[mesh.faces], points[mesh.faces, 2], view_width, view_height)

    xy = np.asarray(uv[faces], dtype=np.float32).copy()
    xy[:, :, 1] = 1 - xy[:, :, 1]
    xy *= np.float32([width - 1, height - 1])
    left = xy[:, :, 0].min(axis=1) < 0
    right = xy[:, :, 0].max(axis=1) > width - 1
    shift = np.float32([width - 1, 0])
    xy = np.concatenate([xy, xy[left] + shift, xy[right] - shift])
    triangles = indices[np.concatenate([faces, faces[left], faces[right]])]
    xyz = points[triangles]
    # Prefer the exterior surface where a cylindrical chart folds over itself.
    center = float(mesh.bounds[:, 2].mean())
    radius = np.hypot(xyz[:, :, 0], xyz[:, :, 2] - center)
    _, winner, barycentric = _rasterize(xy, radius, width, height)
    drawn = winner >= 0
    projected_x = np.full((height, width), .5, dtype=np.float32)
    confidence = np.zeros_like(projected_x)
    if not drawn.any():
        return projected_x, confidence

    corners = triangles[winner[drawn]]
    weights = barycentric[drawn]
    position = np.einsum('ij,ijk->ik', weights, points[corners])
    normals = np.einsum('ij,ijk->ik', weights, np.asarray(mesh.vertex_normals, dtype=np.float32)[corners])
    incidence = normals[:, 2] / np.maximum(np.linalg.norm(normals, axis=1), 1e-5)
    image = _photo_coordinates(position, surface)
    ix, iy = np.rint(image * [view_width - 1, view_height - 1]).astype(int).T
    depth = front_depth[iy.clip(0, view_height - 1), ix.clip(0, view_width - 1)]
    # Allow for the subpixel difference between the view and UV sample locations.
    tolerance = 3 * max(surface.width / view_width, DISPLAY_HEIGHT / view_height)
    visible = np.isfinite(depth) * _smoothstep((position[:, 2] - depth + tolerance) / tolerance)
    safe = distance_transform_edt(np.pad(surface.mask, 1))[1:-1, 1:-1].astype(np.float32)
    distance = map_coordinates(safe, (image * (np.asarray(safe.shape[::-1]) - 1))[:, ::-1].T,
                               order=1, mode='constant', cval=0)
    # A noisy normal at the silhouette can still face the camera. Bound its
    # weight by its circumferential direction to avoid long grazing streaks.
    angle = np.cos(2 * np.pi * np.where(drawn)[1] / (width - 1))
    facing = np.minimum(incidence, angle + .09)
    projected_x[drawn] = image[:, 0]
    confidence[drawn] = visible * _smoothstep((facing - .26) / .27) * _smoothstep((distance - 1.4) / 4)
    # Bridge subpixel coverage gaps at triangle edges and the periodic chart seam.
    margin = 3
    drawn = np.pad(drawn[:, :-1], ((0, 0), (margin, margin)), mode='wrap')
    nearest_distance, nearest = distance_transform_edt(~drawn, return_indices=True)
    columns = slice(margin, margin + width)
    nearest_y = nearest[0, :, columns]
    nearest_x = (nearest[1, :, columns] - margin) % (width - 1)
    return (projected_x[nearest_y, nearest_x],
            confidence[nearest_y, nearest_x] * (1 - _smoothstep((nearest_distance[:, columns] - 1) / 2)))


def _material_samples(surface, photo, height, handle_band):
    """Estimate glaze color and fine detail from the photographed body at each height."""
    source_width = max(16, min(photo.width, 768))
    source = np.asarray(photo.resize((source_width, height), Image.Resampling.LANCZOS), dtype=np.float32)
    safe = np.asarray(Image.fromarray(surface.mask).resize((source_width, height), Image.Resampling.NEAREST))
    if handle_band is not None:
        columns = np.linspace(0, surface.mask.shape[1] - 1, source_width)
        lo, hi, weight = handle_band.at_height(np.linspace(DISPLAY_HEIGHT, 0, height))
        safe = safe & ((weight[:, None] < .3) | ((columns > lo[:, None]) & (columns < hi[:, None])))
    distance = distance_transform_edt(np.pad(safe, 1))[1:-1, 1:-1]
    core = distance > np.maximum(2, .18 * distance.max(axis=1, keepdims=True))
    if not core.any():
        core = safe if safe.any() else np.ones_like(safe)
    # Pick the dominant glaze cluster across the photographed area. A row
    # cutting through dense decoration must not turn into an invented band.
    colours = source[core]
    boxes = colours.astype(np.int32) // 16
    bins = np.ravel_multi_index(boxes.T, (16, 16, 16))
    histogram = np.bincount(bins, minlength=16**3).reshape(16, 16, 16).astype(np.float32)
    peak = np.asarray(np.unravel_index(gaussian_filter(histogram, .65).argmax(), histogram.shape)) * 16 + 8
    match = core & (np.linalg.norm(source - peak, axis=2) < 47)
    rows = np.flatnonzero(match.sum(axis=1) >= np.maximum(2, .12 * core.sum(axis=1)))
    if not rows.size:
        match, rows = core, np.flatnonzero(core.any(axis=1))
    tone = np.array([np.median(source[row, match[row]], axis=0) for row in rows])
    tone = np.column_stack([np.interp(np.arange(height), rows, channel) for channel in tone.T])
    tone = gaussian_filter1d(tone, max(2, height * .036), axis=0).astype(np.float32)
    local = gaussian_filter(source, (2.1, 2.1, 0), mode='nearest')
    residual = source - local
    contrast = np.sqrt(gaussian_filter(np.mean(residual**2, axis=2), 2.3, mode='nearest'))
    compatible = 1 - _smoothstep((np.linalg.norm(local - tone[:, None], axis=2) - 12) / 33)
    compatible *= 1 - _smoothstep((contrast - 4) / 9)
    grain = np.clip(residual, -9, 9) * (compatible * _smoothstep((distance - 2) / 4))[:, :, None]
    grain = np.pad(grain, ((0, 0), (1, 1), (0, 0)), mode='edge')
    return tone, source, grain


def _complete_body(surface, photo, projected_x, confidence, handle_band):
    """Extend the observed boundary briefly, then quilt only the nearby glaze detail."""
    height, width = confidence.shape
    tone, source, grain = _material_samples(surface, photo, height, handle_band)
    fallback = np.broadcast_to(tone[:, None], (height, width, 3)).copy()
    # Small overlapping donors limit repeated ornaments and preserve the scale of the glaze.
    # Cyclic weights keep the two copies of the front seam identical.
    turns = np.linspace(0, 1, width, dtype=np.float32)
    tile_count = int(np.clip(width // 58, 8, 26))
    tile_width = (width - 1) / tile_count
    random = np.random.default_rng(172)
    row = np.arange(height)[:, None]
    mass = np.zeros(width, dtype=np.float32)
    detail = np.zeros_like(fallback)
    for index, center in enumerate(random.uniform(.22, .78, tile_count)):
        offset = (turns - index / tile_count + .5) % 1 - .5
        columns = np.flatnonzero(abs(offset) < .85 / tile_count)
        delta = offset[columns] * (width - 1)
        weight = _smoothstep(1 - abs(delta) / (.85 * tile_width))
        source_x = np.clip(1 + center * (source.shape[1] - 1) + delta * (.65 * source.shape[1] / width),
                           0, grain.shape[1] - 1)
        lo = np.floor(source_x).astype(int)
        frac = (source_x - lo)[None, :, None]
        sample = grain[row, lo] * (1 - frac) + grain[row, np.minimum(lo + 1, grain.shape[1] - 1)] * frac
        detail[:, columns] += sample * weight[None, :, None]
        mass[columns] += weight
    fallback += .8 * detail / np.maximum(mass, 1e-5)[None, :, None]

    # Pull color a short distance from the last reliably projected texels. Only
    # nearby UVs borrow it. Fine details in the observed area come from the photo.
    trusted = confidence >= .72
    for sign in (-1, 1):
        distance = (turns * sign) % 1
        limit = (distance > .035) & (distance < .27)
        candidates = np.where(trusted & limit, distance, 0)
        edge = candidates.argmax(axis=1)
        valid = candidates.max(axis=1) > 0
        edge_x = np.rint(projected_x[np.arange(height), edge] * (source.shape[1] - 1)).astype(int)
        edge_color = source[np.arange(height), edge_x.clip(0, source.shape[1] - 1)]
        strength = (1 - _smoothstep((distance[None, :] - distance[edge, None]) / .073))
        strength *= _smoothstep((distance - .028) / .045) * (1 - _smoothstep((distance - .25) / .07))
        strength *= gaussian_filter1d(valid.astype(np.float32), 3.5)[:, None]
        difference = np.clip(edge_color - tone, -38, 38)
        difference = gaussian_filter1d(np.where(valid[:, None], difference, 0), 3.5, axis=0)
        fallback += strength[:, :, None] * difference[:, None, :] * .77
    fallback[:, -1] = fallback[:, 0]
    return Image.fromarray(np.rint(fallback).clip(0, 255).astype(np.uint8))


def _bake_rgb(photo, filler, projected_x, confidence, width, height, device):
    """Sample full-resolution photo pixels in bands to bound CUDA working memory."""
    projected_x = np.asarray(Image.fromarray(projected_x).resize((width, height), Image.Resampling.BILINEAR))
    confidence = np.asarray(Image.fromarray(confidence.astype(np.float32)).resize((width, height), Image.Resampling.BILINEAR))
    result = np.array(filler.resize((width, height), Image.Resampling.BICUBIC))
    pixels = np.asarray(photo, dtype=np.float32)
    rows = np.linspace(0, 1, height, dtype=np.float32)
    use_cuda = str(device).startswith('cuda')
    if use_cuda:
        import torch
        from torch.nn.functional import grid_sample

        source = torch.from_numpy(pixels.copy()).to(device).permute(2, 0, 1).unsqueeze(0)
    for start in range(0, height, 128):
        band = slice(start, start + 128)
        x, y = projected_x[band], rows[band, None]
        weight = confidence[band, :, None]
        if use_cuda:
            grid = np.stack([x, np.broadcast_to(y, x.shape)], axis=-1)
            grid = torch.from_numpy(grid).to(device).mul_(2).sub_(1)[None]
            sampled = grid_sample(source, grid, mode='bicubic', padding_mode='border', align_corners=True)
            sampled = sampled[0].permute(1, 2, 0).cpu().numpy()
        else:
            coordinates = [np.broadcast_to(y * (photo.height - 1), x.shape), x * (photo.width - 1)]
            sampled = np.stack([map_coordinates(channel, coordinates, order=1, mode='nearest')
                                for channel in pixels.transpose(2, 0, 1)], axis=-1)
        original = result[band]
        result[band] = np.rint(original + weight * (sampled - original)).clip(0, 255).astype(np.uint8)
    result[:, -1] = result[:, 0]
    return Image.fromarray(result)


def bake_body_chart(mesh, surface, chart, width, height, *, handle_band=None, device='cpu'):
    """Bake the observed view over a geometry-aligned material completion in UV space."""
    guide_width, guide_height = min(1152, width), min(800, height)
    photo = getattr(surface, 'texture_atlas', surface.atlas)
    projected_x, confidence = _body_projection(mesh, surface, chart, guide_width, guide_height)
    filler = _complete_body(surface, photo, projected_x, confidence, handle_band)
    return _bake_rgb(photo, filler, projected_x, confidence, width, height, device)


def bake_attachment_chart(surface, handle_band, width, height):
    """Feather the photographed ring into the adjoining body glaze at its roots."""
    photo = getattr(surface, 'texture_atlas', surface.atlas)
    guide_height = min(height, 800)
    tone, _, _ = _material_samples(surface, photo, guide_height, handle_band)
    tone = Image.fromarray(np.rint(tone[:, None]).astype(np.uint8)).resize((1, height), Image.Resampling.BILINEAR)
    lo, hi, row_weight = handle_band.at_height(np.linspace(DISPLAY_HEIGHT, 0, height))
    columns = np.linspace(0, surface.mask.shape[1] - 1, width)
    offset = np.maximum(lo[:, None] - columns, columns - hi[:, None])
    feather = max(2, surface.mask.shape[1] * .026)
    alpha = _smoothstep(offset / feather) * _smoothstep((row_weight[:, None] - .57) / .27)
    pixels = np.asarray(photo.resize((width, height), Image.Resampling.LANCZOS), dtype=np.float32)
    base = np.asarray(tone, dtype=np.float32)
    return Image.fromarray(np.rint(base + alpha[:, :, None] * (pixels - base)).clip(0, 255).astype(np.uint8))
