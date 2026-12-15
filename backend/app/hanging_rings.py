"""Fit a pair of separate, round pendants to photographed pierced lugs.

The side photograph constrains both radii. The front projection supplies
the two suspension sites. Only the shoulder sector under each lug is cut.
"""
from dataclasses import dataclass

import cv2
import numpy as np
import trimesh
from scipy.ndimage import distance_transform_edt, gaussian_filter, gaussian_filter1d, map_coordinates
from scipy.optimize import differential_evolution
from scipy.spatial import cKDTree

from .config import DISPLAY_HEIGHT
from .image_purifier import open_reference
from .part_repair import _cut_envelope
from .structure import paired_holes
from .upload_handles import find_handle_holes
from .upload_topology import frontal_coverage, registered_handle_passages


def independent_rings(mesh):
    if mesh.body_count < 2:
        return 0
    sides = set()
    for part in mesh.split(only_watertight=False, repair=False):
        if (part.euler_number == 0 and part.is_volume and part.extents[1] > .05 * mesh.extents[1]
                and part.extents[1] < .5 * mesh.extents[1] and np.prod(part.bounds[:, 0]) > 0):
            sides.add(np.sign(part.bounds[0, 0]))
    return len(sides)


def split_textured(textured, parts):
    """Undo concatenation after baking, preserving UV seams and triangle order."""
    if sum(len(p.faces) for p in parts) != len(textured.faces):
        raise ValueError('贴图后分件面数不一致')
    scene = trimesh.Scene()
    start = 0
    for part in parts:
        end = start + len(part.faces)
        faces = textured.faces[start:end]
        ids, indices = np.unique(faces.reshape(-1), return_inverse=True)
        piece = trimesh.Trimesh(vertices=textured.vertices[ids], faces=indices.reshape(-1, 3), process=False)
        piece.visual = trimesh.visual.TextureVisuals(uv=textured.visual.uv[ids], material=textured.visual.material)
        name = ('vessel' if part.extents[1] > .5 * DISPLAY_HEIGHT else
                'ring_left' if part.bounds.mean(axis=0)[0] < 0 else 'ring_right')
        scene.add_geometry(piece, geom_name=name, node_name=name)
        start = end
    return scene


def _ease(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def _front_mask(body):
    h = 640
    w = round(h * body.extents[0] * 1.08 / DISPLAY_HEIGHT)
    return frontal_coverage(body, (h, w), DISPLAY_HEIGHT * w / h)


def _lug_locations(body, surface, holes):
    # Register against the actual mesh projection rather than assuming the
    # photo and model have exactly the same width or camera elevation.
    mask = _front_mask(body)
    h, w = mask.shape
    openings = find_handle_holes(mask, (w - 1) / 2)
    result = []
    for rows, cols in holes:
        x = (cols.mean() / (surface.mask.shape[1] - 1) - .5) * surface.width
        y = (1 - rows.mean() / (surface.mask.shape[0] - 1)) * DISPLAY_HEIGHT
        candidates = []
        for yy, xx in openings:
            cx = (xx.mean() / (w - 1) - .5) * DISPLAY_HEIGHT * w / h
            cy = (1 - yy.mean() / (h - 1)) * DISPLAY_HEIGHT
            if cx * x > 0 and abs(cx - x) < .07 * surface.width and abs(cy - y) < .05 * DISPLAY_HEIGHT:
                candidates.append((np.hypot(x - cx, y - cy), abs(cx), cy, np.sqrt(len(xx)) * DISPLAY_HEIGHT / h))
        if not candidates:
            raise ValueError('正面固定耳孔与网格未能配准')
        result.append(min(candidates)[1:])
    return result


@dataclass(frozen=True)
class RingProfile:
    outer: float
    inner: float

    @property
    def radius(self):
        return (self.outer + self.inner) / 2

    @property
    def tube(self):
        return (self.outer - self.inner) / 2

    @property
    def width_ratio(self):
        return self.tube / self.outer


def _measure_annulus(rgb, cx, cy, estimate):
    """Estimate the two edges on the exposed arc. Ignore the occluded crown."""
    lab = cv2.cvtColor(rgb.astype(np.float32) / 255., cv2.COLOR_RGB2LAB)
    sigma = max(.85, .02 * estimate)
    smooth = cv2.GaussianBlur(lab, (0, 0), sigma)
    gx = cv2.Sobel(smooth, cv2.CV_32F, 1, 0, scale=sigma / 8)
    gy = cv2.Sobel(smooth, cv2.CV_32F, 0, 1, scale=sigma / 8)
    angle = np.radians(np.arange(-50., 231., 2.))[:, None]
    cos, sin = np.cos(angle), np.sin(angle)

    def response(x, y, distances):
        u, v = np.float32(x + cos * distances), np.float32(y + sin * distances)
        dx = cv2.remap(gx, u, v, cv2.INTER_LINEAR)
        dy = cv2.remap(gy, u, v, cv2.INTER_LINEAR)
        # Limit the influence of specular spots and highly coloured decoration.
        return np.minimum(np.linalg.norm(dx * cos[..., None] + dy * sin[..., None], axis=2) / 6., 1.)

    def cost(p):
        x, y, r = p
        deviation = (.22 * np.hypot(x - cx, y - cy) + .35 * abs(r - estimate)) / estimate
        return deviation - response(x, y, r).mean()

    pad = estimate * .13
    fit = differential_evolution(cost, [(cx - pad, cx + pad), (cy - pad, cy + pad),
                                        (estimate - pad, estimate + pad)],
                                 seed=7, popsize=6, maxiter=24, polish=False)
    x, y, radius = fit.x
    fractions = np.arange(16, 123) / 100.
    edges = response(x, y, fractions * radius)
    # The inside edge should border a quieter opening. Penalize repeated
    # highlights within the glazed strand, then pool support over nearby radii.
    inside = edges - .325 * (np.roll(edges, 8, axis=1) + np.roll(edges, 13, axis=1))

    def boundary(values, low, high, threshold):
        band = (fractions >= low) & (fractions <= high)
        scores = gaussian_filter1d(values.mean(axis=0), 1.3)[band]
        if scores.max() < threshold:
            raise ValueError('无法同时辨认垂环内外缘，请提供对准单环、无遮挡的侧面照')
        weights = np.maximum(0., scores - .45 * scores.max()) ** 2
        position = np.average(fractions[band], weights=weights)
        support = edges[:, abs(fractions - position) <= .08].max(axis=1)
        if any((group > .35).mean() < .3 for group in np.array_split(support, 3)):
            raise ValueError('垂环的内外缘缺少多段连续实拍依据，保留原网格')
        return float(position * radius)

    outer = boundary(edges, .90, 1.10, .30)
    inner = boundary(inside, .34, .86, .16)
    return RingProfile(outer, inner)


def _ring_profile(side_photo, bbox, lugs):
    image = open_reference(side_photo)
    alpha = image.getchannel('A')
    bounds = alpha.point(lambda a: 255 if a > 128 else 0).getbbox()
    if not bounds:
        raise ValueError('侧面实拍无有效前景')
    left, top, right, bottom = bbox
    aspect = (bounds[2] - bounds[0]) / (bounds[3] - bounds[1])
    width = (right - left) * aspect
    height = bottom - top
    hole_level = 1 - np.mean([lug[1] for lug in lugs]) / DISPLAY_HEIGHT
    # The director identifies the near pendant, not its exact diameter.
    # Snap to a circular edge only if it overlaps the proposed part and
    # starts near the independently measured suspension height.
    if not .06 < height < .48 or not .35 < width / height < 1.9 or not .14 < aspect < 2:
        raise ValueError('垂环框尺寸异常，请只框侧面照片上近侧圆环的外缘')
    size = 672
    photo = image.crop(bounds).convert('RGB').resize((round(size * aspect), size))
    gray = np.asarray(photo.convert('L'))
    estimate = (width + height) * size / 4.
    circles = cv2.HoughCircles(cv2.GaussianBlur(gray, (0, 0), 1.5), cv2.HOUGH_GRADIENT, 1.2,
                               max(8, estimate * .23), param1=48, param2=36,
                               minRadius=round(.67 * estimate), maxRadius=round(1.4 * estimate))
    def measure(x, y, r):
        pixels = _measure_annulus(np.asarray(photo), float(x), float(y), float(r))
        return RingProfile(pixels.outer * DISPLAY_HEIGHT / size, pixels.inner * DISPLAY_HEIGHT / size)

    if circles is not None:
        center = np.array([(left + right) * aspect, top + bottom]) / 2
        for x, y, r in circles[0, :12] / size:
            if (np.hypot(*(center - [x, y])) <= .88 * r and abs(y - r - hole_level) <= .60 * r
                    and y + r < 1 and .04 < r < .20):
                return measure(x * size, y * size, r * size)
    if (not .07 < height < .42 or not .58 < width / height < 1.55
            or abs(hole_level - top) > .38 * height or bottom - hole_level < .55 * height):
        raise ValueError('侧面环框与固定耳孔高度或圆环长宽比例不符，请只框近侧垂环外轮廓')
    return measure((left + right) * aspect * size / 2, (top + bottom) * size / 2, estimate)


def _horizontal_slices(mesh, levels):
    # Avoid intersecting every triangle at every level.
    ys = mesh.vertices[:, 1][mesh.faces]
    low, high = ys.min(axis=1), ys.max(axis=1)
    for y in levels:
        ids = np.flatnonzero((low <= y) & (high >= y))
        yield trimesh.intersections.mesh_plane(mesh, [0, 1, 0], [0, y, 0], local_faces=ids)[:, :, [0, 2]]


def _trim(body, side, lug, radius):
    _, anchor, _ = lug
    levels = anchor + np.linspace(-2.56, .46, 91) * radius
    offsets = np.linspace(-1.7, 1.7, 101) * radius
    radial, envelope = [], []
    for segments in _horizontal_slices(body, levels):
        points = segments.reshape(-1, 2)
        angle = np.arctan2(abs(points[:, 1]), abs(points[:, 0]))
        band = (angle > np.radians(50)) & (angle < np.radians(78))
        if band.sum() < 12:
            raise ValueError('缺少未被附件遮挡的肩部截面')
        shell = np.linalg.norm(points[band], axis=1)
        # The inner wall of an open vessel can appear in the same cut.
        # Compare outer arcs by quadrant rather than mixing both walls.
        arcs = []
        for sx, sz in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            arc = shell[(sx * points[band, 0] > 0) & (sz * points[band, 1] > 0)]
            if len(arc) >= 3:
                arcs.append(np.quantile(arc, .75))
        if len(arcs) != 4 or np.std(arcs) > .12 * np.mean(arcs):
            raise ValueError('截面偏离圆形，不能安全推算垂环下方的外壁')
        radial.append(np.median(arcs))
        xs, zs = segments.transpose(2, 0, 1)
        with np.errstate(divide='ignore', invalid='ignore'):
            t = (offsets[:, None] - zs[:, 0]) / (zs[:, 1] - zs[:, 0])
        x = side * (xs[:, 0] + np.where(np.isfinite(t), t, 0) * (xs[:, 1] - xs[:, 0]))
        envelope.append(np.max(np.where((t >= 0) & (t <= 1), x, 0.), axis=1))
    outer = np.array(envelope)
    wall = np.sqrt(np.maximum(gaussian_filter1d(radial, 1.8)[:, None] ** 2 - offsets ** 2, 0))
    y, z = np.meshgrid(levels, offsets, indexing='ij')
    down, away = (anchor - y) / radius, abs(z) / radius
    taper = _ease((2.52 - down) / .24) * _ease((down + .33) / .26) * _ease((1.65 - away) / .40)
    keep_lug = _ease((1.18 - down) / .46) * _ease((.42 - away) / .23)
    trim = taper * (1 - keep_lug)
    excess = outer - wall
    if np.count_nonzero((excess > .09 * radius) & (away > .54) & (trim > .8)) < .01 * trim.size:
        raise ValueError('未定位到足够的环形凸起，不切除原器肩')
    # Outside the shoulder sector a scanline may miss the body altogether.
    # A zero-width cut there would score the front and back of the neck.
    trim *= _ease((wall - .72 * abs(z)) / (.30 * radius))
    boundary = wall + (1 - trim) * (gaussian_filter(np.maximum(excess, 0), 1.3) + .085 * radius)
    boundary = np.maximum(boundary, .72 * abs(z))
    cut = _cut_envelope(body, side, np.maximum(boundary, .015 * radius), np.stack([y, z], axis=-1))
    if not cut.is_volume or cut.volume < .95 * body.volume:
        raise ValueError('肩部切除超过安全范围')
    return cut


def _soften_seams(original, cut):
    """Fair the Boolean seams, leaving the rest of the photographed body untouched."""
    delta, _ = cKDTree(original.vertices).query(cut.vertices)
    weights = (delta > DISPLAY_HEIGHT * 1e-6).astype(float)
    average = trimesh.smoothing.laplacian_calculation(cut)
    for _ in range(5):
        weights = np.maximum(weights, average @ weights)
    points = np.array(cut.vertices)
    for _ in range(12):
        points += .58 * weights[:, None] * (average @ points - points)
    smoothed = cut.copy()
    smoothed.vertices = points
    if not smoothed.is_volume or abs(smoothed.volume / cut.volume - 1) > .005:
        raise ValueError('局部接缝平滑未通过体积复核')
    return smoothed


def _clearance_field(body, anchor, radius):
    step = radius / 32
    axes = (np.arange(body.bounds[0, 0] - radius, body.bounds[1, 0] + radius, step),
            np.arange(anchor - 2.7 * radius, anchor + .68 * radius, step),
            np.arange(-1.55 * radius, 1.56 * radius, step))
    inside = np.zeros(tuple(map(len, axes)), dtype=bool)
    for j, section in enumerate(_horizontal_slices(body, axes[1])):
        x, z = section.transpose(2, 0, 1)
        for k, depth in enumerate(axes[2]):
            hit = (z[:, 0] > depth) != (z[:, 1] > depth)
            if not hit.any():
                continue
            pos = (depth - z[hit, 0]) / (z[hit, 1] - z[hit, 0])
            crossings = x[hit, 0] + pos * (x[hit, 1] - x[hit, 0])
            inside[:, j, k] = np.searchsorted(np.sort(crossings), axes[0], side='right') % 2
    field = (distance_transform_edt(~inside) - distance_transform_edt(inside)) * step
    return field, np.array([a[0] for a in axes]), step


def _clear_mount(body, side, lug, radius):
    """Clear the fused upper strand in the lower half of an existing pierced lug."""
    x, y, gap = lug
    # Thread the replacement below the observed daylight. Keep a wall
    # between the passage and both the neck and the outside of the lug.
    reach = min(.53 * gap, .18 * radius)
    cx = side * (x + .31 * gap)
    cy = y - .61 * gap
    sections = _horizontal_slices(body, np.linspace(cy - reach, cy, 6))
    for section in sections:
        points = section.reshape(-1, 2)
        outer = side * points[side * points[:, 0] > 0, 0]
        if not len(outer) or outer.max() < abs(cx) + reach * 1.65:
            raise ValueError('耳根没有足够的外壁厚度容纳独立环')
        neck = np.abs(points[:, 1]).max()
        if abs(cx) - reach < neck * .98:
            raise ValueError('固定耳内缘过近，拒绝切入器颈')
    tool = trimesh.creation.cylinder(radius=reach, height=radius * 1.5, sections=48)
    tool.apply_translation([cx, cy, 0])
    cut = trimesh.boolean.difference([body, tool], engine='manifold')
    if not cut.is_volume or cut.euler_number != body.euler_number or cut.body_count != 1:
        raise ValueError('清理环座改变了主体通孔拓扑')
    return cut


def _passes_lug(center, mask):
    """The upper crossing must be in a pierced lug and the lower one outside."""
    h, w = mask.shape
    crown, base = center[[center[:, 1].argmax(), center[:, 1].argmin()]]
    # Leave an exterior path around a vessel that touches the image borders.
    _, regions = cv2.connectedComponents(np.uint8(~np.pad(mask, 1)), connectivity=4)

    def region(point):
        x = round((point[0] / (DISPLAY_HEIGHT * w / h) + .5) * (w - 1))
        y = round((1 - point[1] / DISPLAY_HEIGHT) * (h - 1))
        return regions[y + 1, x + 1] if 0 <= y < h and 0 <= x < w else regions[0, 0]

    return region(crown) not in (0, regions[0, 0]) and region(base) == regions[0, 0]


def _fit(body, side, lug, profile, field, mask, surface, *, tight_mount=False):
    values, origin, step = field
    x, y, gap = lug
    # The outer edge in the front photo bounds the lateral position of
    # each pendant independently. The lug can occlude the upper strand.
    edge = (.5 - surface.mask[:, ::-side].argmax(axis=1) / (surface.mask.shape[1] - 1)) * surface.width
    heights = np.linspace(0, DISPLAY_HEIGHT, len(edge))
    wall = (.5 - mask[:, ::-side].argmax(axis=1) / (mask.shape[1] - 1)) * DISPLAY_HEIGHT * mask.shape[1] / len(mask)
    wall_h = np.linspace(0, DISPLAY_HEIGHT, len(mask))
    radius, tube = profile.radius, profile.tube
    angles = np.arange(128) * 2 * np.pi / 128
    sine, cosine = np.sin(angles), np.cos(angles)
    # Only the short arc threading the lug has a clearance constraint.
    # A narrow hole must not reduce the thickness around the exposed ring.
    crown = min(tube, (.32 if tight_mount else .40) * gap)
    start = .68 if tight_mount else .76
    thickness = tube - (tube - crown) * _ease((sine - start) / .22)

    def path(p, radial):
        cx, cy, slope = p[:3]
        drop = radial * (1 - sine) / np.hypot(1., slope)
        return np.stack([side * (cx + slope * drop), cy - drop, radial * cosine], axis=-1)

    def objective(p):
        line = path(p, p[3])
        clearance = map_coordinates(values, ((line - origin) / step).T, order=1, mode='nearest')
        deficit = np.maximum(0., thickness + step * .88 - clearance) / radius
        outside = np.maximum(0., side * line[:, 0] + thickness - np.interp(line[:, 1], heights, edge[::-1]))
        space = np.maximum(0., side * line[:, 0] - thickness - np.interp(line[:, 1], wall_h, wall[::-1]))
        return (1800 * deficit.max() ** 2 + 110 * np.mean(deficit ** 2) + ((p[0] - x) / gap - .31) ** 2 * .25
                + ((p[1] - y) / gap + .70) ** 2 * .36 + np.mean((outside / tube) ** 2)
                + np.mean((space / tube) ** 2) * 6 + (p[3] / radius - 1) ** 2 * 2)

    bounds = [(x - .38 * gap, x + .52 * gap), (y - .89 * gap, y - .70 * gap),
              (.02, .78), (.985 * radius, 1.015 * radius)]
    fit = differential_evolution(objective, bounds, seed=23, maxiter=60, popsize=8, tol=.002)
    center = path(fit.x, fit.x[3])
    if not _passes_lug(center, mask):
        raise ValueError('圆环上端未穿过固定耳孔或下端未离开器壁')
    ring = trimesh.creation.torus(major_radius=fit.x[3], minor_radius=tube,
                                  major_sections=len(angles), minor_sections=24)
    u = np.arange(24) * 2 * np.pi / 24
    offset = thickness[:, None] * np.cos(u)
    # Rigidly rotate the cross-section with the ring, avoiding shear.
    angle = np.arctan(side * fit.x[2])
    dx, dy = thickness[:, None] * np.sin(u), sine[:, None] * offset
    points = center[:, None, :] + np.stack([dx * np.cos(angle) - dy * np.sin(angle),
                                            dx * np.sin(angle) + dy * np.cos(angle),
                                            cosine[:, None] * offset], axis=-1)
    ring.vertices = points.reshape(-1, 3)
    ring.fix_normals()
    if not ring.is_volume or ring.euler_number != 0:
        raise ValueError('圆环网格未形成独立闭环')
    if not trimesh.boolean.intersection([body, ring], engine='manifold').is_empty:
        raise ValueError('按实拍粗细拟合的圆环与器壁交叠，拒绝缩细整环，保留原网格')
    metrics = _check_profile(ring, profile)
    metrics.update(crownDiameter=round(float(2 * crown), 3), tightMount=tight_mount)
    return ring, dict(side='left' if side < 0 else 'right', **metrics,
                      overlapVolume=0., closed=True, throughLug=True)


def _check_profile(ring, profile):
    """Measure both visible strands at the horizontal diameter in side projection."""
    diameter = float(ring.extents[2])
    # Offset from the exact equator, which can coincide with a full row of edges.
    levels = ring.bounds[:, 1].mean() + np.array([-.006, .006]) * diameter
    samples = []
    for segments in _horizontal_slices(ring, levels):
        z = segments[:, :, 1].ravel()
        if not len(z) or not min(z) < 0 < max(z):
            raise ValueError('无法核验圆环中部截面')
        samples.extend([np.ptp(z[z > 0]), np.ptp(z[z < 0])])
    widths = np.asarray(samples)
    if (abs(diameter / (2 * profile.outer) - 1) > .05
            or np.max(np.abs(widths / diameter / profile.width_ratio - 1)) > .08):
        raise ValueError('候选环外径或环条粗细偏离实拍，保留原网格')
    return dict(diameter=round(diameter, 3), tubeDiameter=round(float(widths.mean()), 3),
                widthRatio=round(float(widths.mean() / diameter), 4),
                photoDiameter=round(2 * profile.outer, 3), photoWidthRatio=round(profile.width_ratio, 4))


def separate_rings(mesh, surface, side_photo, bbox):
    holes = paired_holes(surface, {'attachmentType': 'hanging_rings'})
    if len(holes) != 2 or not mesh.is_volume or not all(registered_handle_passages(mesh, surface, holes)):
        raise ValueError('分环必须有闭合主体和两个已贯通的固定耳孔')
    parts = sorted(mesh.split(only_watertight=False, repair=False), key=lambda m: -m.area)
    body = parts[0]
    if not body.is_volume or sum(p.area for p in parts[1:]) > body.area * .0001:
        raise ValueError('已有独立部件，保留原件以免重复切割')
    lugs = _lug_locations(body, surface, holes)
    profile = _ring_profile(side_photo, bbox, lugs)
    # The shoulder operation spans the outer contour, including the strand.
    sector = (profile.radius + profile.outer) / 2
    for side, lug in zip((-1, 1), lugs):
        body = _trim(body, side, lug, sector)
        body = _clear_mount(body, side, lug, profile.radius)
    body = _soften_seams(mesh, body)
    return _assemble(body, surface, holes, lugs, profile)


def _assemble(body, surface, holes, lugs, profile):
    from .mouth_cavity import welded_geometry

    if not all(registered_handle_passages(body, surface, holes)):
        raise ValueError('固定耳孔未通过分件复核')
    field = _clearance_field(body, np.mean([lug[1] for lug in lugs]), profile.radius)
    mask = _front_mask(body)
    scene = trimesh.Scene()
    scene.add_geometry(body, geom_name='vessel', node_name='vessel')
    metrics = []
    for side, lug, hole in zip((-1, 1), lugs, holes):
        ring, result = _fit(body, side, lug, profile, field, mask, surface)
        # Check the actual projected opening with the pendant in place. If it
        # obscures the photographed hole, refit only this lug's hidden section.
        if not registered_handle_passages(trimesh.util.concatenate([body, ring]), surface, [hole])[0]:
            ring, result = _fit(body, side, lug, profile, field, mask, surface, tight_mount=True)
        name = 'ring_' + result['side']
        scene.add_geometry(ring, geom_name=name, node_name=name)
        metrics.append(result)
    assembly = welded_geometry(scene.dump())
    if independent_rings(assembly) != 2 or not all(registered_handle_passages(assembly, surface, holes)):
        raise ValueError('装配后双环或固定耳孔未通过复核')
    return scene, metrics
