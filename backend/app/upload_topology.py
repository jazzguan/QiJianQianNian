"""Recover upper attachments and openings with evidence from the upload."""
from dataclasses import dataclass

import cv2
import numpy as np
import trimesh
from scipy.ndimage import gaussian_filter
from skimage.measure import marching_cubes

from .config import DISPLAY_HEIGHT
from .quality import section_width_profile
from .upload_body import photo_profile
from .upload_handles import find_handle_holes, photographed_handle_band, trim_handle_copies
from .upload_surface import find_opening


@dataclass(frozen=True)
class Lip:
    center: float
    radius: float
    status: str


def photo_lip(surface):
    """Estimate lip position and only classify clearly visible mouth features."""
    mask = surface.mask
    h, w = mask.shape
    upper = mask[:max(8, round(h * .16))]
    occupied = np.flatnonzero(upper.any(axis=1))
    left, right = np.array([np.flatnonzero(upper[y])[[0, -1]] for y in occupied]).T
    width = right - left
    head = occupied <= max(6, round(h * .028))
    lip_width = float(np.percentile(width[head], 80))
    usable = head & (width >= .85 * lip_width)
    center = float(np.median((left[usable] + right[usable]) / 2))
    status = "unknown"
    if lip_width >= 18:
        # Look for a continuous dark interior between the back and front rim,
        # not a single dark paint line on the outside of the neck.
        gray = np.asarray(surface.atlas, dtype=np.float32).mean(axis=2)
        x1, x2 = np.clip(np.rint(center + np.array([-.31, .31]) * lip_width).astype(int), 0, w)
        strip = gray[:min(len(upper), max(10, round(lip_width * .28))), x1:x2]
        band = np.median(strip, axis=1)
        dark_row = int(np.argmin(band))
        step = max(2, round(lip_width * .016))
        rear = band[:max(0, dark_row - step)]
        front = band[dark_row + step:]
        if rear.size and front.size and dark_row < .22 * lip_width:
            dark = strip[dark_row - step // 2:dark_row + step // 2 + 1]
            light = min(np.percentile(rear, 80), np.percentile(front, 80))
            if light - band[dark_row] >= 32 and np.mean(dark < light - 22) >= .82:
                status = "open"

        if status == "unknown":
            # A projecting lid widens towards its lower edge before stepping
            # back into the neck. Require both the flare and the step.
            for row in range(max(9, round(.055 * h)), round(.115 * h)):
                cap = width[(occupied >= row - 4) & (occupied < row)]
                neck = width[(occupied >= row + 2) & (occupied <= row + max(7, .016 * h))]
                if cap.size >= 3 and neck.size >= 4 and np.median(cap) > 1.18 * lip_width:
                    if np.median(neck) < .86 * np.median(cap):
                        status = "covered"
                        break
    factor = surface.width / (w - 1)
    return Lip((center - (w - 1) / 2) * factor, lip_width * factor / 2, status)


def _handle_holes(surface, lip):
    mask = surface.mask
    center = (lip.center / surface.width + .5) * (mask.shape[1] - 1)
    return find_handle_holes(mask, center)


def frontal_coverage(mesh, shape, width, *, upper=None):
    """Rasterize geometry in the photograph's coordinate system."""
    h, w = shape
    upper = h if upper is None else upper
    projected = np.column_stack([
        (mesh.vertices[:, 0] / width + .5) * (w - 1),
        (1 - mesh.vertices[:, 1] / DISPLAY_HEIGHT) * (h - 1),
    ])
    triangles = np.rint(projected).astype(np.int32)[mesh.faces]
    covered = np.zeros((upper, w), dtype=np.uint8)
    for triangle in triangles[triangles[:, :, 1].min(axis=1) < upper]:
        cv2.fillConvexPoly(covered, triangle, 1)
    return covered.astype(bool)


def visible_handle_holes(mesh, surface, holes):
    """Count apertures that a frontal ray can actually pass through."""
    if not holes:
        return []
    upper = max(rows.max() for rows, _ in holes) + 1
    covered = frontal_coverage(mesh, surface.mask.shape, surface.width, upper=upper)
    return [bool(covered[rows, columns].mean() < .45) for rows, columns in holes]


def registered_handle_passages(mesh, surface, holes):
    """Match photo apertures to nearby clear rays in the front projection."""
    if not holes:
        return []
    h, w = surface.mask.shape
    covered = frontal_coverage(mesh, (h, w), surface.width)
    open_holes = find_handle_holes(covered, (w - 1) / 2)
    results = []
    for rows, columns in holes:
        if covered[rows, columns].mean() < .45:
            results.append(True)
            continue
        visible = False
        for y, x in open_holes:
            dy, dx = round(y.mean() - rows.mean()), round(x.mean() - columns.mean())
            if abs(dx) > .03 * w or abs(dy) > .025 * h or len(y) < .6 * len(rows):
                continue
            target_y, target_x = rows + dy, columns + dx
            if (target_y.min() >= 0 and target_y.max() < h and target_x.min() >= 0 and target_x.max() < w
                    and covered[target_y, target_x].mean() < .45):
                visible = True
                break
        results.append(visible)
    return results


def preview_preserves_openings(mesh, surface, handle_count, mouth_open):
    if handle_count:
        holes = _handle_holes(surface, photo_lip(surface))
        if sum(visible_handle_holes(mesh, surface, holes)) < handle_count:
            return False
    return not mouth_open or find_opening(mesh) is not None


def _signed(mask):
    mask = np.ascontiguousarray(mask, dtype=np.uint8)
    return cv2.distanceTransform(mask, cv2.DIST_L2, 5) - cv2.distanceTransform(1 - mask, cv2.DIST_L2, 5)


def _mesh_volume(mesh, x, y, z, step):
    """Rasterize horizontal mesh sections using even–odd crossing counts."""
    height = mesh.vertices[:, 1]
    edges_y = height[mesh.faces]
    lo, hi = edges_y.min(axis=1), edges_y.max(axis=1)
    shape = (len(y), len(x), len(z))
    field = np.empty(shape, dtype=np.float32)
    for row, level in enumerate(y):
        local = np.flatnonzero((lo < level) & (hi > level))
        if not len(local):
            field[row] = -step
            continue
        cuts = trimesh.intersections.mesh_plane(
            mesh, [0, 1, 0], [0, level, 0], local_faces=local, cached_dots=height - level,
        )[:, :, [0, 2]]
        start, end = cuts.transpose(1, 0, 2)
        crossed = ((start[:, 1] > z[:, None]) != (end[:, 1] > z[:, None]))
        columns, segments = np.where(crossed)
        line = cuts[segments]
        offset = (z[columns] - line[:, 0, 1]) / (line[:, 1, 1] - line[:, 0, 1])
        intersections = line[:, 0, 0] + offset * (line[:, 1, 0] - line[:, 0, 0])
        rows = np.clip(np.ceil((intersections - x[0]) / step).astype(int), 0, len(x))
        grid = np.zeros((len(x) + 1, len(z)), dtype=np.uint16)
        np.add.at(grid, (rows, columns), 1)
        mask = grid.cumsum(axis=0)[:-1] % 2
        field[row] = _signed(mask) * step
    return field


def _restore_handles(field, surface, holes, x, y, z, step):
    foreground = surface.mask
    h, w = foreground.shape
    image_x = (x / surface.width + .5) * (w - 1)
    image_y = (1 - y / DISPLAY_HEIGHT) * (h - 1)
    ix = np.rint(image_x).astype(int)
    iy = np.rint(image_y).astype(int)
    valid = (iy[:, None] >= 0) & (iy[:, None] < h) & (ix >= 0) & (ix < w)
    silhouette = valid & foreground[np.ix_(iy.clip(0, h - 1), ix.clip(0, w - 1))]
    outline = _signed(silhouette) * step
    for rows, columns in holes:
        pad = max(4, .60 * np.ptp(rows))
        y1, y2 = rows.min() - pad, rows.max() + pad * .65
        x1, x2 = columns.min() - pad * 1.5, columns.max() + pad * 1.5
        height = np.minimum(image_y - y1, y2 - image_y) * DISPLAY_HEIGHT / (h - 1)
        width = np.minimum(image_x - x1, x2 - image_x) * surface.width / (w - 1)
        area = np.minimum(height[:, None], width)
        # The photograph fixes the opening in x/y; the generated neck gives
        # the depth of the handle's plane.
        y_mid = np.argmin(abs(image_y - rows.mean()))
        z_active = z[(field[y_mid] > 0).any(axis=0)]
        depth_center = (z_active[0] + z_active[-1]) / 2 if z_active.size else 0
        radius = np.clip(.29 * np.ptp(rows) * DISPLAY_HEIGHT / (h - 1), .44, 1.30)
        tube = np.sqrt(np.maximum(outline, 0) * radius).clip(0, radius)
        attachment = np.minimum(np.minimum(outline, area)[:, :, None],
                                tube[:, :, None] - abs(z - depth_center))
        np.maximum(field, attachment, out=field)

        opening = np.zeros_like(foreground)
        opening[rows, columns] = True
        cut = valid & opening[np.ix_(iy.clip(0, h - 1), ix.clip(0, w - 1))]
        np.minimum(field, (-_signed(cut) * step)[:, :, None], out=field,
                   where=(area > 0)[:, :, None])


def _reshape_mouth(field, mesh, lip, mouth, status, x, y, z, step):
    height = mesh.vertices[:, 1]
    rim = mesh.vertices[height > DISPLAY_HEIGHT - .9]
    depth = DISPLAY_HEIGHT - y
    zlo, zhi = np.percentile(rim[:, 2], [1, 99])
    center_z = mouth.center[1] if mouth else (zhi + zlo) / 2
    z_radius = np.clip((zhi - zlo) / 2, .52 * lip.radius, 1.20 * lip.radius)
    distance = np.hypot((x[:, None] - lip.center) / lip.radius, (z - center_z) / z_radius)
    scale = min(lip.radius, z_radius)
    if status == "open":
        length = np.clip(2.65 * lip.radius, 2.7, 14)
        # Close small gaps at the rim without replacing the flare below it.
        collar_depth = np.clip(.17 * lip.radius, .68, 1.25)
        collar_radius = 1 - .22 * np.clip(depth / collar_depth, 0, 1)
        collar = np.minimum((collar_radius[:, None, None] - distance) * scale,
                            np.minimum(depth, collar_depth - depth)[:, None, None])
        np.maximum(field, collar, out=field)
        # A fixed-width bore can cut through a flared lip's narrower neck.
        # Fit a continuous bore to the actual section at every depth.
        sampled = np.flatnonzero((depth >= 1.6 * step) & (depth < length))
        if not sampled.size:
            return
        clearance = np.min(
            np.where(field[sampled] <= 0, distance[None, :, :], np.inf), axis=(1, 2),
        )
        max_radius = np.clip(clearance - max(.10, 2.3 * step / scale), 0, .89)
        constrictions = np.flatnonzero(max_radius[::-1] < .16)
        if constrictions.size and constrictions[0] > 0:
            length = min(length, depth[sampled[::-1][constrictions[0] - 1]])
        # Blur can enlarge a cross-section. Use the smoothed value only where
        # it narrows the bore, so it still stays within the measured wall.
        smoothed = np.minimum(max_radius, gaussian_filter(max_radius, 1.4))
        safe_radius = np.interp(depth, depth[sampled][::-1], smoothed[::-1], left=.88)
        inner = np.minimum(safe_radius, .88 * np.sqrt(
            np.maximum(1 - (np.maximum(depth, 0) / length)**2, 0),
        ))
        carve = np.minimum((inner[:, None, None] - distance) * scale,
                           (length - depth)[:, None, None])
        np.minimum(field, -carve, out=field)
    elif mouth is not None:
        rim_radius = min(.93, float(np.max(mouth.inner / mouth.outer)) + .14)
        fill = np.minimum((rim_radius - distance) * scale,
                          np.minimum(depth - step * .7, y - mouth.floor + .5)[:, None, None])
        np.maximum(field, fill, out=field)


def quick_handle_band(surface):
    lip = photo_lip(surface)
    center = (lip.center / surface.width + .5) * (surface.mask.shape[1] - 1)
    return photographed_handle_band(surface.mask, find_handle_holes(surface.mask, center), center)


def _fit_paired_ear_mesh(mesh, surface, band):
    """Keep the generated body and rebuild only the photographed pair of ears."""
    from .lathe_engine import _build_ear_mesh, _extract_body_and_attachments

    height, width = surface.mask.shape
    axis, radius, attachments = _extract_body_and_attachments(surface.mask)
    ears = _build_ear_mesh(attachments, width, height, (width - 1) / 2)
    if ears is None:
        return None
    if len(ears.faces) > 16000:
        reduced = ears.simplify_quadric_decimation(face_count=16000)
        if reduced.is_watertight and reduced.euler_number == ears.euler_number:
            ears = reduced

    vertices = mesh.vertices.copy()
    x, y, z = vertices.T
    rows = np.arange(height)
    photo_y = (1 - y / DISPLAY_HEIGHT) * (height - 1)
    _, _, weight = band.at_height(y)
    left, right = [np.interp(photo_y, rows, edge) for edge in photo_profile(surface).T]
    radius = np.interp(photo_y, rows, radius) * surface.width / (width - 1)
    center = (axis / (width - 1) - .5) * surface.width
    scale_x = np.clip(2 * radius / np.maximum(right - left, .05), .45, 1)
    x += weight * (center + (x - (left + right) / 2) * scale_x - x)
    depth = section_width_profile(mesh.vertices, 2)
    if depth is not None:
        section_depth = np.interp(y / DISPLAY_HEIGHT, *depth)
        scale_z = np.clip(2 * radius / np.maximum(section_depth, .05), .55, 1)
        z *= 1 - weight * (1 - scale_z)

    body = mesh.copy()
    body.vertices = vertices
    return trimesh.util.concatenate([body, ears])


def refine_upload_topology(mesh, surface, requested="auto", *, handle_band=None, target_faces=None, allow_ears=True):
    """Return the corrected mesh, mouth state/evidence, and count of photo openings."""
    lip = photo_lip(surface)
    mouth = find_opening(mesh)
    status = lip.status if requested == "auto" else requested
    evidence = "photo" if requested == "auto" else "user"
    if status == "unknown":
        evidence = "uncertain"
    holes = _handle_holes(surface, lip) if allow_ears else []
    present = visible_handle_holes(mesh, surface, holes)
    missing = [hole for hole, opened in zip(holes, present) if not opened]
    repair_mouth = lip.radius > .45 and (
        (status == "open" and mouth is None) or (status == "covered" and mouth is not None)
    )
    if status == "open" and lip.radius <= .45 and mouth is None:
        status, evidence = "unknown", "uncertain"
    if not missing and not repair_mouth and handle_band is None:
        return mesh, mouth, status, evidence, sum(present)

    def fallback():
        if missing and handle_band is not None:
            attached = _fit_paired_ear_mesh(mesh, surface, handle_band)
            if attached is not None and all(visible_handle_holes(attached, surface, holes)):
                kept_status = 'unknown' if repair_mouth else status
                kept_evidence = 'uncertain' if repair_mouth else evidence
                return attached, mouth, kept_status, kept_evidence, len(holes)
        return mesh, mouth, "unknown", "uncertain", sum(present)

    resolution = 540 if target_faces else 235
    step = max(.056 if target_faces else .137, mesh.extents.max() / resolution, surface.width / resolution)
    mn, mx = mesh.bounds
    x = np.arange(min(mn[0], -surface.width / 2) - 3 * step, max(mx[0], surface.width / 2) + 3 * step, step)
    y = np.arange(-2.5 * step, DISPLAY_HEIGHT + 3 * step, step)
    z = np.arange(mn[2] - 3 * step, mx[2] + 3 * step, step)
    # A lower face count keeps section rasterization predictable on fine meshes.
    proxy = mesh.simplify_quadric_decimation(face_count=65000) if len(mesh.faces) > 65000 else mesh
    if mesh.is_watertight and (not proxy.is_watertight or proxy.euler_number != mesh.euler_number):
        proxy = mesh
    field = _mesh_volume(proxy, x, y, z, step)
    if handle_band is not None:
        trim_handle_copies(field, handle_band, surface, x, y, z)
        _restore_handles(field, surface, holes, x, y, z, step)
    elif missing:
        _restore_handles(field, surface, missing, x, y, z, step)
    if repair_mouth:
        _reshape_mouth(field, mesh, lip, mouth, status, x, y, z, step)
    gaussian_filter(field, .66, output=field)
    if field.max() <= step * .07:
        return fallback()
    points, faces, _, _ = marching_cubes(field, level=step * .07, allow_degenerate=False)
    yy, xx, zz = points.T
    created = trimesh.Trimesh(
        vertices=np.column_stack([x[0] + xx * step, y[0] + yy * step, z[0] + zz * step]), faces=faces,
    )
    parts = created.split(only_watertight=False, repair=False)
    if not parts:
        return fallback()
    created = max(parts, key=lambda part: len(part.faces))
    if created.extents[1] < .90 * mesh.extents[1]:
        return fallback()
    created.fix_normals()
    created.vertices[:, 1] -= created.bounds[0, 1]
    created.vertices[:, 1] *= DISPLAY_HEIGHT / created.extents[1]
    target_faces = target_faces or (70000 if len(mesh.faces) < 65000 else 110000)
    if len(created.faces) > target_faces:
        trimmed = created.simplify_quadric_decimation(face_count=target_faces)
        if trimmed.is_watertight and trimmed.euler_number == created.euler_number:
            created = trimmed
    restored = sum(visible_handle_holes(created, surface, holes))
    # A new handle can add a through-hole. Explicit handle-band rebuilding can
    # also recover depth-wise holes already visible in the frontal projection.
    extra_holes = restored if handle_band is not None else max(0, restored - sum(present))
    damaged = mesh.is_watertight and created.euler_number < mesh.euler_number - 2 * extra_holes
    if not created.is_watertight or restored < sum(present) or damaged:
        return fallback()
    if missing and handle_band is not None and restored < len(holes):
        locally_repaired = fallback()
        if locally_repaired[4] > restored:
            return locally_repaired
    created_mouth = find_opening(created)
    if status != "unknown" and (created_mouth is not None) != (status == "open"):
        status, evidence = "unknown", "uncertain"
    return created, created_mouth, status, evidence, restored
