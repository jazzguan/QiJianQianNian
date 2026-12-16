"""Isolate photographed attachments, rebuild them and weld them onto the host."""
from dataclasses import dataclass, field, replace

import cv2
import numpy as np
import trimesh
from PIL import Image
from scipy.interpolate import CubicHermiteSpline
from scipy.ndimage import binary_fill_holes, distance_transform_edt, gaussian_filter, gaussian_filter1d, grey_opening, median_filter

from .config import DISPLAY_HEIGHT
from .image_purifier import _frame, encode_image, open_reference
from .raster import Orthographic, rasterize
from .reconstruction_engine import TURBO_ENGINE, reconstruct_part
from .upload_topology import _handle_holes, photo_lip


@dataclass(frozen=True)
class PartCrop:
    photo: Image.Image
    bounds: tuple
    alternatives: dict = field(default_factory=dict)
    preferred: str = 'base'
    foreground: np.ndarray | None = field(default=None, repr=False, compare=False)
    guidance: dict = field(default_factory=dict)


def _mask_box(surface, bbox, *, margin=0.):
    edges = np.asarray(bbox, dtype=float)
    pad = (edges[2:] - edges[:2]) * margin
    extent = np.array(surface.mask.shape[::-1])
    low = np.floor(np.maximum(edges[:2] - pad, 0.) * extent).astype(int)
    high = np.ceil(np.minimum(edges[2:] + pad, 1.) * extent).astype(int)
    return *low, *high


def _photo_crop(surface, original, box):
    if original is None:
        return surface.atlas.crop(box)
    if abs(original.width / original.height / (surface.frame_size[0] / surface.frame_size[1]) - 1) > .01:
        # A persisted evidence image may have been recentered independently.
        # Recover the exact photographs' pixels only after feature registration.
        source = np.asarray(original.convert('RGB'))
        evidence = np.asarray(surface.atlas.convert('RGB'))
        sift = cv2.SIFT_create(nfeatures=1300)
        key_a, desc_a = sift.detectAndCompute(cv2.cvtColor(evidence, cv2.COLOR_RGB2GRAY),
                                               np.uint8(surface.mask) * 255)
        key_b, desc_b = sift.detectAndCompute(cv2.cvtColor(source, cv2.COLOR_RGB2GRAY), None)
        if desc_a is None or desc_b is None or len(desc_b) < 2:
            return surface.atlas.crop(box)
        pairs = [(key_a[a.queryIdx].pt, key_b[a.trainIdx].pt)
                 for a, b in cv2.BFMatcher().knnMatch(desc_a, desc_b, k=2) if a.distance < .72 * b.distance]
        if len(pairs) < 15:
            return surface.atlas.crop(box)
        a, b = [np.ascontiguousarray(p, dtype='float32').reshape(-1, 1, 2) for p in np.array(pairs).transpose(1, 0, 2)]
        transform, agreement = cv2.estimateAffinePartial2D(a, b, ransacReprojThreshold=3.)
        if transform is None or agreement.sum() < 15 or abs(transform[0, 1]) > .10 * transform[0, 0]:
            return surface.atlas.crop(box)
        inv = cv2.invertAffineTransform(transform)
        left, top, right, bottom = box
        inv[:, 2] -= [left, top]
        factor = float(np.clip(transform[0, 0], 1., 4.))
        width, height = round((right - left) * factor), round((bottom - top) * factor)
        crop = cv2.warpAffine(source, inv * factor, (width, height), flags=cv2.INTER_CUBIC)
        return Image.fromarray(crop)
    x, y, *_ = surface.projection['sourceBounds']
    scale = np.array(original.size) / surface.frame_size
    source = (np.asarray(box).reshape(2, 2) + [x, y]) * scale
    return original.convert('RGB').crop(tuple(np.rint(source.ravel()).astype(int)))


def _smooth_matte(mask):
    """Feather only the contour, leaving the photographic pixels intact."""
    distance = distance_transform_edt(mask) - distance_transform_edt(~mask)
    sigma = max(.7, mask.shape[0] * .003)
    coverage = np.clip(.5 + gaussian_filter(distance, sigma) / 1.6, 0., 1.)
    return Image.fromarray(np.uint8(np.rint(255 * coverage)))


def _gilt_signal(rgb, *, exclude_red=False):
    # Lab separates warm metal from pale glaze even where both are bright.
    lab = cv2.cvtColor(cv2.GaussianBlur(rgb, (3, 3), 0), cv2.COLOR_RGB2LAB).astype(float)
    signal = np.clip((lab[..., 2] - 132.) / 26., 0., 1.) * np.clip((lab[..., 1] - 124.) / 18., 0., 1.)
    if exclude_red:
        # On the side view, nearby red enamel can touch the gold crown.
        # Locate the gold outline, then recover its red interior below.
        signal *= lab[..., 2] >= lab[..., 1] - 9.
    return signal


def _ear_root_mask(photo, foreground, root, side, *, compact):
    """Trace the photographed metal/glaze seam around a projected neck prior."""
    rgb = np.asarray(photo.convert('RGB'))
    if side > 0:
        rgb, foreground, root = rgb[:, ::-1], foreground[:, ::-1], rgb.shape[1] - 1 - root
    height, width = foreground.shape
    rows, columns = np.ogrid[:height, :width]
    warmth = _gilt_signal(rgb) * foreground
    reach = max(4, round(height * .048))
    strip = (columns < root[:, None] + reach) & (columns >= root[:, None] - 2 * reach)
    evidence = np.count_nonzero((warmth > .23) & strip, axis=1)
    active = np.flatnonzero(evidence >= max(2, height * .011))
    if len(active) >= height * .32:
        # Short gaps can be specular highlights. Longer gaps separate the
        # handle from unrelated painted details above or below it.
        breaks = np.flatnonzero(np.diff(active) > max(4, round(height * .055))) + 1
        active = max(np.split(active, breaks), key=lambda run: run[-1] - run[0])
    if len(active) < height * .26:
        mask = foreground & (columns <= root[:, None])
    else:
        first, last = active[[0, -1]]
        edge_width = min(max(2, round(height * .010)), max(1, (width - 1) // 2))
        offsets = np.arange(-reach, reach + 1)
        choices = np.rint(root[:, None]).astype(int) + offsets
        choices = np.clip(choices, edge_width, width - edge_width - 1)
        left = np.mean([warmth[rows, choices - offset] for offset in range(1, edge_width + 1)], axis=0)
        right = np.mean([warmth[rows, choices + offset] for offset in range(1, edge_width + 1)], axis=0)
        merit = (left - right) - .30 * (offsets / reach) ** 2
        peaks = np.argmax(merit, axis=1)
        found = (merit[rows[:, 0], peaks] > .18) & (evidence >= max(2, height * .011))
        anchors = np.flatnonzero(found & (rows[:, 0] >= first) & (rows[:, 0] <= last))
        if len(anchors) >= (last - first) * .20:
            traced = np.interp(np.arange(height), anchors, choices[anchors, peaks[anchors]])
            traced = gaussian_filter1d(median_filter(traced, size=max(3, round(height * .055) | 1)),
                                      max(1., height * .024))
            root = .83 * traced + .17 * root
        # Leave a narrow backing for the ear to meet the neck, tapering it
        # at both ends so it doesn't carry a rectangular strip of glaze.
        row = rows[:, 0]
        taper = np.clip(np.minimum(row - first, last - row) / max(1., height * .07), 0., 1.)
        root += taper * height * (.008 if compact else .017)
        mask = foreground & (columns <= root[:, None])
        cap = max(2, round(height * .013))
        mask[:max(0, first - cap)] = False
        mask[last + cap + 1:] = False
    return mask[:, ::-1] if side > 0 else mask


def _with_matte(photo, mask):
    cut = photo.copy()
    cut.putalpha(_smooth_matte(mask))
    return cut


def _same_attachment(initial, candidate):
    """Bound edits and keep any photographed opening connected to itself."""
    area = np.count_nonzero(initial)
    if np.count_nonzero(initial ^ candidate) > .22 * area:
        return False
    holes = binary_fill_holes(initial) & ~initial
    remaining = binary_fill_holes(candidate) & ~candidate
    if np.count_nonzero(holes & remaining) < .95 * np.count_nonzero(holes):
        return False
    if np.count_nonzero(remaining & ~holes) > max(4, .003 * area):
        return False
    return _single_outline(candidate)


def _single_outline(candidate):
    count, _, stats, _ = cv2.connectedComponentsWithStats(np.uint8(candidate), connectivity=8)
    return count > 1 and stats[1:, cv2.CC_STAT_AREA].max() >= .98 * np.count_nonzero(candidate)


def _check_ear_crop(crop, retry=None):
    # Test the alpha that will reach the generator. A neck profile can
    # sever the mount even when the entire ear is inside the selected box.
    if _single_outline(np.asarray(crop.photo.getchannel('A')) > 128):
        return crop
    if retry is not None:
        return _check_ear_crop(retry())
    raise ValueError('瓶耳正面裁切出现分离区域，请重新核对耳根与上下连接，未提交该部件出模')


def _continuous_seam(merit, step_penalty):
    """Maximize edge evidence along the height while discouraging jumps."""
    positions = np.arange(merit.shape[1])
    transition = step_penalty * (positions[:, None] - positions[None, :]) ** 2
    score = merit[0]
    history = []
    for row in merit[1:]:
        choices = score[:, None] - transition
        history.append(choices.argmax(axis=0))
        score = row + choices.max(axis=0)
    path = [score.argmax()]
    for parents in reversed(history):
        path.append(parents[path[-1]])
    return np.asarray(path[::-1])


def _front_crop_options(photo, foreground, initial, side):
    # Work from the outside of the vessel toward the neck on either side.
    rgb = np.asarray(photo.convert('RGB'))
    if side > 0:
        rgb, foreground, initial = rgb[:, ::-1], foreground[:, ::-1], initial[:, ::-1]
    height, width = initial.shape
    ys = np.flatnonzero(initial.any(axis=1))
    if len(ys) < 24:
        return {}, 'base'
    first, last = ys[[0, -1]]
    rows = np.arange(first, last + 1)
    columns = np.arange(width)
    original_edge = np.interp(rows, ys, width - 1 - initial[ys, ::-1].argmax(axis=1))
    radius = max(3, round(height * .043))
    offset = max(2, round(height * .010))
    xs = np.arange(max(offset, round(original_edge.min()) - radius),
                   min(width - offset, round(original_edge.max()) + radius + 1))
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(float)
    # The dark mount lightens toward the glaze, even where gold tones fade.
    contrast = .80 * lab[..., 0] / 180 - .20 * lab[..., 2] / 34
    contrast = gaussian_filter(contrast, (max(1., height * .004), max(1., height * .006)))
    edges = {}
    if len(xs) >= 3:
        gradient = contrast[np.ix_(rows, xs + offset)] - contrast[np.ix_(rows, xs - offset)]
        distance = (xs - original_edge[:, None]) / max(3., height * .020)
        path = xs[_continuous_seam(gradient - .017 * distance ** 2, .10)]
        edges['seam'] = gaussian_filter1d(path.astype(float), max(2., height * .020))

    gap, sample = max(3, round(height * .025)), max(9, round(height * .11))
    above = np.arange(max(0, first - gap - sample), first - gap)
    below = np.arange(last + gap, min(height, last + gap + sample))
    above, below = [samples[foreground[samples].any(axis=1)] for samples in (above, below)]
    if min(len(above), len(below)) >= 6:
        x = foreground.argmax(axis=1)
        knots = np.asarray([first, last])
        slopes, intercepts = np.asarray([np.polyfit(samples, x[samples], 1) for samples in (above, below)]).T
        wall = CubicHermiteSpline(knots, slopes * knots + intercepts, slopes)(rows)
        backing = wall + height * .008
        edges['neck'] = .35 * original_edge + .65 * backing

    # Ignore the very ends for scoring. The gold tip may converge into the
    # neck there, even when the rest of the mounting edge is clear.
    margin = max(2, round(len(rows) * .035))
    core = slice(margin, -margin)

    def seam_evidence(edge):
        fitted = np.polyval(np.polyfit(rows[core], edge[core], 2), rows[core])
        curvature_error = np.sqrt(np.mean((edge[core] - fitted) ** 2)) / len(rows)
        points = np.clip(np.rint(edge[core]).astype(int), offset, width - offset - 1)
        strength = contrast[rows[core], points + offset] - contrast[rows[core], points - offset]
        return curvature_error, float(np.quantile(strength, .20))

    options, evidence = {}, {}
    for name, edge in edges.items():
        edge = np.clip(edge, original_edge - radius, original_edge + radius)
        candidate = np.zeros_like(initial)
        candidate[rows] = foreground[rows] & (columns <= edge[:, None])
        if _same_attachment(initial, candidate):
            options[name] = _with_matte(photo, candidate[:, ::-1] if side > 0 else candidate)
            evidence[name] = seam_evidence(edge)
    preferred = 'base'
    if 'seam' in evidence and evidence['seam'][0] < .009 and evidence['seam'][1] > .11:
        preferred = 'seam'
    elif 'neck' in evidence:
        neck_error, neck_contrast = evidence['neck']
        base_error, _ = seam_evidence(original_edge)
        if base_error - neck_error > .0025 and neck_contrast > -.045:
            preferred = 'neck'
    return options, preferred


def isolate_part_crop(surface, original, bbox, profile, *, side, knob=False, preserve_backing=False, compact=False,
                      review=False):
    left, top, right, bottom = _mask_box(surface, bbox, margin=.08)
    if right - left < 3 or bottom - top < 3:
        raise ValueError('部件框内没有足够的独立前景')
    rows, columns = np.ogrid[top:bottom, left:right]
    h, w = surface.mask.shape
    y = (1 - rows / (h - 1)) * DISPLAY_HEIGHT
    x = (columns / (w - 1) - .5) * surface.width
    boundary = np.interp(y, profile[:, 0], profile[:, 1])
    heading = side * (x - boundary)
    keep = y >= profile[0, 0] - .18 if knob else heading >= -.45
    foreground = surface.mask[top:bottom, left:right]
    mask = foreground & keep
    photo = _photo_crop(surface, original, (left, top, right, bottom)).convert('RGBA')
    alternatives, preferred = {}, 'base'
    if preserve_backing:
        field = Image.fromarray(np.uint8(foreground) * 255).resize(photo.size, Image.Resampling.BILINEAR)
        front_mask = np.asarray(field) > 128
        margin = .50 if compact else .70
        root = ((boundary[:, 0] - side * margin) / surface.width + .5) * (w - 1) - left
        root = np.interp(np.arange(photo.height) * (bottom - top) / photo.height,
                         np.arange(bottom - top), root) * photo.width / (right - left)
        mask = _ear_root_mask(photo, front_mask, root, side, compact=compact)
        if review:
            alternatives, preferred = _front_crop_options(photo, front_mask, mask, side)
    if np.count_nonzero(mask) < 25:
        raise ValueError('部件框内没有足够的独立前景')
    alpha = _smooth_matte(mask) if preserve_backing else Image.fromarray(mask).resize(photo.size, Image.Resampling.NEAREST)
    photo.putalpha(alpha)
    return PartCrop(photo, (left / w, top / h, right / w, bottom / h), alternatives, preferred,
                    front_mask if preserve_backing else None)


def _volume(mesh):
    mesh = trimesh.Trimesh(vertices=mesh.vertices.copy(), faces=mesh.faces.copy(), process=True)
    mesh.update_faces(mesh.unique_faces() & mesh.nondegenerate_faces())
    mesh.remove_unreferenced_vertices()
    if not mesh.is_watertight:
        trimesh.repair.fill_holes(mesh)
    mesh.fix_normals(multibody=True)
    if not mesh.is_volume:
        raise ValueError('布尔焊接需要闭合且方向一致的部件和宿主')
    return mesh


def _section_profile(host, surface, bbox, side):
    low, high = (1 - np.asarray([bbox[3], bbox[1]])) * DISPLAY_HEIGHT
    levels = np.linspace(max(.01, low), min(DISPLAY_HEIGHT - .01, high), 25)
    if len(np.unique(levels)) < 2:
        raise ValueError('部件高度区间超出器物')
    opposite, depth = [], []
    for y in levels:
        section = trimesh.intersections.mesh_plane(host, [0, 1, 0], [0, y, 0]).reshape(-1, 3)
        if len(section) < 8:
            opposite.append(np.nan)
            depth.append([np.nan, np.nan])
            continue
        x, _, z = section.T
        zlo, zhi = np.percentile(z, [1, 99])
        zmid = (zlo + zhi) / 2
        normal_wall = abs(z - zmid) >= .62 * (zhi - zlo) / 2
        near_front_back = x[normal_wall]
        center = np.median(near_front_back) if len(near_front_back) >= 6 else np.median(x)
        radius = (zhi - zlo) / 2
        # The opposite edge gives an upper bound; the front/back arcs give a
        # neck radius that is unaffected by attached material near mid-depth.
        opposite.append(center + side * min(radius * 1.08, max(.25, center * side - np.min(x * side))))
        depth.append([zmid, radius])
    wall = np.array(opposite)
    depth = np.array(depth)
    valid = np.isfinite(wall)
    if np.count_nonzero(valid) < 5:
        raise ValueError('无法核验坏件区间的宿主截面')
    wall = gaussian_filter1d(np.interp(levels, levels[valid], wall[valid]), 1.5)
    zmid = np.interp(levels, levels[valid], depth[valid, 0])
    # Inside edge of a documented hole bounds the cut from the body side.
    h, w = surface.mask.shape
    for rows, columns in _handle_holes(surface, photo_lip(surface)):
        px = (columns / (w - 1) - .5) * surface.width
        if np.median(px) * side <= 0:
            continue
        yy = (1 - rows / (h - 1)) * DISPLAY_HEIGHT
        for i, y in enumerate(levels):
            near = abs(yy - y) < .33
            if near.any():
                wall[i] = side * min(wall[i] * side, np.min(px[near] * side) - .10)
    return np.column_stack((levels, wall, zmid))


def shave_host_body(host, profile, side, *, knob=False):
    if knob:
        cutter = trimesh.creation.box(extents=[120, 60, 120],
                                      transform=trimesh.transformations.translation_matrix([0, profile[0, 0] + 30, 0]))
    else:
        levels, wall, _ = profile.T
        outer = side * (max(abs(host.bounds[:, 0])) + 2.)
        # Taper the shoulder and neck transitions at either end of the cut.
        pad = min(.6, .10 * np.ptp(levels))
        levels = np.r_[levels[0] - pad, levels, levels[-1] + pad]
        wall = np.r_[wall[0] + side * .6, wall, wall[-1] + side * .6]
        xy = np.column_stack((np.r_[wall, np.full(len(wall), outer)], np.r_[levels, levels[::-1]]))
        z = max(abs(host.bounds[:, 2])) + 1.
        vertices = np.vstack([np.column_stack((xy, np.full(len(xy), layer))) for layer in (-z, z)])
        n = len(xy)
        faces = []
        for i in range(len(levels) - 1):
            a, b, c, d = i, i + 1, n - 2 - i, n - 1 - i
            faces.extend([(a, b, c), (a, c, d), (a + n, c + n, b + n), (a + n, d + n, c + n)])
        for i in range(n):
            j = (i + 1) % n
            faces.extend([(i, i + n, j + n), (i, j + n, j)])
        cutter = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
        cutter.fix_normals()
    trimmed = trimesh.boolean.difference([host, cutter], engine='manifold')
    if not len(trimmed.faces) or not trimmed.is_volume:
        raise ValueError('旧件切除未形成可焊接的闭合器壁')
    # Removing an old ear may release small isolated islands of that ear.
    return max(trimmed.split(only_watertight=True), key=lambda mesh: mesh.volume)


def _trim_ear_sector(host, profile, side):
    """Restore the neck under an ear using the unaffected front/back arcs."""
    low, high = profile[[0, -1], 0]
    pad = min(.65, (high - low) * .12)
    levels = np.linspace(max(.01, low - pad), min(DISPLAY_HEIGHT - .01, high + pad), 91)
    depth_offsets = np.linspace(-.63, .63, 49)
    angles = np.radians(np.r_[np.arange(-53., -31., 2.), np.arange(33., 55., 2.)])
    rays = np.column_stack((np.cos(angles), np.sin(angles)))
    center_x = float(host.bounds.mean(axis=0)[0])

    def cross(a, b):
        return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]

    sections, wall_radius = [], []
    for y in levels:
        segments = trimesh.intersections.mesh_plane(host, [0, 1, 0], [0, y, 0])[:, :, [0, 2]]
        x, z = segments.reshape(-1, 2).T
        if len(x) < 8:
            raise ValueError('耳根区间缺少完整颈壁')
        middle = (z.min() + z.max()) / 2
        radius = (z.max() - z.min()) / 2
        local = (segments - [center_x, middle]) * [side, 1]
        start, end = local.transpose(1, 0, 2)
        edge = end - start
        with np.errstate(divide='ignore', invalid='ignore'):
            denominator = cross(rays[:, None], edge[None])
            radial = cross(start[None], edge[None]) / denominator
            along = cross(start[None], rays[:, None]) / denominator
        outer = np.max(np.where((along >= 0) & (along <= 1) & (radial > 0), radial, 0), axis=1)
        if np.count_nonzero(outer) < len(rays) * .8:
            raise ValueError('无法从耳根两侧估计颈壁')
        wall_radius.append(np.median(outer))
        zz = middle + radius * depth_offsets
        xs, zs = segments.transpose(2, 0, 1)
        with np.errstate(divide='ignore', invalid='ignore'):
            position = (zz[:, None] - zs[:, 0]) / (zs[:, 1] - zs[:, 0])
        boundary = side * (xs[:, 0] + np.where(np.isfinite(position), position, 0) * (xs[:, 1] - xs[:, 0]))
        envelope = np.max(np.where((position >= 0) & (position <= 1), boundary, -np.inf), axis=1)
        if not np.isfinite(envelope).all():
            raise ValueError('无法跟踪耳根附近的外壁')
        sections.append((zz, envelope, side * center_x, radius))
    zz, envelope, center, depths = zip(*sections)
    radius = gaussian_filter1d(wall_radius, 2.)
    z_offset = np.asarray(depths)[:, None] * depth_offsets
    neck = np.asarray(center)[:, None] + np.sqrt(np.maximum(radius[:, None] ** 2 - z_offset ** 2, 0))

    def ease(x):
        x = np.clip(x, 0, 1)
        return x * x * (3 - 2 * x)

    taper = (1 - ease((np.abs(depth_offsets) - .36) / .27))[None, :]
    taper = taper * ease((levels - levels[0]) / pad)[:, None] * ease((levels[-1] - levels) / pad)[:, None]
    envelope = np.asarray(envelope)
    x = envelope - np.maximum(envelope - neck + .065, 0) * taper + .012
    yz = np.stack(np.broadcast_arrays(levels[:, None], np.asarray(zz)), axis=-1)
    body = _cut_envelope(host, side, x, yz)
    mounted_wall = neck[:, len(depth_offsets) // 2] - .065
    return body, np.column_stack((levels, side * mounted_wall, np.asarray(zz)[:, len(depth_offsets) // 2]))


def _cut_envelope(host, side, x, yz):
    """Cut to a sampled exterior envelope, retaining the principal closed shell."""
    inside = np.column_stack((side * x.ravel(), yz.reshape(-1, 2)))
    outside = inside.copy()
    outside[:, 0] = side * (max(abs(host.bounds[:, 0])) + 1.)
    rows, columns = x.shape
    count = len(inside)
    faces = []
    for row in range(rows - 1):
        for col in range(columns - 1):
            a = row * columns + col
            b, c, d = a + 1, a + columns + 1, a + columns
            faces.extend(((a, b, c), (a, c, d), (a + count, c + count, b + count), (a + count, d + count, c + count)))
    rim = [*range(columns), *range(2 * columns - 1, count, columns),
           *range(count - 2, count - columns - 1, -1), *range(count - 2 * columns, 0, -columns)]
    for a, b in zip(rim, rim[1:] + rim[:1]):
        faces.extend(((b, a, a + count), (b, a + count, b + count)))
    cutter = trimesh.Trimesh(vertices=np.vstack((inside, outside)), faces=faces, process=False)
    cutter.fix_normals()
    trimmed = trimesh.boolean.difference([host, cutter], engine='manifold')
    if not trimmed.is_volume:
        raise ValueError('局部切除未形成闭合颈壁')
    return max(trimmed.split(only_watertight=True), key=lambda mesh: mesh.volume)


def _registrations(mesh, mask, *, multiview=False):
    centered = mesh.vertices - mesh.vertices.mean(axis=0)
    _, axes = np.linalg.eigh(centered.T @ centered)
    # A thin attachment usually lies in its principal plane. Also try the
    # generator's front plane, which preserves full-bodied handles and knobs.
    principal = axes[:, [2, 1, 0]]
    if abs(principal[1, 0]) > abs(principal[1, 1]):
        principal = principal[:, [1, 0, 2]]
    for basis in (np.eye(3),) if multiview else (np.eye(3), principal):
        for flip in (1,) if multiview else (1, -1):
            frame = basis * [flip, np.sign(basis[1, 1]) or 1., 1.]
            if np.linalg.det(frame) < 0:
                frame[:, 2] *= -1
            vertices = centered @ frame
            extent = np.ptp(vertices, axis=0)
            if min(extent) < 1e-5:
                continue
            candidate = trimesh.Trimesh(vertices=vertices, faces=mesh.faces, process=False)
            size = len(mask)
            camera = Orthographic('front', candidate.bounds.mean(axis=0), .87 * size / max(extent[:2]), size)
            depth, *_ = rasterize([candidate], camera)
            yield candidate, camera, np.isfinite(depth)


def _align_part(mesh, crop, surface, profile, *, knob=False, multiview=False):
    size = 144
    target = np.asarray(crop.photo.getchannel('A').resize((size, size), Image.Resampling.NEAREST)) > 128
    ty, tx = np.nonzero(target)
    if len(tx) < 10:
        raise ValueError('局部照片不足以进行部件配准')
    target_center = np.array([(tx.min() + tx.max()) / 2, (ty.min() + ty.max()) / 2])
    left, top, right, bottom = crop.bounds
    h, w = surface.mask.shape
    target_holes = np.zeros_like(target)
    for y, x in _handle_holes(surface, photo_lip(surface)) if not knob else ():
        cx = np.floor((x / w - left) * size / (right - left)).astype(int)
        cy = np.floor((y / h - top) * size / (bottom - top)).astype(int)
        valid = (cx >= 0) & (cx < size) & (cy >= 0) & (cy < size)
        target_holes[cy[valid], cx[valid]] = True
    if target_holes.any():
        target_holes = cv2.morphologyEx(target_holes.astype('uint8'), cv2.MORPH_CLOSE, np.ones((3, 3), 'uint8')) > 0
        hy, hx = np.nonzero(target_holes)
        hole_center = np.array([hx.mean(), hy.mean()])
    best = None
    for part, camera, silhouette in _registrations(mesh, target, multiview=multiview):
        sy, sx = np.nonzero(silhouette)
        if len(sx) < 10:
            continue
        source_center = np.array([(sx.min() + sx.max()) / 2, (sy.min() + sy.max()) / 2])
        base_scale = np.array([np.ptp(tx) / max(np.ptp(sx), 1), np.ptp(ty) / max(np.ptp(sy), 1)])
        source_holes = np.uint8(binary_fill_holes(silhouette) & ~silhouette)
        if multiview and target_holes.any() and not source_holes.any():
            continue
        outer = silhouette.astype('uint8')
        hole_seeds = []
        if target_holes.any() and source_holes.any():
            sy, sx = np.nonzero(source_holes)
            hole_seeds = [(hole_center, np.array([sx.mean(), sy.mean()]))]
        for angle in (-9., 0., 9.):
            rotation = cv2.getRotationMatrix2D((0., 0.), angle, 1.)[:, :2]
            for xs, ys in ((1., 1.), (.90, 1.), (1.10, 1.), (1., .90), (1., 1.10), (1.08, 1.08)):
                matrix = rotation @ np.diag(base_scale * [xs, ys])
                for center, seed in [(target_center, source_center), *hole_seeds]:
                    for dx, dy in ((0, 0), (-3, 0), (3, 0), (0, -3), (0, 3)):
                        offset = center + [dx, dy] - matrix @ seed
                        affine = np.column_stack((matrix, offset))
                        warped = cv2.warpAffine(outer, affine, (size, size), flags=cv2.INTER_NEAREST) > 0
                        iou = np.count_nonzero(target & warped) / max(1, np.count_nonzero(target | warped))
                        score = iou
                        if hole_seeds:
                            opening = cv2.warpAffine(source_holes, affine, (size, size), flags=cv2.INTER_NEAREST) > 0
                            overlap = np.count_nonzero(opening & target_holes)
                            if multiview and overlap < .40 * np.count_nonzero(target_holes):
                                continue
                            score += (.55 * overlap / np.count_nonzero(opening | target_holes)
                                      + .10 * overlap / np.count_nonzero(target_holes))
                        if iou >= .34 and (best is None or score > best[0]):
                            best = score, iou, part, camera, matrix, offset
    if best is None:
        raise ValueError('重造部件与实拍轮廓或耳孔配准不足')
    _, iou, aligned, camera, matrix, offset = best
    screen = camera.project(aligned.vertices)[:, :2] - .5
    pixels = (screen @ matrix.T + offset + .5) / size
    vertices = aligned.vertices.copy()
    vertices[:, 0] = (left + pixels[:, 0] * (right - left) - .5) * surface.width
    vertices[:, 1] = (1 - top - pixels[:, 1] * (bottom - top)) * DISPLAY_HEIGHT
    scale = np.sqrt((np.ptp(vertices[:, 0]) / aligned.extents[0]) * (np.ptp(vertices[:, 1]) / aligned.extents[1]))
    vertices[:, 2] = (vertices[:, 2] - aligned.bounds.mean(axis=0)[2]) * scale
    vertices[:, 2] += np.interp(vertices[:, 1], profile[:, 0], profile[:, 2])
    aligned.vertices = vertices
    return aligned, iou


def align_and_mirror_part(mesh, crops, surface, profiles, *, knob=False):
    parts, scores = [], []
    for index, (crop, profile) in enumerate(zip(crops, profiles)):
        source = mesh.copy()
        if index:
            source.apply_transform(np.diag([-1., 1., 1., 1.]))
        part, score = _align_part(source, crop, surface, profile, knob=knob)
        parts.append(part)
        scores.append(score)
    return parts, min(scores)


def weld_part_to_body(body, parts, profiles, sides, *, knob=False, fitted_roots=False):
    for part, profile, side in zip(parts, profiles, sides):
        if knob:
            height = part.vertices[:, 1] - profile[0, 0]
            part.vertices[:, 1] -= .28 * np.clip((.35 - height) / .35, 0., 1.) ** 2
        elif not fitted_roots:
            boundary = np.interp(part.vertices[:, 1], profile[:, 0], profile[:, 1])
            distance = side * (part.vertices[:, 0] - boundary)
            part.vertices[:, 0] -= side * .28 * np.clip((.30 - distance) / .27, 0., 1.) ** 2
            # Keep mirrored and asymmetric repairs centered on the host depth.
            z = np.interp(part.vertices[:, 1], profile[:, 0], profile[:, 2])
            part.vertices[:, 2] += z - np.median(z)
    result = trimesh.boolean.union([body, *parts], engine='manifold')
    if not len(result.faces) or not result.is_volume or result.body_count != 1:
        raise ValueError('局部部件未与器身形成单个闭合网格')
    vertices = result.vertices.copy()
    smoothed = vertices.copy()
    neighbors_by_vertex = result.vertex_neighbors
    x, y, _ = vertices.T
    for profile, side in zip(profiles, sides):
        height, wall, _ = profile.T
        near = (abs(y - height[0]) < .16 if knob else
                (y >= height[0]) & (y <= height[-1]) & (abs(x - np.interp(y, height, wall)) < .16))
        for index in np.flatnonzero(near):
            neighbors = neighbors_by_vertex[index]
            if neighbors:
                delta = vertices[neighbors].mean(axis=0) - vertices[index]
                smoothed[index] += .15 * delta * min(1., .12 / max(np.linalg.norm(delta), 1e-8))
    result.vertices = smoothed
    return result


def part_mask(mesh, zones):
    """Return one face mask per repaired photo, including after GLB reload."""
    x, y, _ = mesh.triangles_center.T
    output = []
    for zone in zones:
        low, high = zone['profile'][0][0], zone['profile'][-1][0]
        if zone.get('knob'):
            output.append(y >= low - .12)
            continue
        height, wall, _ = np.asarray(zone['profile']).T
        boundary = np.interp(y, height, wall)
        output.append((y >= low - .6) & (y <= high + .6) & (zone['side'] * (x - boundary) >= -.18))
    return output


def _relief_outline(pixels, foreground):
    """Trace two sustained interior edges without assuming an enamel colour."""
    h, w = foreground.shape
    if h < 24 or w < 16:
        return None
    # Bound the seam search even for a full-resolution photograph.
    if w > 180:
        shape = (180, max(24, round(180 * h / w)))
        small = cv2.resize(pixels, shape, interpolation=cv2.INTER_AREA)
        mask = _relief_outline(small, small[..., 3] > 128)
        if mask is None:
            return None
        return (cv2.resize(np.uint8(mask), (w, h), interpolation=cv2.INTER_NEAREST) > 0) & foreground
    lab = cv2.cvtColor(pixels[..., :3], cv2.COLOR_RGB2LAB).astype(float)
    lab = gaussian_filter(lab, (max(.8, h * .008), .85, 0))
    delta = np.linalg.norm(lab[:, 2:] - lab[:, :-2], axis=-1)
    inside = cv2.erode(np.uint8(foreground), np.ones((3, 5), np.uint8)) > 0
    edges = np.pad(delta, ((0, 0), (1, 1))) * inside
    threshold = max(6., np.quantile(edges, .70) * 2)
    paths = []
    for a, b in ((.06, .48), (.52, .94)):
        cols = np.arange(round(a * w), round(b * w))
        merit = np.minimum(edges[:, cols] / threshold, 3.)
        paths.append(cols[_continuous_seam(merit, .07)])
    left, right = paths
    rows = np.arange(h)
    strong = ((edges[rows, left] >= threshold) & (edges[rows, right] >= threshold)
              & (right - left < .73 * w) & (right - left > .06 * w))
    if strong.sum() < .42 * h:
        return None
    runs = np.split(rows[strong], np.flatnonzero(np.diff(rows[strong]) > max(4, .08 * h)) + 1)
    run = max(runs, key=len)
    if len(run) < .40 * h or np.ptp(run) < .48 * h:
        return None
    left, right = [gaussian_filter1d(np.interp(rows, run, edge[run]), max(1., h * .008)) for edge in paths]
    cols = np.arange(w)
    outline = foreground & (cols >= left[:, None]) & (cols <= right[:, None])
    outline[:run[0]] = False
    outline[run[-1] + 1:] = False
    if not _single_outline(outline):
        return None
    return outline


def _side_photo(data, bbox):
    image = open_reference(data)
    alpha = image.getchannel('A').point(lambda value: 255 if value > 128 else 0).getbbox()
    if alpha is None:
        return None
    image = image.crop(alpha)
    pad = .10 * (bbox[3] - bbox[1])
    top = round(max(0., bbox[1] - pad) * image.height)
    bottom = round(min(1., bbox[3] + pad) * image.height)
    crop = image.crop((round(.34 * image.width), top, round(.66 * image.width), bottom))
    if crop.width < 12 or crop.height < 12:
        return None
    pixels = np.asarray(crop)
    foreground = pixels[..., 3] > 128
    warm = (_gilt_signal(pixels[..., :3], exclude_red=True) >= .28) & foreground
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    gold = cv2.morphologyEx(np.uint8(warm), cv2.MORPH_OPEN, kernel)
    size = max(3, round(crop.height * .012) | 1)
    gold = cv2.morphologyEx(gold, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size)))
    count, regions, stats, centers = cv2.connectedComponentsWithStats(gold, connectivity=8)
    matches = [i for i in range(1, count) if stats[i, cv2.CC_STAT_HEIGHT] >= .50 * crop.height
               and stats[i, cv2.CC_STAT_WIDTH] < .90 * crop.width
               and abs(centers[i, 0] / crop.width - .5) <= .18]
    if not matches:
        outline = _relief_outline(pixels, foreground)
        return (crop, outline) if outline is not None else None
    best = max(matches, key=lambda i: stats[i, cv2.CC_STAT_AREA])
    mask = regions == best
    mask |= (cv2.dilate(np.uint8(mask), kernel, iterations=2) > 0) & warm
    populated = np.flatnonzero(np.count_nonzero(mask, axis=1) >= 2)
    if len(populated) < .5 * crop.height:
        return None
    # Follow the long, centered attachment, bridging its internal highlights.
    # Sustained caps can be wider than the shaft, but nearby painted flecks
    # should not enlarge either edge of the side silhouette.
    first, last = populated[[0, -1]]
    edges = np.array([np.flatnonzero(mask[row])[[0, -1]] for row in populated])
    rows = np.arange(first, last + 1)
    progress = (rows - first) / max(last - first, 1)
    window = max(3, round(crop.height * .037) | 1)
    left, right = [median_filter(np.interp(rows, populated, values), size=window) for values in edges.T]
    stem = (progress > .35) & (progress < .80)
    center = np.median((left[stem] + right[stem]) / 2)
    stem_width = np.median(right[stem] - left[stem]) + 1
    span = stem_width * (.62 + .25 * np.clip((.30 - progress) / .13, 0, 1))
    sigma = max(.8, crop.height * .007)
    left = gaussian_filter1d(np.maximum(left, center - span), sigma)
    right = gaussian_filter1d(np.minimum(right, center + span), sigma)
    cols = np.arange(crop.width)
    outline = np.zeros_like(mask)
    outline[rows] = (cols >= left[:, None]) & (cols <= right[:, None])
    outline &= foreground
    if not outline.any():
        return None
    return crop, outline


def _ear_png(photo):
    return encode_image(_frame(photo, size=1024, transparent=True), 'PNG')


def _side_crop(data, bbox):
    result = _side_photo(data, bbox)
    return _ear_png(_with_matte(*result)) if result else None


def _side_crop_options(photo, outline):
    rows = np.flatnonzero(outline.any(axis=1))
    if len(rows) < 24:
        return {}, 'base'
    left = outline[rows].argmax(axis=1)
    right = photo.width - 1 - outline[rows, ::-1].argmax(axis=1)
    width = (right - left).astype(float)
    # Trim a short flare at the lower sides of the crown. Keeping the top of
    # the crown outside this band preserves its intentional outward scrolls.
    progress = (rows - rows[0]) / (rows[-1] - rows[0])
    cap = (progress >= .17) & (progress <= .25)
    short = grey_opening(width, size=max(3, round(len(rows) * .075) | 1))
    strength = np.max(np.where(cap, width - short, 0)) / max(1., width.max())
    if strength < .075:
        return {}, 'base'
    filtered = grey_opening(width, size=max(3, round(len(rows) * .11) | 1))
    excess = np.maximum(0, (width - filtered) / 2 - max(1., photo.height * .004))
    shift = gaussian_filter1d(excess * cap, max(.8, photo.height * .004))
    trimmed = outline.copy()
    cols = np.arange(photo.width)
    trimmed[rows] &= (cols >= (left + shift)[:, None]) & (cols <= (right - shift)[:, None])
    if not np.any(shift >= 1.) or not _same_attachment(outline, trimmed):
        return {}, 'base'
    return {'crown': _with_matte(photo, trimmed)}, 'crown' if strength >= .10 else 'base'


def _two_view_ear_hull(front, side_photo, angle):
    """Recover a connected, beveled part when neural generation loses the opening."""
    from skimage.measure import marching_cubes

    height, border = 176, 4

    def silhouette(image):
        alpha = image.getchannel('A')
        alpha = alpha.crop(alpha.point(lambda x: 255 if x > 128 else 0).getbbox())
        width = max(4, min(height, round(alpha.width * height / alpha.height)))
        return np.pad(np.asarray(alpha.resize((width, height), Image.Resampling.BILINEAR)) > 128, border)

    face = silhouette(front)
    side = silhouette(side_photo)
    if angle == 'right':
        side = side[:, ::-1]

    def distance(mask):
        return distance_transform_edt(mask) - distance_transform_edt(~mask)

    field = np.minimum(distance(face)[:, :, None], distance(side)[:, None, :])
    coordinates, triangles, *_ = marching_cubes(gaussian_filter(field, .9), 0.)
    vertices = coordinates[:, [1, 0, 2]] * [1., -1., 1.]
    pieces = trimesh.Trimesh(vertices=vertices, faces=triangles, process=True).split(only_watertight=True)
    if not len(pieces):
        raise ValueError('两视角轮廓未形成闭合瓶耳')
    return _volume(max(pieces, key=lambda piece: len(piece.faces)))


def _guided_boundary(options, preferred, decision, foreground, edges):
    """Turn band instructions into smooth cuts in the original photograph."""
    choice = decision.get('choice') if isinstance(decision, dict) else decision
    if not isinstance(choice, str) or choice not in options:
        choice = preferred
    photo = options[choice]
    log = dict(choice=choice, status='local' if decision is None else 'selected', moves=[])
    if foreground is None or not isinstance(decision, dict) or not isinstance(decision.get('moves'), list):
        return photo, log
    initial = np.asarray(photo.getchannel('A')) > 128
    bounds = [pic.getchannel('A').point(lambda a: 255 if a > 128 else 0).getbbox() for pic in options.values()]
    bounds = [box for box in bounds if box]
    if not initial.any():
        return photo, log
    top = max(0, min(box[1] for box in bounds) - 14)
    bottom = min(photo.height, max(box[3] for box in bounds) + 14)
    scale = (bottom - top) / 100
    shifts = {edge: np.zeros(10) for edge in edges}
    for move in decision['moves'][:20]:
        if not isinstance(move, dict):
            continue
        band, edge, delta, reason = (move.get(k) for k in ('band', 'edge', 'delta', 'reason'))
        if (type(band) is not int or not 0 <= band < 10 or edge not in edges or
                type(delta) is not int or not 0 < abs(delta) <= 4 or not isinstance(reason, str)
                or not reason.strip() or shifts[edge][band]):
            continue
        shifts[edge][band] = delta
        log['moves'].append(dict(band=band, edge=edge, delta=delta, reason=reason[:100]))
    if not log['moves']:
        return photo, log
    mask = initial.copy()
    rows = np.flatnonzero(initial.any(axis=1))
    # Include missing rows inside the mounting strip, never outside the photographed body.
    ys = np.arange(rows[0], rows[-1] + 1)
    positions = (ys - top + .5) / (scale * 10) - .5
    lab = cv2.cvtColor(np.asarray(photo.convert('RGB')), cv2.COLOR_RGB2LAB).astype(float)
    gradient = np.linalg.norm(np.gradient(gaussian_filter(lab, (.9, .9, 0)), axis=1), axis=2)
    holes = binary_fill_holes(initial) & ~initial
    for edge, amounts in shifts.items():
        if not amounts.any():
            continue
        sign = 1 if edge == 'right' else -1
        boundary = photo.width - 1 - initial[rows, ::-1].argmax(1) if sign == 1 else initial[rows].argmax(1)
        start = np.interp(ys, rows, boundary)
        displacement = np.interp(positions, np.arange(10), amounts) * scale
        target = start + sign * displacement
        radius = max(1, round(scale * .65))
        offsets = np.arange(-radius, radius + 1)
        candidates = np.clip(np.rint(target[:, None]).astype(int) + offsets, 0, photo.width - 1)
        score = gradient[ys[:, None], candidates] - 6 * (offsets / radius) ** 2
        snapped = candidates[np.arange(len(ys)), _continuous_seam(score, 1.)]
        amount = np.clip((snapped - start) * sign, np.minimum(0, displacement), np.maximum(0, displacement))
        stop = np.rint(start + sign * amount)
        columns = np.arange(photo.width)
        band = (columns - start[:, None]) * sign
        inside = (columns - stop[:, None]) * sign <= 0
        mask[ys] |= inside & (band >= 0) & (amount[:, None] > 0) & foreground[ys] & ~holes[ys]
        mask[ys] &= inside | (amount[:, None] >= 0)
    if np.array_equal(initial, mask):
        log['status'] = 'unchanged'
        return photo, log
    adjusted = _with_matte(photo, mask)
    actual = np.asarray(adjusted.getchannel('A')) > 128
    if not _same_attachment(initial, actual) or np.any(actual & ~foreground & ~initial):
        log['status'] = 'rejected'
        return photo, log
    log.update(status='adjusted', changedPixels=int(np.count_nonzero(initial ^ actual)))
    return adjusted, log


def _refine_mount(photo, foreground, side):
    """Fit a smooth subpixel join only where the photo supports a continuous seam."""
    if foreground is None:
        return photo
    direction = -side
    rgb = np.asarray(photo.convert('RGB'))[:, ::direction]
    alpha = np.asarray(photo.getchannel('A'))[:, ::direction]
    mask = alpha > 128
    rows = np.flatnonzero(mask.any(1))
    n, w = len(rows), photo.width
    if w < 8 or n < 48 or np.any(np.diff(rows) != 1):
        return photo
    edge = w - 1 - mask[rows, ::-1].argmax(1)
    radius = max(3, round(n * .032))
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(float)
    lab = gaussian_filter(lab, (n * .012, max(.8, n * .004), 0))
    xs = np.clip(edge[:, None] + np.arange(-radius, radius+1), 1, w-2)
    y = rows[:, None]
    offset = max(2, round(n * .01))
    delta = lab[y, (xs+offset).clip(0,w-1)] - lab[y, (xs-offset).clip(0,w-1)]
    # Use the dominant colour change across this mount. Under glaze
    # reflections brightness alone may peak on the neighbouring shadow.
    delta[...,0] *= .35
    axis = np.median(delta.mean(1), axis=0)
    if np.linalg.norm(axis) < 3:
        return photo
    gradient = delta @ (axis / np.linalg.norm(axis))
    merit = gradient / np.maximum(gradient.max(1, keepdims=True), 12) - .27 * ((xs-edge[:,None])/radius)**2
    ix = merit.argmax(1)
    ridge = xs[np.arange(n), ix]
    evidence = merit.max(1)
    valid = (evidence > .38) & (np.arange(n) >= n*.06) & (np.arange(n) < .94*n)
    if valid.sum() < .42*n:
        return photo
    pos = np.linspace(-1, 1, n)
    weights = valid.astype(float)
    # Robust quadratic fit suppresses short excursions into neck decoration.
    for _ in range(4):
        fit = np.polyval(np.polyfit(pos, ridge, 2, w=weights), pos)
        weights = valid / np.maximum(1, abs(fit-ridge)/max(1., n*.007))
    if np.mean(abs(fit[valid]-ridge[valid]) < n*.015) < .50:
        return photo
    fade = np.minimum(1., (1-abs(pos)) * 12)
    # Leave a small backing for the weld and taper shifts at both tips.
    join = edge + np.clip(fit+offset*.65-edge, -radius*.65, radius*.65) * fade
    columns = np.arange(w)
    coverage = np.clip(join[:, None] + 1 - columns, 0, 1)
    region = (columns >= (edge[:, None]-radius)) & foreground[:, ::direction][rows]
    # Never expand across an existing opening or alter the free edge.
    outer = mask[rows].argmax(1)
    region &= (columns > outer[:, None] + 1) & (mask[rows] | (columns > edge[:, None]))
    region &= (edge - outer > radius)[:, None]
    changed = alpha.copy()
    changed[rows] = np.where(region, np.rint(255 * coverage), alpha[rows])
    final = changed > 128
    if not _same_attachment(mask, final) or np.count_nonzero(mask ^ final) > .09 * mask.sum():
        return photo
    result = photo.copy()
    result.putalpha(Image.fromarray(changed[:, ::direction]))
    return result


def _ear_inputs(crops, boxes, sides, views, reviewer):
    side_inputs = []
    side_photos = {}
    side_defaults = {}
    side_masks = {}
    cases = {}
    for direction, box, front in zip(sides, boxes, crops):
        angle = 'right' if direction > 0 else 'left'
        reference = (views or {}).get(angle)
        if reviewer is None:
            crop = _side_crop(reference, box) if reference else None
            if not crop:
                raise ValueError(f'{angle} 视角无法分离完整瓶耳，需要可用的对应侧面参考')
            side_inputs.append({angle: crop})
            continue
        result = _side_photo(reference, box) if reference else None
        if result is None:
            raise ValueError(f'{angle} 视角无法分离完整瓶耳，需要可用的对应侧面参考')
        side_options, side_default = _side_crop_options(*result)
        side_photos[angle] = {'base': _with_matte(*result), **side_options}
        side_defaults[angle] = side_default
        side_masks[angle] = np.asarray(result[0].getchannel('A')) > 128
        options = {'base': front.photo, **front.alternatives}
        cases[f'{angle}-front'] = {front.preferred: options[front.preferred], **options}
        cases[f'{angle}-side'] = {side_default: side_photos[angle][side_default], **side_photos[angle]}
    if reviewer is None:
        return crops, side_inputs
    choices = reviewer(cases) if cases else {}
    chosen = []
    for direction, front in zip(sides, crops):
        angle = 'right' if direction > 0 else 'left'
        front_key, side_key = f'{angle}-front', f'{angle}-side'
        front_photo, front_log = _guided_boundary(cases[front_key], front.preferred, choices.get(front_key),
                                                 front.foreground, ('right' if direction < 0 else 'left',))
        side_photo, side_log = _guided_boundary(cases[side_key], side_defaults[angle], choices.get(side_key),
                                               side_masks[angle], ('left', 'right'))
        chosen.append(PartCrop(front_photo, front.bounds, foreground=front.foreground,
                               guidance=dict(front=front_log, side=side_log)))
        side_inputs.append({angle: _ear_png(side_photo)})
    return chosen, side_inputs


def _ear_attempts(crop, direction, compact, already_compact):
    # A smoother seam can shrink the opening. Keep the original as a contender.
    if already_compact:
        yield crop, 'compact_two_view'
        return
    yield crop, 'independent_two_view'
    refined = _refine_mount(crop.photo, crop.foreground, direction)
    if refined is not crop.photo:
        yield replace(crop, photo=refined), 'refined_mount_two_view'
    if compact is not None:
        alternate = compact()
        if _single_outline(np.asarray(alternate.photo.getchannel('A')) > 128):
            yield alternate, 'compact_two_view'


def _rebuild_ears(host, surface, crops, profiles, boxes, sides, views, *, alternate_crop=None, reviewer=None,
                  judge=None, publish=None):
    from .ear_selection import EarCandidate, select_ear
    crops, side_inputs = _ear_inputs(crops, boxes, sides, views, reviewer)
    checked = [_check_ear_crop(crop, (lambda i=i: alternate_crop(i)) if alternate_crop else None)
               for i, crop in enumerate(crops)]
    body = host
    mount_profiles = []
    for profile, direction in zip(profiles, sides):
        body, wall = _trim_ear_sector(body, profile, direction)
        mount_profiles.append(wall)
    parts, scores, methods, selected = [], [], [], []
    holes = _handle_holes(surface, photo_lip(surface))
    h, w = surface.mask.shape
    for index, (crop, side_input, wall, direction) in enumerate(zip(checked, side_inputs, mount_profiles, sides)):
        left, top, right, bottom = crop.bounds
        expected = sum(left <= np.mean(x) / w <= right and top <= np.mean(y) / h <= bottom for y, x in holes)
        already_compact = crop is not crops[index]
        compact = (lambda i=index: alternate_crop(i)) if alternate_crop else None
        candidates, rejected, seen = [], [], set()
        angle, side_png = next(iter(side_input.items()))
        attempts = _ear_attempts(crop, direction, compact, already_compact)
        labels = {'independent_two_view': 'A', 'refined_mount_two_view': 'B', 'compact_two_view': 'C'}
        for candidate_crop, method in attempts:
            label = labels[method]
            front = _ear_png(candidate_crop.photo)
            if front in seen:
                rejected.append(dict(id=label, method=method, reason='输入相同，跳过重复生成'))
                continue
            seen.add(front)
            try:
                shape = _volume(reconstruct_part(front, TURBO_ENGINE, views=side_input))
                main = max(shape.split(only_watertight=True), key=lambda piece: len(piece.faces))
                if len(main.faces) < .98 * len(shape.faces):
                    raise ValueError('局部出模产生了分离的主要部件')
                if expected and main.euler_number != 2 - 2 * expected:
                    raise ValueError('局部出模的贯通结构与照片耳孔数量不符')
                part, score = _align_part(main, candidate_crop, surface, wall, multiview=True)
                if score < .55:
                    raise ValueError('两视角瓶耳与原照外轮廓配准不足')
                candidates.append(EarCandidate(label, method, candidate_crop, part, score))
                if judge is None:
                    break
            except ValueError as exc:
                rejected.append(dict(id=label, method=method, reason=str(exc)[:160]))
                continue
        selection = None
        if candidates and judge is not None:
            chosen, selection = select_ear(candidates, crop, surface, angle, side_png, judge, rejected, publish)
            candidate_crop, method, part, score = chosen.crop, chosen.method, chosen.mesh, chosen.alignment
        elif not candidates:
            candidate_crop = crop
            shape = _two_view_ear_hull(crop.photo, open_reference(side_png), angle)
            part, score = _align_part(shape, crop, surface, wall, multiview=True)
            if score < .55 or (expected and shape.euler_number != 2 - 2 * expected):
                raise ValueError('两视角轮廓约束后的瓶耳仍无法准确配准')
            method = 'two_view_silhouette'
            selection = dict(selected='hull', source='geometry', candidates=[], rejected=rejected,
                             reason='生成候选未通过，使用双视角轮廓重建')
        vertices = part.vertices.copy()
        x, y, _ = vertices.T
        rows = np.linspace(y.min(), y.max(), 65)
        width = max(.12, (rows[1] - rows[0]) * 2.5)
        backing = [np.percentile(x[np.abs(y - level) <= width] * direction, 7) for level in rows]
        old_root = np.interp(y, rows, gaussian_filter1d(backing, 1.5))
        neck = np.interp(y, wall[:, 0], wall[:, 1]) * direction
        vertices[:, 0] += direction * (neck - old_root - .29)
        part.vertices = vertices
        parts.append(part)
        scores.append(score)
        methods.append(method)
        if method == 'compact_two_view' and crops[index].guidance:
            candidate_crop = replace(candidate_crop, guidance={**crops[index].guidance, 'frontFallback': 'compact'})
        if selection:
            candidate_crop = replace(candidate_crop, guidance={**candidate_crop.guidance, 'selection': selection})
        selected.append(candidate_crop)
    welded = weld_part_to_body(body, parts, mount_profiles, sides, fitted_roots=True)
    return welded, mount_profiles, min(scores), methods, selected


def repair_part(host, surface, original, *, part_type, bbox, mirror, engine, views=None, reviewer=None,
                judge=None, publish=None):
    """Return the welded mesh, per-face masks and registered source crops."""
    knob = part_type == 'lid_knob'
    if mirror and part_type != 'pair_ears':
        raise ValueError('只有对称双耳支持镜像安装')
    side = 1 if (bbox[0] + bbox[2]) / 2 > .5 else -1
    if not knob and (bbox[0] < .35 and bbox[2] > .65):
        raise ValueError('部件框须聚焦一侧，避开器物主体')
    if knob and bbox[3] > .24:
        raise ValueError('盖钮框只允许覆盖器物的顶部')
    host = _volume(host)
    boxes = [bbox, (1 - bbox[2], bbox[1], 1 - bbox[0], bbox[3])] if mirror else [bbox]
    sides = [side, -side] if mirror else [side]
    profiles = [np.array([[(1 - bbox[3]) * DISPLAY_HEIGHT, 0., host.bounds.mean(axis=0)[2]],
                          [(1 - bbox[1]) * DISPLAY_HEIGHT, 0., host.bounds.mean(axis=0)[2]]])] if knob else [
        _section_profile(host, surface, box, direction) for box, direction in zip(boxes, sides)
    ]
    independent = part_type == 'pair_ears' and engine == TURBO_ENGINE
    crops = [isolate_part_crop(surface, original, box, profile, side=direction, knob=knob,
                               preserve_backing=independent, review=independent and reviewer is not None)
             for box, profile, direction in zip(boxes, profiles, sides)]
    if part_type == 'pair_ears' and not independent:
        for index, crop in enumerate(crops):
            # Re-cut the original pixels with seam tracing, never fill a gap.
            crops[index] = _check_ear_crop(crop, lambda i=index: isolate_part_crop(
                surface, original, boxes[i], profiles[i], side=sides[i], preserve_backing=True,
            ))
    if independent:
        def compact_crop(index):
            return isolate_part_crop(surface, original, boxes[index], profiles[index], side=sides[index],
                                     preserve_backing=True, compact=True)

        welded, profiles, iou, methods, crops = _rebuild_ears(
            host, surface, crops, profiles, boxes, sides, views, alternate_crop=compact_crop, reviewer=reviewer,
            judge=judge, publish=publish,
        )
    else:
        angle = 'right' if side > 0 else 'left'
        side_png = _side_crop(views[angle], bbox) if part_type == 'pair_ears' and views and angle in views else None
        source = encode_image(_frame(crops[0].photo, size=1024, transparent=True), 'PNG')
        built = _volume(reconstruct_part(source, engine, views={angle: side_png} if side_png else None))
        parts, iou = align_and_mirror_part(built, crops, surface, profiles, knob=knob)
        body = host
        for profile, direction in zip(profiles, sides):
            body = shave_host_body(body, profile, direction, knob=knob)
        welded = weld_part_to_body(body, parts, profiles, sides, knob=knob)
    zones = [dict(side=direction, knob=knob, profile=profile.tolist(), bbox=list(crop.bounds))
             for direction, profile, crop in zip(sides, profiles, crops)]
    if independent:
        for zone, method, selected in zip(zones, methods, crops):
            zone['shapeSource'] = method
            if selected.guidance:
                zone['cropGuidance'] = selected.guidance
    return welded, part_mask(welded, zones), zones, crops, iou
