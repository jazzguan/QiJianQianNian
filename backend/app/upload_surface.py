"""Lightweight photo-guided cleanup for the single-image reconstruction engines."""
from dataclasses import asdict, dataclass
from math import isfinite

import numpy as np
import trimesh
from PIL import Image
from scipy.ndimage import distance_transform_edt, gaussian_filter, map_coordinates, maximum_filter1d
from trimesh.smoothing import filter_taubin, laplacian_calculation

from .config import DISPLAY_HEIGHT
from .catalog_texture import angular_photo_atlas
from .photo_surface import attach_photo_texture, attach_wrapped_photo_texture
from .upload_body import photo_profile


UPLOAD_SURFACE_VERSION = 23
QUICK_SURFACE_VERSION = 14
UPLOAD_MOUTH_CHART_WIDTH = 112


@dataclass(frozen=True)
class TextureRecipe:
    strategy: str = 'painted_fine'
    highlight_suppress: float = .35
    front_direct_angle_deg: float = 42.
    sharpen_amount: float = .42
    lower_shadow_lift: float = .30
    bottom_plain_cut: float = .03
    ear_root_blend: float = .55
    gold_rim_enabled: bool = True
    cavity_floor_tone: float = .63
    side_wrap_mode: str = 'angular'

    @classmethod
    def patched(cls, patch, base=None):
        values = asdict(base or cls())
        if not isinstance(patch, dict) or patch.keys() - values.keys():
            raise ValueError('贴图配方包含不支持的字段')
        bounds = {'highlight_suppress': (0, 1), 'front_direct_angle_deg': (25, 55),
                  'sharpen_amount': (0, 1), 'lower_shadow_lift': (0, .8), 'bottom_plain_cut': (.01, .08),
                  'ear_root_blend': (0, 1), 'cavity_floor_tone': (.3, .85)}
        options = {'strategy': ('painted_fine', 'monochrome_smooth', 'relief_preserve'),
                   'side_wrap_mode': ('mirror', 'angular', 'multiview')}
        for key, value in patch.items():
            if key in bounds:
                if type(value) not in (int, float) or not -1e9 <= value <= 1e9 or not isfinite(value):
                    raise ValueError(f'贴图配方 {key} 需要有效数值')
                value = float(np.clip(value, *bounds[key]))
            elif key in options:
                if value not in options[key]:
                    raise ValueError(f'贴图配方 {key} 取值无效')
            elif type(value) is not bool:
                raise ValueError(f'贴图配方 {key} 需要布尔值')
            values[key] = value
        return cls(**values)


def default_recipe_from_surface(surface, diagnosis):
    glaze = surface.glaze if surface is not None else diagnosis.get('glazeEvidence', {})
    if glaze.get('lowTexture'):
        relief = glaze.get('overheadOpening')
        return TextureRecipe(strategy='relief_preserve' if relief else 'monochrome_smooth',
                             highlight_suppress=.5 if relief else .75, sharpen_amount=.12 if relief else 0.,
                             lower_shadow_lift=.08, cavity_floor_tone=.42 if relief else .63,
                             gold_rim_enabled=False)
    return TextureRecipe()


def prepare_recipe_photo(photo, surface, recipe):
    from .photo_surface import remove_specular_highlights

    rgb = np.asarray(photo.convert('RGB'))
    mask = np.asarray(Image.fromarray(surface.mask).resize(photo.size, Image.Resampling.NEAREST))
    cleaned = remove_specular_highlights(rgb, mask, painted=recipe.strategy != 'monochrome_smooth')
    restored = rgb + recipe.highlight_suppress * (cleaned.astype(np.float32) - rgb)
    if recipe.strategy == 'monochrome_smooth':
        low = gaussian_filter(restored, (1.25, 1.25, 0))
        restored += .30 * np.clip(low - restored, -12, 12)
    return Image.fromarray(np.uint8(np.clip(np.rint(restored), 0, 255)))


def smooth_quick_mesh(mesh, *, passes=8):
    """Reduce small spikes with a bounded, nonshrinking local filter."""
    original = np.asarray(mesh.vertices)
    smoothed = mesh.copy()
    neighbors = laplacian_calculation(smoothed, equal_weight=True)
    filter_taubin(smoothed, lamb=.53, nu=.54, iterations=passes, laplacian_operator=neighbors)
    delta = smoothed.vertices - original
    # Limit movement at sparsely triangulated features as well as smooth walls.
    distance = np.linalg.norm(delta, axis=1)
    smoothed.vertices = original + delta * np.minimum(1, .40 / np.maximum(distance, 1e-8))[:, None]
    return smoothed


@dataclass(frozen=True)
class Opening:
    center: np.ndarray
    outer: np.ndarray
    inner: np.ndarray
    height: float
    floor: float


def _top_hits(mesh, points):
    """Return the first mesh hit looking down the axis at each sample."""
    triangles = mesh.triangles
    a, b, c = triangles.transpose(1, 0, 2)
    e1, e2 = b - a, c - a
    area = e1[:, 0] * e2[:, 2] - e1[:, 2] * e2[:, 0]
    valid = np.abs(area) > 1e-10
    e1, e2, a, area = e1[valid], e2[valid], a[valid], area[valid]
    hits = []
    for point in points:
        x, z = (point - a[:, [0, 2]]).T
        u = (x * e2[:, 2] - z * e2[:, 0]) / area
        v = (e1[:, 0] * z - e1[:, 2] * x) / area
        inside = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
        heights = a[inside, 1] + u[inside] * e1[inside, 1] + v[inside] * e2[inside, 1]
        hits.append(heights.max(initial=mesh.bounds[0, 1]))
    return np.asarray(hits)


def find_opening(mesh):
    """Require nested closed rim sections and a recessed center before adjusting a mouth."""
    for height in (29.45, 29.05, 28.65):
        section = mesh.section(plane_normal=[0, 1, 0], plane_origin=[0, height, 0])
        if section is None:
            continue
        rings = [path[:, [0, 2]] for path in section.discrete if len(path) > 8]
        rings.sort(key=lambda ring: np.prod(np.ptp(ring, axis=0)), reverse=True)
        if len(rings) < 2:
            continue
        shell, hollow = rings[:2]
        exterior = np.array([shell.min(axis=0), shell.max(axis=0)])
        interior = np.array([hollow.min(axis=0), hollow.max(axis=0)])
        center = interior.mean(axis=0)
        outer = np.ptp(exterior, axis=0) / 2
        inner = np.ptp(interior, axis=0) / 2
        if not (np.all(inner > .25) and np.all(inner < outer * .94)
                and np.all(np.abs(center - exterior.mean(axis=0)) < outer * .30)
                and np.all(exterior[0] < interior[0]) and np.all(interior[1] < exterior[1])):
            continue
        offsets = np.array([[0, 0], [.36, 0], [-.36, 0], [0, .36], [0, -.36]])
        hits = _top_hits(mesh, center + offsets * inner)
        if hits.max() < height - .60:
            return Opening(center, outer, inner, height, float(min(hits[0], np.median(hits))))
    return None


def fit_opening(mesh, surface, mouth):
    """Fit a confirmed lip locally to the photographed width and level its plane."""
    if mouth is None:
        return mesh
    vertices = np.asarray(mesh.vertices)
    xz = vertices[:, [0, 2]]
    y = vertices[:, 1]
    depth = DISPLAY_HEIGHT - y
    xy = (xz - mouth.center) / mouth.outer
    radial = np.linalg.norm(xy, axis=1)
    rim = (depth < 1.0) & (radial > .76) & (radial < 1.17)
    if np.count_nonzero(rim) < 20:
        return mesh

    # Fit tilt to the annulus; keep the adjustment local to the upper neck.
    offset = xz[rim] - mouth.center
    tilt, *_ = np.linalg.lstsq(offset, y[rim] - np.mean(y[rim]), rcond=None)
    angular_tilt = np.clip((xz - mouth.center) @ tilt, -.40, .40)
    shoulder = np.clip(1 - depth / 3.0, 0, 1)
    shoulder = shoulder**2 * (3 - 2 * shoulder)

    cols = np.where(surface.mask[:max(3, surface.mask.shape[0] // 42)].any(axis=0))[0]
    left, right = (cols[[0, -1]] / (surface.mask.shape[1] - 1) - .5) * surface.width
    target_center = (left + right) / 2
    target_radius = (right - left) / 2
    scale_x = np.clip(target_radius / mouth.outer[0], .9, 1.12)
    center_x = np.clip(target_center - mouth.center[0], -.45, .45)

    fitted = mesh.copy()
    points = vertices.copy()
    points[:, 0] += shoulder * (center_x + (scale_x - 1) * (vertices[:, 0] - mouth.center[0]))
    points[:, 1] -= shoulder * angular_tilt
    points[:, 1] *= DISPLAY_HEIGHT / points[:, 1].max()
    fitted.vertices = points
    return fitted


def _cavity_faces(mesh, mouth):
    """Follow the actual cavity rings, excluding external neck and ear-root faces."""
    from .mouth_cavity import _radial_clearance

    levels = np.linspace(mouth.floor + .12, mouth.height, 30)
    paths = mesh.section_multiplane(
        plane_origin=[0, 0, 0], plane_normal=[0, 1, 0], heights=levels,
    )
    angles = np.linspace(0, 2 * np.pi, 72, endpoint=False)
    directions = np.column_stack([np.cos(angles), np.sin(angles)])
    limits = np.full((len(levels), len(angles)), np.nan)
    for i, path in enumerate(paths):
        if path is None:
            continue
        loops = [loop[:, [0, 2]] for loop in path.to_3D().discrete if len(loop) > 4]
        enclosing = [ring for ring in loops if _radial_clearance(ring, mouth) > 0]
        enclosing.sort(key=lambda ring: np.prod(np.ptp(ring, axis=0)), reverse=True)
        if len(enclosing) < 2:
            continue
        measured = []
        for ring in enclosing[:2]:
            p = ring[:-1] - mouth.center
            edge = np.diff(ring, axis=0)
            dx, dz = directions.T[:, :, None]
            denominator = dx * edge[:, 1] - dz * edge[:, 0]
            valid = np.abs(denominator) > 1e-9
            divisor = np.where(valid, denominator, 1.)
            segment = (p[:, 0] * dz - p[:, 1] * dx) / divisor
            distance = (p[:, 0] * edge[:, 1] - p[:, 1] * edge[:, 0]) / divisor
            radii = np.where(valid & (segment >= -1e-6) & (segment <= 1 + 1e-6) & (distance > 0), distance, np.inf)
            measured.append(radii.min(axis=1))
        outer, inner = measured
        if np.isfinite(measured).all() and np.all(outer > inner):
            limits[i] = inner + .42 * (outer - inner)

    centers = mesh.triangles_center
    face_y = centers[:, 1]
    offsets = centers[:, [0, 2]] - mouth.center
    distance = np.linalg.norm(offsets, axis=1)
    valid = np.isfinite(limits[:, 0])
    if valid.any():
        angle_index = np.mod(np.arctan2(offsets[:, 1], offsets[:, 0]), 2 * np.pi) * len(angles) / (2 * np.pi)
        column = np.floor(angle_index).astype(int)
        angle_mix = angle_index - column
        column %= len(angles)
        row_grid = np.interp(face_y, levels[valid], np.arange(valid.sum()))
        row = row_grid.astype(int)
        next_row = (row + 1).clip(max=valid.sum() - 1)
        fraction = row_grid - row
        limits = limits[valid]
        right = (column + 1) % len(angles)
        low = limits[row, column] * (1 - angle_mix) + limits[row, right] * angle_mix
        high = limits[next_row, column] * (1 - angle_mix) + limits[next_row, right] * angle_mix
        interior = distance < low * (1 - fraction) + high * fraction
    else:
        interior = np.linalg.norm(offsets / mouth.inner, axis=1) < .96
    normals = mesh.face_normals
    outward = (normals[:, [0, 2]] * offsets).sum(axis=1) / np.maximum(distance, 1e-8)
    return interior & (face_y >= mouth.floor - .5) & ((outward < -.08) | (normals[:, 1] > .28))


def polish_opening(mesh, mouth):
    """Refine a confirmed cavity while keeping the outside surface and topology."""
    if mouth is None or 'manifold' not in trimesh.boolean.engines_available or not mesh.is_volume:
        return mesh, mouth
    from scipy.ndimage import gaussian_filter1d
    from .mouth_cavity import _radial_clearance

    depth = DISPLAY_HEIGHT - mouth.floor
    broad_mouth = mouth.outer.min() > DISPLAY_HEIGHT * .11
    reach, height_limit = (4.25, .59) if broad_mouth else (3.1, .46)
    desired = max(depth, min(reach * mouth.outer.min(), DISPLAY_HEIGHT * height_limit, depth + 10.))
    if desired < depth + .18 and np.all(mouth.inner / mouth.outer >= .88):
        return mesh, mouth

    floor = DISPLAY_HEIGHT - desired
    levels = np.linspace(floor + .08, mouth.height, 66)
    paths = mesh.section_multiplane([0, 0, 0], [0, 1, 0], levels)
    clearance = np.array([
        max((_radial_clearance(loop[:, [0, 2]], mouth) for loop in path.to_3D().discrete), default=0.)
        if path is not None else 0.
        for path in paths
    ])
    if np.any(clearance <= .16):
        return mesh, mouth
    # Leave a wall at every section. A rounded tip meets the floor without
    # forcing the narrower parts of the neck outwards.
    safe = np.minimum(clearance, gaussian_filter1d(clearance, 1.6)) - .075
    taper = np.sqrt(np.clip((levels - floor) / min(2.8, desired * .32), 0, 1))
    radii = np.minimum(safe, .899) * taper
    profile = np.vstack([[0, floor], np.column_stack([radii, levels]),
                         [radii[-1], DISPLAY_HEIGHT + .6], [0, DISPLAY_HEIGHT + .6]])
    cutter = trimesh.creation.revolve(profile, sections=128, transform=trimesh.transformations.rotation_matrix(
        -np.pi / 2, [1, 0, 0],
    ))
    cutter.apply_scale([mouth.outer[0], 1., mouth.outer[1]])
    cutter.apply_translation([mouth.center[0], 0., mouth.center[1]])
    try:
        adjusted = trimesh.boolean.difference([mesh, cutter], engine='manifold')
    except (RuntimeError, ValueError):
        return mesh, mouth
    if not adjusted.is_volume or adjusted.euler_number != mesh.euler_number:
        return mesh, mouth
    measured = find_opening(adjusted)
    if (measured is None or measured.floor > mouth.floor + .12
            or np.mean(measured.inner / measured.outer) < np.mean(mouth.inner / mouth.outer) - .02):
        return mesh, mouth
    return adjusted, measured


def round_photographed_lip(mesh, surface, mouth, *, handle_band=None, diagnosis=None):
    """Correct a foreshortened round opening in the top of an undecorated vessel."""
    if not (mouth and surface.glaze['lowTexture'] and surface.glaze['overheadOpening']
            and handle_band is None and not (diagnosis or {}).get('flatProfile')
            and not (diagnosis or {}).get('attachments')
            and (diagnosis or {}).get('mouthMode') != 'covered'
            and not (diagnosis or {}).get('sideEvidence') and mesh.is_watertight):
        return mesh, mouth
    ratio = mouth.outer[1] / mouth.outer[0]
    if not .55 <= ratio <= 1.82 or .94 <= ratio <= 1.06:
        return mesh, mouth
    from .quality import round_vessel_metrics, round_vessel_sections

    body = round_vessel_sections(mesh)
    if body is None or not .85 <= round_vessel_metrics(body)['roundBodyRatio'] <= 1.20:
        return mesh, mouth
    _, y, z = mesh.vertices.T
    depth = DISPLAY_HEIGHT - y
    fade = np.clip((4.2 - depth) / 3., 0, 1)
    fade = fade**2 * (3 - 2 * fade)
    vertices = mesh.vertices.copy()
    vertices[:, 2] = z + (z - mouth.center[1]) * (1 / ratio - 1) * fade
    candidate = mesh.copy()
    candidate.vertices = vertices
    # The lower phantom rim often follows a dented shoulder under the actual
    # lip. Even out only those upper sections, anchored to their frontal width.
    sections = round_vessel_sections(candidate)
    if sections is not None:
        levels, centers, radius = sections
        relative = y / DISPLAY_HEIGHT
        center = np.column_stack([np.interp(relative, levels, component) for component in centers.T])
        offsets = vertices[:, [0, 2]] - center
        angle = np.arctan2(offsets[:, 1], offsets[:, 0])
        count = radius.shape[1]
        column = np.mod(angle * count / (2 * np.pi), count)
        section = np.interp(relative, levels, np.arange(len(levels)))
        smoothed = gaussian_filter(radius, (.68, 1.), mode=('nearest', 'wrap'))
        local = map_coordinates(smoothed, [section, column], order=1, mode='grid-wrap')
        front_radius = np.interp(relative, levels, .5 * (smoothed[:, 0] + smoothed[:, count // 2]))
        weight = np.clip((relative - .73) / .10, 0, 1) * np.clip((.984 - relative) / .045, 0, 1)
        correction = np.clip(front_radius / np.maximum(local, .1) - 1, -.29, .29)
        correction *= .90 * weight**2 * (3 - 2 * weight) * np.sin(angle)**2
        vertices[:, [0, 2]] += offsets * correction[:, None]
        candidate.vertices = vertices
    measured = find_opening(candidate)
    if (measured is None or measured.floor > mouth.floor + .2
            or abs(np.log(measured.outer[1] / measured.outer[0])) >= abs(np.log(ratio)) * .65):
        return mesh, mouth
    return candidate, measured


def upload_texture_features(surface, handle_band):
    rgb = np.asarray(surface.atlas)
    h = len(rgb)
    rows = slice(int(.30 * h), int(.84 * h))
    body = rgb[rows][surface.mask[rows]]
    if not len(body):
        return False, False
    brushwork = float(((body.min(axis=1) < 86) & (np.ptp(body, axis=1) > 40)).mean())
    sparse_ear_glaze = handle_band is not None and .025 < brushwork < .10
    dense_sides = handle_band is None and brushwork > .23
    return sparse_ear_glaze, dense_sides


def upload_exterior_atlas(surface, *, quick=False, handle_band=None, detail_photo=None, texture_height=1536,
                          repeat_sides=True):
    side_bounds = None
    if handle_band is not None:
        w = surface.mask.shape[1]
        original = (photo_profile(surface) / surface.width + .5) * (w - 1)
        side_bounds = original + (handle_band.bounds - original) * handle_band.weight[:, None]
    if detail_photo is None:
        detail_photo = surface.atlas
    _, dense_sides = upload_texture_features(surface, handle_band)
    width = 960 if quick else int(np.clip(np.ceil(np.pi * detail_photo.width / 64) * 64, texture_height, 3072))
    return angular_photo_atlas(
        surface, size=960 if quick else texture_height, side_slope=.009 if quick else .0105,
        side_bounds=side_bounds, side_limit=.86 if quick or handle_band is not None else .96,
        detail_photo=detail_photo, angular_width=width,
        broad_sides=not quick and not dense_sides and not surface.glaze['lowTexture'],
        dense_sides=not quick and dense_sides, repeat_sides=repeat_sides,
    )


def _exterior_angles(mesh, surface):
    """Keep x-accurate front texels and use angle at the two grazing sides."""
    x, y, z = mesh.vertices.T
    profile = photo_profile(surface)
    row = np.clip((1 - y / DISPLAY_HEIGHT) * (len(profile) - 1), 0, len(profile) - 1)
    left, right = [np.interp(row, np.arange(len(profile)), edge) for edge in profile.T]
    center_x = (left + right) / 2
    radius = np.maximum((right - left) / 2, .1)
    sections = 72
    index = np.clip(np.floor(y / DISPLAY_HEIGHT * sections).astype(int), 0, sections - 1)
    front = np.full(sections, -np.inf)
    rear = np.full(sections, np.inf)
    np.maximum.at(front, index, z)
    np.minimum.at(rear, index, z)
    present = np.isfinite(front)
    center = np.interp(np.arange(sections), np.flatnonzero(present), (front[present] + rear[present]) / 2)
    depth = z - np.interp(y, (np.arange(sections) + .5) * DISPLAY_HEIGHT / sections, center)
    angle = np.arctan2(x - center_x, depth)
    deviation = np.arctan2(x - center_x, abs(depth))
    planar = np.arcsin(np.clip((x - center_x) / radius, -1, 1))
    weight = np.clip((np.radians(69) - abs(deviation)) / np.radians(27), 0, 1)
    angle += np.where(depth >= 0, 1, -1) * (planar - deviation) * weight**2 * (3 - 2 * weight)
    return np.mod(angle / (2 * np.pi), 1)


def _unseen_glaze(atlas):
    """Use broad glaze bands where a front photograph provides no motif evidence."""
    pixels = np.asarray(atlas)
    angles = np.linspace(0., 360., atlas.width)
    angle = np.minimum(angles, 360. - angles)
    # Ignore isolated painted emblems. Smooth the colour estimate vertically
    # so contours of a prominent front motif cannot repeat on the rear.
    front = pixels[:, angle <= 45, :]
    glaze = np.median(front[:, ::max(1, front.shape[1] // 160)], axis=1)
    glaze = gaussian_filter(glaze, (max(1., atlas.height * .012), 0))
    fade = np.clip((angle - 47.) / 31., 0., 1.).astype(np.float32)
    fade = (fade * fade * (3 - 2 * fade))[None, :, None]
    blended = pixels * (1 - fade) + glaze.astype(np.float32)[:, None] * fade
    return Image.fromarray(np.uint8(np.rint(blended)))


def _lift_painted_glaze(image, *, lower_shadow=0.):
    # Lift the baked midtone shadows while keeping the darkest pigments and
    # specular whites near their original values.
    inputs = [0, 24, 55, 90, 130, 170, 205, 235, 255]
    outputs = [0, 25, 61, 103, 151, 187, 210, 236, 255]
    curve = np.rint(np.interp(np.arange(256), inputs, outputs)).astype(np.uint8).tolist()
    adjusted = image.convert('RGB').point(curve * 3)
    if lower_shadow <= 0:
        return adjusted
    rgb = np.asarray(adjusted, dtype=np.float32)
    light = rgb @ np.array([.2126, .7152, .0722], dtype=np.float32)
    height = np.linspace(1., 0., len(rgb), dtype=np.float32)
    lower = np.clip((.27 - height) / .17, 0, 1)
    lower = lower**2 * (3 - 2 * lower)
    lower *= np.clip(height / .019, 0, 1)
    midtone = np.clip((light - 38) / 49, 0, 1) * np.clip((238 - light) / 83, 0, 1)
    gain = 1 + lower_shadow * lower[:, None] * midtone / np.maximum(62, light)
    return Image.fromarray(np.rint(np.minimum(rgb * gain[:, :, None], 255)).astype(np.uint8))


def _gold_rim(surface, mouth):
    if mouth is None or surface.glaze['lowTexture']:
        return None
    h, w = surface.mask.shape
    half_width = mouth.outer[0] / surface.width * (w - 1)
    center = (mouth.center[0] / surface.width + .5) * (w - 1)
    a, b = np.clip(np.rint(center + half_width * np.array([-.78, .78])).astype(int), 0, w)
    mask = surface.mask[:max(4, round(h * .035)), a:b]
    if mask.size == 0:
        return None
    # Read the edge of the silhouette rather than a fixed image row through
    # the ornament immediately below the lip.
    leading_edge = mask & (np.cumsum(mask, axis=0) <= max(2, round(h * .009)))
    colors = np.asarray(surface.atlas,dtype=np.int16)[:len(mask), a:b]
    red, green, blue = colors.transpose(2, 0, 1)
    warm = leading_edge & (red >= 95) & (red - green > 8) & (red - blue > 42) & (green - blue > 18)
    if not np.any(warm) or float(warm.any(axis=0).mean()) < .55:
        return None
    return tuple(np.percentile(colors[warm], 65, axis=0).astype(int))


def _painted_front_chart(image, surface, amount=.42):
    """Keep small photographed lines legible without bringing back edge pixels."""
    rgb = np.asarray(image, dtype=np.float32)
    luma = rgb @ np.array([.2126, .7152, .0722], dtype=np.float32)
    clearance = distance_transform_edt(np.pad(surface.mask, 1))[1:-1, 1:-1]
    confidence = np.clip((clearance - 2) / 4, 0, 1)
    confidence = Image.fromarray(confidence.astype(np.float32)).resize(image.size, Image.Resampling.BILINEAR)
    scale = np.clip(image.height / surface.mask.shape[0], 1., 3.)
    band = luma - gaussian_filter(luma, .82 * scale)
    # The bounded adjustment amplifies detail measured in this source image.
    # Leave clipped highlights and deep shadows essentially alone.
    headroom = np.clip((luma - 23.) / 36., 0, 1) * np.clip((252. - luma) / 47., 0, 1)
    adjustment = np.clip(amount * band, -7.5, 7.5) * np.asarray(confidence) * headroom
    return Image.fromarray(np.rint(np.clip(rgb + adjustment[:, :, None], 0, 255)).astype(np.uint8))


def _soften_ear_roots(image, surface, band, amount=.85):
    """Treat dark neutral shading near the joins as baked lighting."""
    rgb = np.asarray(image, dtype=np.float32)
    h, w = surface.mask.shape
    rows = np.linspace(0, h - 1, len(rgb))
    columns = np.linspace(0, w - 1, rgb.shape[1])
    lo, hi = (np.interp(rows, np.arange(h), edge) for edge in band.bounds.T)
    strength = np.interp(rows, np.arange(h), band.weight)
    distance = np.minimum(abs(columns[None, :] - lo[:, None]), abs(columns[None, :] - hi[:, None]))
    core = abs(columns[None, :] - (lo + hi)[:, None] / 2) < (hi - lo)[:, None] * .30
    reference = np.array([np.median(line[inside], axis=0) if inside.any() else np.median(line, axis=0)
                          for line, inside in zip(rgb, core)])
    reference = gaussian_filter(reference, (max(2, len(rows) * .012), 0))
    light = rgb.mean(axis=2)
    shadow = np.clip((reference.mean(axis=1)[:, None] - light - 13) / 44, 0, 1)
    warm = np.clip((rgb[:, :, 0] - rgb[:, :, 1] - 4) / 19, 0, 1)
    feather = np.clip(1 - distance / (w * .095), 0, 1) * strength[:, None]
    blend = amount * feather * shadow * (1 - warm)
    return Image.fromarray(np.uint8(np.clip(np.rint(rgb + (reference[:, None] - rgb) * blend[:, :, None]), 0, 255)))


def _blend_ear_projection(mesh, surface, band, photo):
    """Bake the attachment transition with the same corner colors across adjacent charts."""
    material = mesh.visual.material
    base_texture = material.baseColorTexture
    x, y, _ = mesh.vertices.T
    h, w = surface.mask.shape
    column = (x / surface.width + .5) * (w - 1)
    lo, hi, _ = band.at_height(y)
    widened = maximum_filter1d(band.weight, max(3, round(.10 * h)), mode='nearest')
    widened = gaussian_filter(widened, max(1., .012 * h))
    band_weight = np.interp((1 - y / DISPLAY_HEIGHT) * (h - 1), np.arange(h), widened)
    root_distance = np.minimum(abs(column - lo), abs(column - hi))
    support = np.clip((.27 * w - root_distance) / (.13 * w), 0, 1) * band_weight
    support = support**2 * (3 - 2 * support)
    normal = abs(mesh.vertex_normals[:, 2])
    grazing = np.clip((.88 - normal) / .55, 0, 1)
    grazing = grazing**2 * (3 - 2 * grazing)
    # Give the regular front chart priority outside the local attachment band.
    weight = support * np.clip((.98 - normal) / .21, 0, 1)
    selected = (weight[mesh.faces] > .01).any(axis=1)
    if not selected.any():
        return mesh
    source = np.asarray(photo, dtype=np.float32)
    row = np.clip((1 - y / DISPLAY_HEIGHT) * (photo.height - 1), 0, photo.height - 1)
    u = np.clip((column / (w - 1)) * (photo.width - 1), 0, photo.width - 1)
    photo_rgb = np.column_stack([map_coordinates(layer, [row, u], order=1, mode='nearest')
                                 for layer in np.moveaxis(source, -1, 0)])
    middle = source[:, int(.36 * photo.width):int(.64 * photo.width)]
    glaze = gaussian_filter(np.median(middle, axis=1), (max(2., .014 * photo.height), 0))
    neutral = glaze[np.rint(row).astype(int)]
    target = photo_rgb + (neutral - photo_rgb) * grazing[:, None]

    faces = mesh.faces[selected]
    uv = mesh.visual.uv
    original = trimesh.visual.color.uv_to_color(uv, base_texture)[:, :3].astype(np.float32)
    colors = original[faces] + (target[faces] - original[faces]) * weight[faces, None]
    # Lay out small triangular patches with padded texels around each triangle.
    # Retain the original atlas and UVs for every unrelated face.
    cell = 8
    rows = base_texture.height // cell
    columns = int(np.ceil(len(faces) / rows))
    local = (np.arange(cell) - 1.) / (cell - 3)
    s, t = np.meshgrid(local, local)
    bary = np.stack([1 - s - t, s, t], axis=-1).clip(0, 1)
    bary /= bary.sum(axis=-1, keepdims=True)
    chips = np.zeros((rows * columns, cell, cell, 3), dtype=np.uint8)
    chips[:len(faces)] = np.uint8(np.clip(np.rint(np.einsum('hwj,njc->nhwc', bary, colors)), 0, 255))
    strips = chips.reshape(rows, columns, cell, cell, 3).transpose(0, 2, 1, 3, 4)
    atlas = Image.new('RGB', (base_texture.width + columns * cell, base_texture.height))
    atlas.paste(base_texture)
    atlas.paste(Image.fromarray(strips.reshape(rows * cell, columns * cell, 3)), (base_texture.width, 0))
    tile_y, tile_x = np.divmod(np.arange(len(faces)), columns)
    source_u = base_texture.width + cell * tile_x[:, None] + np.array([1.5, 6.5, 1.5])
    source_v = cell * tile_y[:, None] + np.array([1.5, 1.5, 6.5])
    painted_uv = np.stack([source_u / atlas.width, 1 - source_v / atlas.height], axis=-1)
    retained_uv = uv * np.array([base_texture.width / atlas.width, 1])
    indices = mesh.faces.copy()
    indices[selected] = len(mesh.vertices) + np.arange(3 * len(faces)).reshape(-1, 3)
    corners = faces.ravel()
    painted = trimesh.Trimesh(vertices=np.vstack([mesh.vertices, mesh.vertices[corners]]), faces=indices, process=False)
    active = np.unique(indices)
    painted.remove_unreferenced_vertices()
    painted.vertex_normals = np.vstack([mesh.vertex_normals, mesh.vertex_normals[corners]])[active]
    painted.visual = trimesh.visual.texture.TextureVisuals(
        uv=np.vstack([retained_uv, painted_uv.reshape(-1, 2)])[active], material=material,
    )
    material.baseColorTexture = atlas
    if material.metallicRoughnessTexture is not None:
        packed = material.metallicRoughnessTexture
        width = round(packed.width * atlas.width / base_texture.width)
        continued = Image.new('RGB', (width, packed.height), (255, 112, 0))
        continued.paste(packed)
        material.metallicRoughnessTexture = continued
    return painted


def apply_repaired_part_texture(mesh, surface, repaired_parts, *, projected_views=()):
    """Give each repaired attachment a dedicated, photo-registered UV chart."""
    if not repaired_parts:
        return mesh
    from .part_repair import part_mask

    masks = part_mask(mesh, [zone for zone, _ in repaired_parts])
    material = mesh.visual.material.copy()
    body = material.baseColorTexture.convert('RGB')
    columns = body.width
    charts = []
    h, w = surface.mask.shape
    for (zone, photo), selected in zip(repaired_parts, masks):
        angle = 'left' if zone['side'] < 0 else 'right'
        if zone.get('shapeSource') and angle in projected_views:
            # Leave the side/back samples from the visibility-weighted bake.
            selected &= mesh.face_normals[:, 2] > .48
        if not selected.any():
            continue
        left, top, right, bottom = zone['bbox']
        source = photo.copy()
        source.thumbnail((min(1024, body.height), min(1024, body.height)), Image.Resampling.LANCZOS)
        clearance = distance_transform_edt(np.asarray(source.getchannel('A')) > 128)
        clean = surface.atlas.crop((round(left * w), round(top * h), round(right * w), round(bottom * h)))
        clean = clean.resize(source.size, Image.Resampling.LANCZOS)
        feather = Image.fromarray(np.uint8(np.clip(clearance / 4., 0., 1.) * 255))
        chart = Image.composite(source.convert('RGB'), clean, feather)
        charts.append((columns, chart, selected, (left, top, right, bottom)))
        columns += chart.width + 4
    if not charts:
        return mesh
    atlas = Image.new('RGB', (columns, body.height), '#e3ded3')
    atlas.paste(body)
    vertices, uv = [mesh.vertices], [mesh.visual.uv * [body.width / columns, 1.]]
    normals = [mesh.vertex_normals]
    indices = mesh.faces.copy()
    next_vertex = len(mesh.vertices)
    for column, chart, selected, (left, top, right, bottom) in charts:
        atlas.paste(chart, (column + 2, 0))
        atlas.paste(chart.crop((0, 0, 1, chart.height)).resize((2, chart.height)), (column, 0))
        atlas.paste(chart.crop((chart.width - 1, 0, chart.width, chart.height)).resize((2, chart.height)),
                    (column + 2 + chart.width, 0))
        face_vertices = mesh.faces[selected].ravel()
        corners = mesh.vertices[face_vertices]
        x = (corners[:, 0] / surface.width + .5 - left) / (right - left)
        y = (1 - corners[:, 1] / DISPLAY_HEIGHT - top) / (bottom - top)
        px = column + 2.5 + np.clip(x, 0., 1.) * (chart.width - 1)
        py = .5 + np.clip(y, 0., 1.) * (chart.height - 1)
        uv.append(np.column_stack((px / atlas.width, 1 - py / atlas.height)))
        vertices.append(corners)
        normals.append(mesh.vertex_normals[face_vertices])
        indices[selected] = np.arange(next_vertex, next_vertex + len(corners)).reshape(-1, 3)
        next_vertex += len(corners)
    result = trimesh.Trimesh(vertices=np.vstack(vertices), faces=indices, vertex_normals=np.vstack(normals), process=False)
    result.visual = trimesh.visual.texture.TextureVisuals(uv=np.vstack(uv), material=material)
    result.remove_unreferenced_vertices()
    material.baseColorTexture = atlas
    packed = material.metallicRoughnessTexture
    if packed is not None:
        extended = Image.new('RGB', (round(packed.width * columns / body.width), packed.height), (255, 112, 0))
        extended.paste(packed)
        material.metallicRoughnessTexture = extended
    return result


def upload_texture(mesh, surface, mouth, exterior=None, *, handle_band=None, detail_photo=None, recipe=None,
                   texture_height=1536):
    """Wrap external motifs and keep separate, subdued glaze inside the lip."""
    configured = recipe is not None
    recipe = recipe or default_recipe_from_surface(surface, {})
    if configured:
        detail_photo = prepare_recipe_photo(detail_photo or surface.atlas, surface, recipe)
    if exterior is None:
        if recipe.side_wrap_mode == 'mirror':
            from .photo_surface import photo_surface

            photo = (detail_photo or surface.atlas).resize(surface.atlas.size, Image.Resampling.LANCZOS)
            _, exterior, _ = photo_surface(photo, surface.mask, size=texture_height)
        else:
            exterior = upload_exterior_atlas(
                surface, handle_band=handle_band, detail_photo=detail_photo, texture_height=texture_height,
                repeat_sides=not configured,
            )
            if configured:
                exterior = _unseen_glaze(exterior)
    width, height = exterior.size
    chart_width = UPLOAD_MOUTH_CHART_WIDTH
    angle = _exterior_angles(mesh, surface)
    outer = attach_wrapped_photo_texture(mesh, exterior, angle)
    overrun = max(0., outer.visual.uv[:, 0].max() - 1)
    gutter = int(np.ceil(overrun * (width - 1))) + 8
    chart_start = width + gutter
    handle_start = chart_start + chart_width
    painted_front = detail_photo is not None and recipe.strategy == 'painted_fine'
    pale_opening = surface.glaze['lowTexture'] and surface.glaze['overheadOpening'] and handle_band is None
    relief_front = detail_photo is not None and (pale_opening or recipe.strategy == 'relief_preserve')
    sparse_ear_glaze, _ = upload_texture_features(surface, handle_band)
    handle_width = width // 2 if handle_band is not None or painted_front or relief_front else 0
    rim_color = _gold_rim(surface, mouth) if recipe.gold_rim_enabled else None
    rim_start = handle_start + handle_width
    rim_width = 64 if rim_color is not None else 0
    atlas_width = rim_start + rim_width
    body = np.asarray(surface.atlas)
    foreground = body[surface.mask]
    chroma = np.ptp(foreground, axis=1)
    pale_glaze = (foreground.min(axis=1) > 148) & (chroma < 45)
    brighten = recipe.strategy == 'painted_fine' and pale_glaze.mean() >= .12
    lower_shadow = 0.
    if brighten:
        rows = np.arange(len(body))[:, None] / (len(body) - 1)
        light = np.mean(body, axis=2)
        usable = surface.mask & (np.ptp(body, axis=2) <= 42)
        foot = light[usable & (rows > .85) & (rows < .973)]
        middle = light[usable & (rows > .45) & (rows < .78)]
        if foot.size >= 80 and middle.size >= 80:
            lower_shadow = np.clip(1.24 * (np.percentile(middle, 80) - np.percentile(foot, 80)), 0., 50.)
        if configured:
            lower_shadow *= recipe.lower_shadow_lift / .30
        exterior = _lift_painted_glaze(exterior, lower_shadow=lower_shadow)
    photo_height, photo_width = body.shape[:2]
    photo_y = max(2, photo_height // 53)
    x, y, _ = mesh.vertices.T
    uv = outer.visual.uv.copy()
    uv[:, 0] = (.5 + uv[:, 0] * (width - 1)) / atlas_width
    uv[:, 1] = (.5 + uv[:, 1] * (height - 1)) / height
    face_y = mesh.triangles_center[:, 1]
    normals = mesh.face_normals
    cap = (face_y > DISPLAY_HEIGHT - .5) & (normals[:, 1] > .52)
    rim_faces = np.zeros(len(face_y), dtype=bool)
    depth = DISPLAY_HEIGHT - y
    ramp = np.ones((height, 1, 1))
    if mouth is not None:
        face_xz = mesh.triangles_center[:, [0, 2]] - mouth.center
        cap = _cavity_faces(mesh, mouth)
        if rim_color is not None:
            across_rim = np.linalg.norm(face_xz / mouth.outer, axis=1)
            rim_faces = ((face_y > DISPLAY_HEIGHT - .45) & (normals[:, 1] > .12)
                         & (across_rim >= .875) & (across_rim <= 1.12))
            cap &= ~rim_faces
        throat = max(1, DISPLAY_HEIGHT - mouth.floor)
        floor_tone = recipe.cavity_floor_tone
        ramp = (floor_tone + (1 - floor_tone) * np.exp(-np.linspace(0, 1, height) * 3.3))[:, None, None]
        depth = depth / throat
    else:
        # The engine can leave an irregular, shallow recess without a
        # confirmed opening. Keep color projection off its upward floor.
        near_top = (y > DISPLAY_HEIGHT - 1.4)
        if near_top.sum() >= 8:
            rim = mesh.vertices[near_top][:, [0, 2]]
            p10, p90 = np.percentile(rim, [10, 90], axis=0)
            center = (p10 + p90) / 2
            extent = np.maximum((p90 - p10) / 2, .2)
            relative = (mesh.triangles_center[:, [0, 2]] - center) / extent
            cap |= ((face_y > DISPLAY_HEIGHT - 2.4) & (normals[:, 1] > .58)
                    & ((relative**2).sum(axis=1) < 1.08))
        depth = np.clip(depth / 3.6, 0, 1)

    # Use the same undecorated material on the unseen base so the front
    # ornament does not converge into spokes across the bottom.
    bottom = (face_y < DISPLAY_HEIGHT * recipe.bottom_plain_cut) & (normals[:, 1] < -.66)
    foot = mesh.vertices[(y < DISPLAY_HEIGHT * .035)][:, [0, 2]]
    if len(foot) >= 8:
        lo, hi = np.percentile(foot, [2, 98], axis=0)
        radius = np.maximum((hi - lo) / 2, .01)
        radial_vector = mesh.triangles_center[:, [0, 2]] - (hi + lo) / 2
        radial = np.linalg.norm(radial_vector / radius, axis=1)
        outward = (normals[:, [0, 2]] * radial_vector).sum(axis=1) / np.maximum(
            np.linalg.norm(radial_vector, axis=1), 1e-8,
        )
        bottom |= (face_y < DISPLAY_HEIGHT * .075) & (radial < .89) & (normals[:, 1] < -.51)
        bottom &= (outward < .20) | ((radial < .90) & (normals[:, 1] < -.94))
    # Pick nearby glaze without imprinting the vessel's exterior patterns inside.
    neutral = foreground[chroma <= np.quantile(chroma, .35)]
    foot_color = tuple(np.percentile(neutral, 65, axis=0).astype(int))
    shade = np.median(body[photo_y:photo_y * 2, photo_width // 3:2 * photo_width // 3], axis=(0, 1))
    lip = Image.fromarray(body[photo_y // 2:photo_y + 2]).resize((chart_width, 1), Image.Resampling.BOX)
    near_rim = np.exp(-np.linspace(0, 1, height) * 15)[:, None, None]
    gradient = (shade + (np.asarray(lip) - shade) * near_rim) * ramp
    if mouth is not None:
        gradient = np.broadcast_to(np.asarray(foot_color) * ramp, (height, chart_width, 3))
        if pale_opening:
            # Only the photographed upper rim receives a neutral glaze blend.
            # The body retains its separately recovered relief.
            clean = np.asarray(exterior, dtype=np.float32)
            reference = np.median(clean[round(.21 * height):round(.26 * height)], axis=(0, 1))
            blend = np.clip((.26 - np.arange(height) / height) / .14, 0, 1)
            blend = blend**2 * (3 - 2 * blend)
            exterior = Image.fromarray(np.uint8(np.rint(clean + (reference - clean) * blend[:, None, None])))
    atlas = Image.new("RGB", (atlas_width, height))
    atlas.paste(exterior)
    atlas.paste(exterior.crop((1, 0, gutter + 1, height)), (width, 0))
    atlas.paste(Image.fromarray(np.round(gradient).astype(np.uint8)), (chart_start, 0))
    # Give the recessed underside its own neutral texels, independent of cavity depth.
    atlas.paste(foot_color, (chart_start + chart_width - 16, 0, handle_start, height))
    if handle_width:
        attachment = detail_photo if detail_photo is not None else surface.atlas
        if brighten:
            attachment = _lift_painted_glaze(attachment, lower_shadow=lower_shadow)
        if painted_front:
            attachment = _painted_front_chart(attachment, surface, recipe.sharpen_amount)
        if sparse_ear_glaze:
            attachment = _soften_ear_roots(attachment, surface, handle_band, recipe.ear_root_blend if configured else .85)
        atlas.paste(attachment.resize((handle_width, height), Image.Resampling.LANCZOS), (handle_start, 0))
    gold = np.clip((np.linspace(0, 1, rim_width) - .58) / .08, 0, 1)
    if rim_color is not None:
        stroke = np.asarray(foot_color) + (np.asarray(rim_color) - foot_color) * gold[:, None]
        rim_chart = Image.fromarray(np.rint(stroke[None, :, :]).astype(np.uint8))
        atlas.paste(rim_chart.resize((rim_width, height), Image.Resampling.NEAREST), (rim_start, 0))

    faces = outer.faces.copy()
    isolated = cap & ~bottom
    indices, reverse = np.unique(mesh.faces[isolated], return_inverse=True)
    faces[isolated] = len(outer.vertices) + reverse.reshape(-1, 3)
    inner_uv = np.column_stack([
        (chart_start + .5 + np.clip(x[indices] / surface.width + .5, 0, 1) * (chart_width - 18)) / atlas.width,
        (.5 + (1 - np.clip(depth[indices], 0, 1)) * (height - 1)) / height,
    ])
    vertices = [outer.vertices, mesh.vertices[indices]]
    coords = [uv, inner_uv]
    lighting = [outer.vertex_normals, mesh.vertex_normals[indices]]
    base_indices, reverse = np.unique(mesh.faces[bottom], return_inverse=True)
    faces[bottom] = len(outer.vertices) + len(indices) + reverse.reshape(-1, 3)
    vertices.append(mesh.vertices[base_indices])
    lighting.append(mesh.vertex_normals[base_indices])
    coords.append(np.tile([(handle_start - 8) / atlas_width, .5], (len(base_indices), 1)))
    if handle_width:
        face_x, _, face_z = mesh.triangles_center.T
        source_x = (face_x / surface.width + .5) * (photo_width - 1)
        ix = np.clip(np.rint(source_x).astype(int), 0, photo_width - 1)
        iy = np.clip(np.rint((1 - face_y / DISPLAY_HEIGHT) * (photo_height - 1)).astype(int),
                     0, photo_height - 1)
        photographed = surface.mask[iy, ix]
        front = np.zeros(len(face_x), dtype=bool)
        if painted_front or relief_front:
            # Within this angle the wrapped projection agrees with photo x/y.
            # Map straight to the registered image, avoiding its angular resample.
            heading = np.cos(2 * np.pi * angle)[mesh.faces].mean(axis=1)
            front = (heading >= np.cos(np.radians(recipe.front_direct_angle_deg))) & photographed
            if relief_front:
                front &= face_y < DISPLAY_HEIGHT * .79
        if handle_band is not None:
            lo, hi, weight = handle_band.at_height(face_y)
            ear = ((source_x < lo) | (source_x > hi)) & (weight > .60)
            ear &= abs(face_z) < handle_band.thickness + .4
            front |= ear | ((weight > .02) & (face_z > 0) & photographed)
        front &= ~(isolated | bottom | rim_faces)
        attached, reverse = np.unique(mesh.faces[front], return_inverse=True)
        faces[front] = len(outer.vertices) + len(indices) + len(base_indices) + reverse.reshape(-1, 3)
        vertices.append(mesh.vertices[attached])
        lighting.append(mesh.vertex_normals[attached])
        coords.append(np.column_stack([
            (handle_start + .5 + np.clip(x[attached] / surface.width + .5, 0, 1)
             * (handle_width - 1)) / atlas.width,
            (.5 + np.clip(y[attached] / DISPLAY_HEIGHT, 0, 1) * (height - 1)) / height,
        ]))
    if rim_faces.any():
        rim_indices, reverse = np.unique(mesh.faces[rim_faces], return_inverse=True)
        faces[rim_faces] = sum(len(chunk) for chunk in vertices) + reverse.reshape(-1, 3)
        vertices.append(mesh.vertices[rim_indices])
        lighting.append(mesh.vertex_normals[rim_indices])
        positions = (mesh.vertices[rim_indices][:, [0, 2]] - mouth.center) / mouth.outer
        radii = np.linalg.norm(positions, axis=1)
        bins = 96
        azimuth = np.mod(np.arctan2(positions[:, 1], positions[:, 0]), 2 * np.pi) * bins / (2 * np.pi)
        crest = np.full(bins, -np.inf)
        np.maximum.at(crest, np.rint(azimuth).astype(int) % bins, radii)
        occupied = np.flatnonzero(np.isfinite(crest))
        outer_rim = np.interp(azimuth, occupied, crest[occupied], period=bins)
        offset = np.clip((radii - outer_rim + .145) / .15, 0, 1)
        coords.append(np.column_stack([(rim_start + .5 + offset * (rim_width - 1)) / atlas_width,
                                       np.full(len(offset), .5)]))
    textured = trimesh.Trimesh(vertices=np.vstack(vertices), faces=faces, process=False)
    used = np.unique(faces)
    textured.remove_unreferenced_vertices()
    textured.vertex_normals = np.vstack(lighting)[used]
    # Pass RGB directly. The GLB writer otherwise re-encodes JPEG with default chroma subsampling.
    textured = attach_photo_texture(textured, atlas, np.vstack(coords)[used])
    textured.visual.material.name = "Photographic ceramic glaze"
    material = textured.visual.material
    material.roughnessFactor = .44
    if rim_faces.any():
        # glTF packs roughness in green and metalness in blue. Keep the
        # porcelain dielectric while giving just the gold edge a response.
        packed = Image.new('RGB', (atlas_width, 32), (255, 112, 0))
        packed.paste((255, 130, 0), (chart_start, 0, chart_start + chart_width, 32))
        rim_response = np.column_stack([np.full(rim_width, 255), 130 - 47 * gold, 76 * gold])
        packed.paste(Image.fromarray(np.rint(rim_response[None, :, :]).astype(np.uint8)).resize(
            (rim_width, 32), Image.Resampling.NEAREST,
        ), (rim_start, 0))
        material.metallicRoughnessTexture = packed.resize((max(256, atlas_width // 3), 32), Image.Resampling.BOX)
        material.roughnessFactor = material.metallicFactor = 1.
    if sparse_ear_glaze:
        textured = _blend_ear_projection(textured, surface, handle_band, attachment)
    return textured
