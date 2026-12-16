"""Wrap photographed motifs around estimated sides without averaging whole motifs."""
import io
from dataclasses import dataclass

import numpy as np
import trimesh
from PIL import Image
from scipy.ndimage import distance_transform_edt, gaussian_filter, gaussian_filter1d, map_coordinates

from .catalog_mouths import calibrated_rim, exterior_source_rows, interior_floor, interior_radius, mouth_sections
from .config import DISPLAY_HEIGHT
from .photo_surface import apply_photo_texture, attach_photo_texture


CATALOG_TEXTURE_VERSION = 10


@dataclass(frozen=True)
class PaleGlaze:
    painted: bool = False
    smooth_wall: bool = False


# Curated by the visible ground glaze in the source photographs. Painted
# objects use the light ground as evidence of lighting and retain pigment.
CATALOG_PALE_GLAZES = {
    'cma-111799': PaleGlaze(smooth_wall=True),
    'cma-284746': PaleGlaze(smooth_wall=True),
    'cma-119681': PaleGlaze(painted=True),
    'cma-134979': PaleGlaze(),  # Keep the photographed horizontal ridges.
    'cma-153286': PaleGlaze(painted=True),
    'cma-311692': PaleGlaze(smooth_wall=True),
    'cma-149955': PaleGlaze(painted=True),
    'cma-137198': PaleGlaze(painted=True),
    'cma-140187': PaleGlaze(painted=True),
    'cma-140168': PaleGlaze(smooth_wall=True),
    'cma-76524': PaleGlaze(smooth_wall=True),
    'cma-94798': PaleGlaze(),  # Keep the narrow band between the two lobes.
    'cma-154732': PaleGlaze(painted=True),
    'cma-84460': PaleGlaze(painted=True),
    'cma-94847': PaleGlaze(),
}


def catalog_texture_version(mouth, spec=None, pale_glaze=None):
    if pale_glaze is not None:
        return 16
    if spec and spec.get('plain_glaze_texture'):
        return 14
    return 11 if mouth and mouth.profile else CATALOG_TEXTURE_VERSION


def _overlap_weight(first, second, entering):
    """Follow a low-disagreement seam in each overlap and feather only its edge."""
    height, width = first.shape[:2]
    columns = np.arange(width)
    delta = np.mean(np.abs(first - second), axis=2)
    center = (columns - (width - 1) / 2) / width
    cost = gaussian_filter(delta, (2, 1)) + 38 * center**2
    backtrack = np.zeros((height, width), dtype=np.int8)
    score = cost[0]
    for row in range(1, height):
        candidates = np.stack([
            np.r_[np.inf, score[:-1] + 1.2],
            score,
            np.r_[score[1:] + 1.2, np.inf],
        ])
        step = candidates.argmin(axis=0)
        backtrack[row] = step - 1
        score = cost[row] + candidates[step, columns]
    seam = np.empty(height, dtype=int)
    seam[-1] = score.argmin()
    for row in range(height - 1, 0, -1):
        seam[row - 1] = seam[row] + backtrack[row, seam[row]]
    offset = columns[None, :] - seam[:, None]
    weight = np.clip(.5 + (offset if entering else -offset) / 7, 0, 1)
    weight[:, 0] = 0 if entering else 1
    weight[:, -1] = 1 if entering else 0
    return weight[:, :, None]


def _row_extents(surface, spec):
    mask = surface.mask
    _, top, _, _ = surface.projection['sourceBounds']
    rows, columns = np.where(mask)
    rows_present = np.unique(rows)
    left = np.full(mask.shape[0], mask.shape[1])
    right = np.full(mask.shape[0], -1)
    np.minimum.at(left, rows, columns)
    np.maximum.at(right, rows, columns)
    y = np.arange(mask.shape[0])
    left = np.interp(y, rows_present, left[rows_present])
    right = np.interp(y, rows_present, right[rows_present])
    if spec:
        origin = surface.projection['sourceBounds'][0]
        levels, body_left, body_right = np.asarray(spec['shoulder']).T
        covered = (y + top >= levels[0]) & (y + top <= levels[-1])
        left[covered] = np.interp(y[covered] + top, levels, body_left) - origin
        right[covered] = np.interp(y[covered] + top, levels, body_right) - origin
    return left, right


def _plain_glaze_sources(surface, spec, mouth):
    """Recover turquoise glaze from the lit photograph for this catalog texture."""
    from .catalog_handles import polygon_mask

    pixels = np.asarray(surface.atlas, dtype=np.float32)
    height, width = surface.mask.shape
    left, top, _, _ = surface.projection['sourceBounds']
    rows, cols = np.ogrid[:height, :width]
    edge_left, edge_right = _row_extents(surface, spec)
    center = ((edge_left + edge_right) / 2)[:, None]
    radius = ((edge_right - edge_left) / 2)[:, None]
    chroma = pixels[:, :, 1] - pixels[:, :, 0]
    rim_depth = rows + top - mouth.front_row
    wall = surface.mask & (np.abs(cols - center) < .76 * radius) & (chroma > 22) & (rim_depth > 1)
    reference_band = wall & (np.abs(cols - center) < .38 * radius) & (rows > .53 * height) & (rows < .88 * height)
    reference = np.median(pixels[reference_band], axis=0)

    # Keep only small-scale color variation in the albedo. Remove coherent row
    # shadows before they are stretched into a ring by the angular projection.
    support = gaussian_filter(wall.astype(np.float32), 4)
    local_color = gaussian_filter(pixels * wall[:, :, None], (4, 4, 0)) / np.maximum(support[:, :, None], 1e-6)
    detail = np.clip(pixels - local_color, -10, 10)
    core = wall & (np.abs(cols - center) < .55 * radius)
    row_bias = (detail * core[:, :, None]).sum(axis=1) / np.maximum(core.sum(axis=1)[:, None], 1)
    clearance = np.clip(distance_transform_edt(wall) / 6, 0, 1)
    exterior = reference + np.clip(detail - row_bias[:, None], -8, 8) * (.84 * clearance[:, :, None])

    # Transfer the warm lip separately from the photographic shadow under it.
    warmth = pixels[:, :, 0] - pixels[:, :, 2]
    lip = surface.mask & (np.abs(rim_depth) <= 4) & (warmth > 7) & (pixels[:, :, 1] > 65)
    rim_samples = lip & (np.abs(rim_depth) <= 1) & (np.abs(cols - center) < .72 * radius)
    if rim_samples.any():
        rim_color = np.median(pixels[rim_samples], axis=0)
        variation = np.clip(pixels - rim_color, -22, 26) * lip[:, :, None]
        lip_weight = .90 * np.exp(-.5 * (rim_depth / 1.15)**2)
        exterior += (rim_color + .32 * variation - exterior) * lip_weight[:, :, None]

    # Fill each chart from its own ceramic pixels, giving the joins the same
    # base glaze as the wall. The shape and lighting supply the relief contrast.
    attachment = exterior.copy()
    for handle in spec['handles']:
        footprint = polygon_mask(handle.outline, surface.mask.shape, left, top)
        ceramic = footprint & surface.mask & (chroma > 29) & (pixels[:, :, 1] >= 61)
        if ceramic.any():
            support = gaussian_filter(ceramic.astype(np.float32), 3)
            local_color = gaussian_filter(pixels * ceramic[:, :, None], (3, 3, 0)) / np.maximum(support[:, :, None], 1e-6)
            relief = np.clip(pixels - local_color, -13, 13)
            nearest = distance_transform_edt(~ceramic, return_distances=False, return_indices=True)
            attachment[footprint] = reference + relief[tuple(nearest[:, footprint])] * .65
    attachment = Image.fromarray(np.clip(np.rint(attachment), 0, 255).astype(np.uint8))
    return exterior, attachment, reference


def _pale_glaze_source(surface, spec, mouth, profile):
    """Reduce horizontal lighting variation without taking away a row's original detail."""
    pixels = np.asarray(surface.atlas, dtype=np.float32)
    height, width = surface.mask.shape
    top = surface.projection['sourceBounds'][1]
    left, right = _row_extents(surface, spec)
    rows, cols = np.ogrid[:height, :width]
    center = ((left + right) / 2)[:, None]
    radius = np.maximum((right - left) / 2, 1)[:, None]
    lateral = np.abs(cols - center) / radius
    reliable = surface.mask & (lateral < .83)
    mid = reliable & (lateral < .58)
    light = pixels @ np.array([.2126, .7152, .0722], dtype=np.float32)
    row_light = np.full(height, np.nan, dtype=np.float32)
    for row in np.flatnonzero(mid.any(axis=1)):
        row_light[row] = np.quantile(light[row, mid[row]], .78 if profile.painted else .53)
    known = np.flatnonzero(np.isfinite(row_light))
    reference = np.interp(np.arange(height), known, row_light[known])
    weights = reliable * np.clip((reference[:, None] + 34 - light) / 21, .04, 1)
    if profile.painted:
        # Dark pigment has little influence on the estimated illumination.
        weights *= np.clip((light - reference[:, None] + 29) / 29, .015, 1)
    sigma = (max(8, height * .023), max(8, width * .067))
    support = gaussian_filter(weights, sigma)
    field = gaussian_filter(light * weights, sigma) / np.maximum(support, 1e-6)
    center_field = (field * mid).sum(axis=1) / np.maximum(mid.sum(axis=1), 1)
    center_field = np.interp(np.arange(height), known, center_field[known])
    target = gaussian_filter1d(center_field, sigma[0] * .65)
    adjustment = np.clip(target[:, None] - field, -21, 72)
    adjustment *= np.clip(support * 11, 0, 1)
    collar = np.clip((rows + top - mouth.front_row - 3) / max(10, .024 * height), 0, 1)
    foot = np.clip((height - 1 - rows) / max(5, .026 * height), 0, 1)
    fade = collar * foot
    adjustment *= fade**2 * (3 - 2 * fade)
    if profile.painted:
        # Let dark strokes share the lighting correction in proportion to their
        # luminance so they keep their separation from the underlying glaze.
        adjustment *= np.clip(light / np.maximum(reference[:, None], 40), .32, 1) * .88
    return np.clip(pixels + adjustment[:, :, None], 0, 255)


def angular_photo_atlas(surface, spec=None, size=1536, mouth=None, *,
                        side_slope=.0075, side_bounds=None, side_limit=.96, pixels=None,
                        inset_flanks=False, preserve_painted_seams=False):
    original_pixels = np.asarray(surface.atlas, dtype=np.float32) if pixels is None or preserve_painted_seams else None
    if pixels is None:
        pixels = original_pixels
    photo_height = pixels.shape[0]
    left, right = _row_extents(surface, spec)
    depth = np.linspace(0, photo_height - 1, size)
    row = depth
    if mouth:
        top = surface.projection['sourceBounds'][1]
        row = exterior_source_rows(row + top, top, mouth) - top
    center = np.interp(row, np.arange(photo_height), (left + right) / 2)[:, None]
    radius = np.interp(row, np.arange(photo_height), (right - left) / 2)[:, None]
    if mouth and mouth.profile:
        # Top rows in the photo include the shoulder at either end of the lip.
        # Sample inside the measured neck width until the neck reaches the body.
        sections, neck_centers, neck_radii = mouth_sections(surface, mouth)
        weight = np.clip((42 - depth) / 27, 0, 1)[:, None]
        weight = weight**2 * (3 - 2 * weight)
        origin = surface.projection['sourceBounds'][0]
        lip_center = np.interp(depth + top, sections, neck_centers)[:, None] - origin
        lip_radius = np.interp(depth + top, sections, neck_radii)[:, None] * .97
        center += (lip_center - center) * weight
        radius += (np.minimum(lip_radius, radius) - radius) * weight
    def sample(fraction, midpoint=center, half_width=radius, *, source=pixels):
        if inset_flanks:
            lateral = np.abs(fraction)
            # Retain the central photo mapping and steer tangent rays inside
            # the ceramic before they pick up the dark silhouette boundary.
            inset = .20 * (np.maximum(lateral - .52, 0) / .48)**2
            fraction = fraction - np.sign(fraction) * inset
        x = midpoint + half_width * fraction
        y = np.broadcast_to(row[:, None], x.shape)
        return np.stack([
            map_coordinates(channel, [y, x], order=1, mode='nearest')
            for channel in np.moveaxis(source, -1, 0)
        ], axis=-1)

    angles = np.linspace(0, 360, size)
    projection = np.sin(np.radians(angles))
    atlas = sample(projection)
    side_center, side_radius = center, radius
    if side_bounds is not None:
        inner_left, inner_right = [np.interp(row, np.arange(photo_height), edge)[:, None]
                                   for edge in side_bounds.T]
        side_center = (inner_left + inner_right) * .5
        side_radius = (inner_right - inner_left) * .5
    for middle, direction in ((90, 1), (270, -1)):
        offset = angles - middle
        side = np.flatnonzero(np.abs(offset) <= 43)
        front = offset[side] < -19
        rear = offset[side] > 19
        # One continuous photograph strip crosses each side. Its detail is
        # sampled at a steady rate, even at the point tangent to the camera.
        side_projection = direction * np.minimum(side_limit, .67 + side_slope * offset[side])
        patch = sample(side_projection, side_center, side_radius)
        original = atlas[:, side]
        seam_original, seam_patch = original, patch
        if preserve_painted_seams:
            seam_original = sample(projection[side], source=original_pixels)
            seam_patch = sample(side_projection, side_center, side_radius, source=original_pixels)
        original_low = gaussian_filter(original, (7, 10, 0))
        patch_low = gaussian_filter(patch, (7, 10, 0))
        for overlap, entering in ((front, True), (rear, False)):
            a, b = original[:, overlap], patch[:, overlap]
            pattern_weight = _overlap_weight(seam_original[:, overlap], seam_patch[:, overlap], entering)
            tone_weight = np.linspace(0, 1, a.shape[1])[None, :, None]
            tone_weight = tone_weight**2 * (3 - 2 * tone_weight)
            if not entering:
                tone_weight = 1 - tone_weight
            a_low, b_low = original_low[:, overlap], patch_low[:, overlap]
            detail = a - a_low + (b - b_low - a + a_low) * pattern_weight
            patch[:, overlap] = a_low + (b_low - a_low) * tone_weight + detail
        atlas[:, side] = patch
    return Image.fromarray(np.clip(np.rint(atlas), 0, 255).astype(np.uint8))


def smooth_plain_glaze_normals(mesh, surface, spec):
    """Shade the round wall from smoothed horizontal sections of the existing mesh."""
    x, y, z = mesh.vertices.T
    rows = (1 - y / DISPLAY_HEIGHT) * (surface.mask.shape[0] - 1)
    left, right = _row_extents(surface, spec)
    center = gaussian_filter1d((left + right - (surface.mask.shape[1] - 1)) / 2, 12)
    center_x = np.interp(rows, np.arange(len(center)), center) * DISPLAY_HEIGHT / (len(center) - 1)
    radial_x = x - center_x
    radius = np.maximum(np.hypot(radial_x, z), 1e-6)
    radial = np.column_stack((radial_x / radius, np.zeros_like(y), z / radius))
    # Weld the normal calculation across UV splits, as the viewer does for GLBs
    # without an explicit normal attribute.
    positions, welded = np.unique(np.rint(mesh.vertices * 1e5), axis=0, return_inverse=True)
    normal_sums = np.zeros_like(positions)
    for corner in mesh.faces.T:
        np.add.at(normal_sums, welded[corner], mesh.triangles_cross)
    original = trimesh.util.unitize(normal_sums)[welded]
    exterior = np.einsum('ij,ij->i', radial, original) > .45
    levels = np.linspace(0, DISPLAY_HEIGHT, 121)
    profile = np.full(len(levels), np.nan)
    for index, level in enumerate(levels):
        band = exterior & (np.abs(y - level) < .21)
        if band.any():
            profile[index] = np.median(radius[band])
    good = np.isfinite(profile)
    slope = gaussian_filter1d(np.interp(levels, levels[good], profile[good]), 3.0, order=1) / (levels[1] - levels[0])
    radial[:, 1] = -np.interp(y, levels, slope)
    polished = trimesh.util.unitize(radial)
    # Blend back to the measured normals at the foot, neck and handle relief.
    blend = np.clip((y - 1.1) / 1.7, 0, 1) * np.clip((20.4 - y) / 2.1, 0, 1)
    blend = (blend**2 * (3 - 2 * blend) * exterior)[:, None]
    mesh.vertex_normals = trimesh.util.unitize(original + (polished - original) * blend)


def texture_catalog_mesh(mesh, surface, spec=None, *, size=1536, mouth=None, pale_glaze=None):
    """Use separate texture charts for the exterior, attachments and inside."""
    atlas = catalog_atlas(surface, spec, size=size, mouth=mouth, pale_glaze=pale_glaze)
    if spec or mouth:
        mouth_start = size + size // 2 + (size // 2 if spec else 0)
        mesh = _texture_charts(mesh, surface, spec, mouth, atlas, size, size // 2, mouth_start)
    if (spec and spec.get('plain_glaze_texture')) or (pale_glaze and pale_glaze.smooth_wall):
        smooth_plain_glaze_normals(mesh, surface, spec)
    return attach_photo_texture(mesh, atlas, mesh.visual.uv)


def catalog_atlas(surface, spec=None, *, size=1536, mouth=None, pale_glaze=None):
    attachment = surface.atlas
    neutral_glaze = None
    if spec and spec.get('plain_glaze_texture'):
        pixels, attachment, neutral_glaze = _plain_glaze_sources(surface, spec, mouth)
        left, right = _row_extents(surface, spec)
        inset = (right - left) * .15
        angular = angular_photo_atlas(surface, spec, size, mouth, pixels=pixels,
                                      side_bounds=np.column_stack((left + inset, right - inset)))
    elif pale_glaze is not None:
        pixels = _pale_glaze_source(surface, spec, mouth, pale_glaze)
        angular = angular_photo_atlas(surface, spec, size, mouth, pixels=pixels,
                                      inset_flanks=not pale_glaze.painted,
                                      preserve_painted_seams=pale_glaze.painted)
        if spec:
            attachment = Image.fromarray(np.rint(pixels).astype(np.uint8))
    else:
        angular = angular_photo_atlas(surface, spec, size, mouth)
    if not spec and not mouth:
        atlas = angular
    else:
        # Angular seam UVs can extend beyond one revolution on duplicated faces.
        # Repeat that part of the texture before starting the attachment chart.
        gutter = size // 2
        attachment_width = size // 2 if spec else 0
        mouth_strip = _mouth_texture(angular, mouth, surface, neutral_glaze) if mouth else None
        mouth_start = size + gutter + attachment_width
        atlas = Image.new('RGB', (mouth_start + (mouth_strip.width if mouth_strip else 0), size))
        atlas.paste(angular)
        atlas.paste(angular.crop((1, 0, gutter + 1, size)), (size, 0))
        if spec:
            inset = attachment.resize((attachment_width, size), Image.Resampling.LANCZOS)
            atlas.paste(inset, (size + gutter, 0))
        if mouth_strip:
            atlas.paste(mouth_strip, (mouth_start, 0))
    buffer = io.BytesIO()
    atlas.save(buffer, format='JPEG', quality=95, subsampling=0)
    return Image.open(io.BytesIO(buffer.getvalue()))


def _mouth_texture(angular, mouth, surface, neutral_glaze=None):
    """Continue the photo's lip colors over the rim and shade the estimated cavity."""
    pixels = np.asarray(angular, dtype=np.float32)
    size = angular.height
    width = size // 3
    rim = np.asarray(angular.crop((0, 0, size, 4)).resize((width, 1), Image.Resampling.BOX))[0]
    glaze = np.median(pixels[:max(4, size // 140)], axis=(0, 1))
    left, top, _, bottom = surface.projection['sourceBounds']
    if mouth.inner_row:
        center = (mouth.left + mouth.right) // 2 - left
        span = mouth.opening // 6
        row = mouth.inner_row - top
        glaze = np.median(np.asarray(surface.atlas)[row:row + 2, center - span:center + span], axis=(0, 1))
    depth = np.linspace(0, 1, size)[:, None, None]
    if neutral_glaze is not None:
        glaze = .30 * glaze + .70 * neutral_glaze
        lip = np.exp(-depth * 76)
        shade = .46 + .54 * np.exp(-depth * 4.5)
        color = (glaze + (rim[None, :, :] - glaze) * lip) * shade
    elif mouth.profile:
        depth *= interior_floor(top, bottom, mouth) - top
        lip = np.exp(-(np.maximum(depth - 2, 0) / 7)**1.5)
        shade = .44 + .56 * np.exp(-depth / 112)
        color = (glaze + (rim[None, :, :] - glaze) * lip) * shade
    elif mouth.opening:
        lip = np.exp(-depth * 45)
        shade = .14 + .86 * np.exp(-depth * (3.5 + .9 * (bottom - top) / mouth.opening))
        color = (glaze + (rim[None, :, :] - glaze) * lip) * shade
    else:
        color = np.broadcast_to(glaze, (size, width, 3)).copy()
    rng = np.random.default_rng(mouth.left)
    grain = gaussian_filter(rng.normal(0, 1, (size, width)), (.85, .85))
    color += grain[:, :, None] * (2.2 if mouth.opening else 5)
    image = np.clip(np.rint(color), 0, 255).astype(np.uint8)
    return Image.fromarray(np.concatenate([image, image[:, 1:width // 2 + 4]], axis=1))


def _texture_charts(mesh, surface, spec, mouth, atlas, size, gutter, mouth_start):
    from .catalog_handles import polygon_mask

    left, top, right, bottom = surface.projection['sourceBounds']
    width = right - left
    scale = (bottom - top) / DISPLAY_HEIGHT
    x, y, z = mesh.vertices.T
    px = x * scale + (left + right) / 2
    py = bottom - y * scale
    row_left, row_right = _row_extents(surface, spec)
    rows = np.arange(top, bottom + 1)
    if mouth and mouth.profile:
        rows, centers, radii = mouth_sections(surface, mouth)
        row_left, row_right = centers - radii - left, centers + radii - left
    elif mouth:
        rim_left, rim_right = calibrated_rim(rows, row_left + left, row_right + left, top, mouth)
        row_left, row_right = rim_left - left, rim_right - left
    center = np.interp(py, rows, (row_left + row_right) / 2) + left
    body = apply_photo_texture(mesh, atlas, center_x=(center - (left + right) / 2) / scale)

    face_x, face_y, face_z = np.column_stack([px, py, z * scale])[mesh.faces].mean(axis=1).T
    ix = np.clip(np.rint(face_x - left).astype(int), 0, width)
    iy = np.clip(np.rint(face_y - top).astype(int), 0, bottom - top)
    attachment = np.zeros(len(mesh.faces), dtype=bool)
    for handle in spec['handles'] if spec else ():
        footprint = polygon_mask(handle.outline, surface.mask.shape, left, top)
        ys, depth = np.asarray(handle.depth).T
        mid = np.interp(face_y, ys, depth)
        distance = np.abs((np.abs(face_z) if handle.mirrored else face_z) - mid)
        attachment |= footprint[iy, ix] & (distance <= handle.thickness + 2)

    # Duplicate only the vertices whose faces move to a different chart.
    faces = body.faces.copy()
    uv = body.visual.uv.copy()
    uv[:, 0] = (uv[:, 0] * (size - 1) + .5) / atlas.width
    uv[:, 1] = (uv[:, 1] * (atlas.height - 1) + .5) / atlas.height
    indices, inverse = np.unique(mesh.faces[attachment], return_inverse=True)
    faces[attachment] = len(body.vertices) + inverse.reshape(-1, 3)
    u = np.clip((px[indices] - left) / width, 0, 1)
    v = np.clip(y[indices] / DISPLAY_HEIGHT, 0, 1)
    direct = np.column_stack([
        (size + gutter + .5 + u * (size // 2 - 1)) / atlas.width,
        (.5 + v * (atlas.height - 1)) / atlas.height,
    ])
    normals = mesh.vertex_normals
    vertices = [body.vertices, mesh.vertices[indices]]
    chart_uvs = [uv, direct]
    chart_normals = [body.vertex_normals, normals[indices]]

    if mouth:
        face_center = np.interp(face_y, rows, (row_left + row_right) / 2) + left
        radial_x = face_x - face_center
        radial = np.hypot(radial_x, face_z)
        normal = mesh.face_normals
        outward = (normal[:, 0] * radial_x + normal[:, 2] * face_z) / np.maximum(radial, .01)
        exterior_radius = np.interp(face_y, rows, (row_right - row_left) / 2)
        floor = interior_floor(top, bottom, mouth)
        rim = (face_y < top + max(2.7, scale * .16)) & (normal[:, 1] > .45)
        inner_radius = interior_radius(np.maximum(face_y - top, 0), exterior_radius, mouth)
        inner_wall = (face_y <= floor + 3) & (radial < exterior_radius + 3) & (outward < -.06)
        inner_base = (np.abs(face_y - floor) <= scale * .43) & (normal[:, 1] > .32) & (
            radial < inner_radius + scale * .18
        )
        select = (rim | ((inner_wall | inner_base) if mouth.opening else False)) & ~attachment
        inner_vertices, reverse = np.unique(body.faces[select], return_inverse=True)
        faces[select] = len(body.vertices) + len(indices) + reverse.reshape(-1, 3)
        strip_u = body.visual.uv[inner_vertices, 0]
        strip_v = np.clip((body.vertices[inner_vertices, 1] * scale - (bottom - floor))
                          / (floor - top), 0, 1)
        chart_uvs.append(np.column_stack([
            (mouth_start + .5 + strip_u * (size // 3 - 1)) / atlas.width,
            (.5 + strip_v * (size - 1)) / atlas.height,
        ]))
        vertices.append(body.vertices[inner_vertices])
        chart_normals.append(body.vertex_normals[inner_vertices])

    textured = trimesh.Trimesh(vertices=np.vstack(vertices), faces=faces, process=False)
    textured.remove_unreferenced_vertices()
    # UV splits retain smooth ceramic normals even where the texture chart changes.
    used = np.unique(faces)
    textured.vertex_normals = np.vstack(chart_normals)[used]
    return attach_photo_texture(textured, atlas, np.vstack(chart_uvs)[used])
