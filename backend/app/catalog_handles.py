"""Photo landmarks and volumetric reconstruction of the catalog's sculpted handles."""
from dataclasses import dataclass

import numpy as np
import trimesh
from PIL import Image, ImageDraw, ImageOps
from scipy.ndimage import binary_fill_holes, distance_transform_edt, gaussian_filter, gaussian_filter1d
from skimage.measure import marching_cubes

from .catalog_mouths import calibrated_rim, foot_section, interior_floor, interior_radius, rim_section
from .config import DISPLAY_HEIGHT


@dataclass(frozen=True)
class Handle:
    outline: tuple
    thickness: float
    depth: tuple
    opening: tuple = ()
    mirrored: bool = False
    side_opening: tuple = ()


# Landmarks in the same resized source photos used by FrontSurface. Depth and
# hidden shoulder contours are estimates in source-pixel units.
CATALOG_HANDLES = {
    'cma-111799': {
        'foot': ((760, 292, 522), (767, 292, 520), (778, 292, 522), (790, 292, 519)),
        'shoulder': ((172, 272, 526), (184, 270, 528), (223, 269, 529), (233, 264, 535),
                     (245, 237, 566), (267, 206, 598), (291, 184, 621)),
        'handles': (
            Handle(((215, 278), (227, 250), (230, 223), (244, 204), (268, 194),
                    (289, 199), (304, 211), (305, 233), (293, 247), (273, 258),
                    (267, 275), (249, 286), (226, 291)), 18,
                   ((194, 57), (220, 104), (239, 125), (264, 138), (291, 141)),
                   ((267, 235), (272, 227), (287, 220), (289, 224), (286, 234),
                    (278, 247), (273, 253), (269, 247)), mirrored=True),
            Handle(((476, 230), (481, 213), (494, 202), (511, 200), (532, 195),
                    (546, 203), (557, 223), (563, 246), (555, 265), (554, 287),
                    (541, 299), (518, 292), (510, 279), (506, 260), (487, 247)), 18,
                   ((195, 57), (220, 104), (240, 125), (266, 140), (299, 143)),
                   ((493, 225), (499, 223), (506, 229), (512, 239), (511, 250),
                    (505, 247), (499, 240), (494, 234)), mirrored=True),
        ),
    },
    'cma-137198': {
        'shoulder': ((308, 277, 631), (328, 255, 653), (347, 233, 675),
                     (375, 213, 692), (402, 198, 707), (426, 192, 711)),
        'handles': (
            Handle(((162, 342), (179, 323), (202, 315), (237, 312), (257, 329),
                    (260, 350), (240, 376), (222, 405), (186, 402), (164, 379)),
                   32, ((310, 13), (353, 19), (403, 26))),
            Handle(((641, 335), (663, 312), (688, 308), (717, 317), (728, 334),
                    (740, 347), (740, 377), (723, 391), (701, 403), (679, 378), (655, 354)),
                   32, ((307, 13), (353, 19), (405, 26))),
        ),
        'recesses': ((185, 374, 45, 9, 11, 16), (714, 362, 44, 9, 10, 16)),
    },
    'cma-140187': {
        'shoulder': ((280, 288, 401), (311, 287, 403), (353, 285, 411),
                     (380, 277, 419), (410, 266, 431), (447, 253, 444),
                     (478, 239, 453), (512, 223, 472), (544, 213, 483)),
        'handles': (
            Handle(((225, 293), (244, 287), (275, 290), (301, 305), (296, 339),
                    (290, 371), (280, 407), (263, 430), (233, 434), (209, 410),
                    (205, 370), (214, 335)), 22, ((280, 0), (430, 0))),
            Handle(((386, 304), (412, 292), (457, 286), (470, 296), (475, 330),
                    (486, 370), (485, 409), (461, 432), (440, 432), (422, 409),
                    (407, 373), (399, 338)), 22, ((280, 0), (432, 0))),
            Handle(((257, 378), (270, 367), (284, 374), (291, 400), (280, 429),
                    (267, 456), (252, 493), (223, 518), (209, 498), (222, 445)),
                   33, ((370, 17), (398, 31), (443, 45), (475, 52), (518, 60)),
                   side_opening=(443, 50, 14)),
            Handle(((410, 374), (424, 372), (435, 384), (455, 422), (477, 463),
                    (482, 498), (470, 515), (447, 497), (430, 460), (417, 422), (405, 395)),
                   33, ((370, 17), (398, 31), (443, 45), (475, 52), (518, 60)),
                   side_opening=(443, 49, 14)),
        ),
        'keep_photo_openings': True,
    },
    'cma-93946': {
        'shoulder': ((186, 264, 414), (206, 269, 409), (230, 270, 406),
                     (260, 270, 405), (282, 267, 407), (305, 264, 409),
                     (327, 259, 414), (348, 255, 419)),
        'handles': (
            Handle(((225, 243), (234, 224), (231, 198), (254, 190), (273, 196),
                    (280, 230), (277, 273), (279, 304), (267, 343), (249, 347),
                    (237, 319), (228, 282), (222, 260)), 12, ((190, 0), (347, 0)),
                   opening=((242, 293), (252, 293), (254, 302), (248, 309),
                            (242, 304))),
            Handle(((397, 196), (435, 193), (448, 216), (437, 230), (450, 247),
                    (451, 281), (443, 315), (441, 345), (414, 348), (399, 331),
                    (394, 280), (398, 237)), 12, ((193, 0), (348, 0)),
                   opening=((422, 294), (431, 293), (434, 301), (430, 306),
                            (423, 307), (420, 301))),
        ),
        'keep_photo_openings': True,
    },
    'cma-119577': {
        'shoulder': ((214, 327, 610), (232, 310, 642), (250, 276, 701),
                     (275, 227, 735), (307, 205, 753), (340, 188, 769),
                     (370, 178, 778)),
        'handles': (
            Handle(((113, 230), (165, 235), (204, 246), (241, 255), (247, 285),
                    (219, 322), (188, 320), (148, 299), (113, 278)),
                   38, ((231, 0), (280, 16), (321, 41))),
        ),
    },
}


def polygon_mask(points, shape, left, top, step=1):
    mask = Image.new('1', (shape[1], shape[0]))
    xy = [((x - left) / step, (y - top) / step) for x, y in points]
    ImageDraw.Draw(mask).polygon(xy, fill=1)
    return np.array(mask)


def prepare_catalog_surface(image, spec, *, encode_texture=True):
    from .front_surface import FrontSurface
    from .photo_surface import segment_photo

    if not spec or 'foot' not in spec:
        return FrontSurface(image, encode_texture=encode_texture)
    # Recover the shadowed ceramic above the foot using its photographed contour.
    image = ImageOps.exif_transpose(image).convert('RGB')
    image.thumbnail((1024, 1536))
    mask = segment_photo(image, keep_openings=True)
    row, left, right = np.asarray(spec['foot']).T
    outline = list(zip(left, row)) + list(zip(right[::-1], row[::-1]))
    mask |= polygon_mask(outline, mask.shape, 0, 0)
    return FrontSurface(image, mask, encode_texture=encode_texture)


def build_catalog_handle_mesh(surface, spec, mouth, *, device='cpu', high_detail=False, foot=None):
    """Fuse the outer wall, attachments and interior in a signed distance field."""
    left, top, right, bottom = surface.projection['sourceBounds']
    # Slender pieces have less surface area per voxel and need denser sampling.
    if high_detail:
        resolution = 432 if (right - left) / (bottom - top) < .55 else 352
    else:
        resolution = 320
    step = (bottom - top) / resolution
    reference_step = (bottom - top) / 320
    x = left + np.arange(-2, int(np.ceil((right - left) / step)) + 3) * step
    y = top + np.arange(-2, resolution + 3) * step
    source_rows = np.clip(np.rint(y - top).astype(int), 0, surface.mask.shape[0] - 1)
    source_columns = np.clip(np.rint(x - left).astype(int), 0, surface.mask.shape[1] - 1)
    silhouette = surface.mask[np.ix_(source_rows, source_columns)].copy()
    silhouette[:2] = silhouette[-2:] = False
    silhouette[:, :2] = silhouette[:, -2:] = False

    occupied = np.flatnonzero(silhouette.any(axis=1))
    edges = np.array([x[np.flatnonzero(silhouette[row])[[0, -1]]] for row in occupied])
    outer_left, outer_right = (np.interp(y, y[occupied], edge) for edge in edges.T)
    levels, inner_left, inner_right = np.asarray(spec['shoulder']).T
    shoulder = (y >= levels[0]) & (y <= levels[-1])
    outer_left[shoulder] = np.interp(y[shoulder], levels, inner_left)
    outer_right[shoulder] = np.interp(y[shoulder], levels, inner_right)
    section_sigma = 1.5 * reference_step / step
    outer_left, outer_right = calibrated_rim(
        y, gaussian_filter1d(outer_left, section_sigma),
        gaussian_filter1d(outer_right, section_sigma), top, mouth,
    )
    center = (outer_right + outer_left) / 2
    radius = (outer_right - outer_left) / 2
    if mouth.profile:
        center, radius = rim_section(y, center, radius, top, mouth)
    if foot:
        center, radius = foot_section(y, center, radius, bottom, foot)
    extent = int(np.ceil(radius.max() / step)) + 2
    z = np.arange(-extent, extent + 1, dtype=np.float32) * step
    volume = _catalog_handle_field(
        x, y, z, center, radius, silhouette, spec, mouth,
        top=top, bottom=bottom, step=step, reference_step=reference_step, device=device,
    )
    vertices, faces, _, _ = marching_cubes(volume, level=reference_step * .07, allow_degenerate=False)
    yy, xx, zz = vertices.T
    factor = DISPLAY_HEIGHT / (bottom - top)
    points = np.column_stack([
        (x[0] + xx * step - (left + right) / 2) * factor,
        (yy.max() - yy) * DISPLAY_HEIGHT / np.ptp(yy),
        (zz - extent) * step * factor,
    ])
    mesh = trimesh.Trimesh(vertices=points, faces=faces)
    parts = mesh.split(only_watertight=False)
    mesh = max(parts, key=lambda part: len(part.faces))
    mesh.fix_normals()
    return mesh


def _attachment_footprints(silhouette, handles, x, y, step, keep_photo_openings):
    solid = binary_fill_holes(silhouette)
    photo_openings = solid & ~silhouette
    for handle in handles:
        footprint = solid & polygon_mask(handle.outline, solid.shape, x[0], y[0], step)
        if keep_photo_openings:
            footprint &= ~photo_openings
        if handle.opening:
            footprint &= ~polygon_mask(handle.opening, solid.shape, x[0], y[0], step)

        rows, columns = np.where(footprint)
        if not rows.size:
            continue
        region = np.s_[rows.min()-1:rows.max()+2, columns.min()-1:columns.max()+2]
        mask = footprint[region]
        distance = (distance_transform_edt(mask) - distance_transform_edt(~mask)) * step
        stations, centers = np.asarray(handle.depth).T
        depth = np.interp(y[region[0]], stations, centers)
        yield handle, region, distance, depth


def _catalog_handle_field(x, y, z, center, radius, silhouette, spec, mouth, *,
                          top, bottom, step, reference_step, device):
    if device == 'cpu':
        arrays = np

        def array(data):
            return np.asarray(data, dtype=np.float32)
    else:
        import torch
        arrays = torch

        def array(data):
            return torch.as_tensor(data, device=device, dtype=torch.float32)

    dx = array(x[None, :] - center[:, None])
    x_device, y_device, z_device = (array(axis) for axis in (x, y, z))
    zero = array(0)
    radial = arrays.hypot(dx[:, :, None], z_device[None, None, :])
    volume = array(radius)[:, None, None] - radial
    slab = arrays.minimum(y_device - top, bottom - y_device)
    arrays.minimum(volume, slab[:, None, None], out=volume)

    for handle, region, distance, depth in _attachment_footprints(
        silhouette, spec['handles'], x, y, step, spec.get('keep_photo_openings'),
    ):
        distance = array(distance)
        thickness = arrays.minimum(
            arrays.sqrt(arrays.maximum(distance, zero) * handle.thickness), array(handle.thickness),
        )
        handle_axis = arrays.abs(z_device) if handle.mirrored else z_device
        dz = handle_axis[None, :] - array(depth)[:, None]
        attached = arrays.minimum(
            thickness[:, :, None] - arrays.abs(dz[:, None, :]),
            (distance - step / 2)[:, :, None],
        )
        if handle.side_opening:
            middle, vertical, horizontal = handle.side_opening
            opening = arrays.hypot((y_device[region[0]] - middle)[:, None] / vertical, dz / horizontal)
            arrays.minimum(attached, (opening[:, None, :] - 1) * horizontal, out=attached)

        # Keep the joint radius in source-photo units as the grid becomes denser.
        local = volume[region]
        blend = array(reference_step * 2)
        rounding = arrays.maximum(blend - arrays.abs(local - attached), zero)
        rounding = arrays.square(rounding) / (4 * blend)
        arrays.maximum(local, attached, out=local)
        local += rounding

    for px, py, pz, rx, ry, rz in spec.get('recesses', ()):
        start = np.searchsorted(y, py - ry, side='right')
        stop = np.searchsorted(y, py + ry, side='left')
        shape = arrays.square((x_device[None, :, None] - px) / rx)
        shape = shape + arrays.square((y_device[start:stop, None, None] - py) / ry)
        shape = shape + arrays.square((z_device[None, None, :] - pz) / rz)
        local = volume[start:stop]
        arrays.minimum(local, (arrays.sqrt(shape) - 1) * rx, out=local)

    if mouth.opening:
        floor = interior_floor(top, bottom, mouth)
        inner = array(interior_radius(np.maximum(y - top, 0), radius, mouth))
        # Reuse the radial grid for the complement of the cavity.
        radial -= inner[:, None, None]
        arrays.maximum(radial, (y_device - floor)[:, None, None], out=radial)
        arrays.minimum(volume, radial, out=volume)
    del radial

    sigma = .8 * reference_step / step
    if device == 'cpu':
        gaussian_filter(volume, sigma, output=volume)
        return volume
    return _smooth_cuda_field(volume, sigma).cpu().numpy()


def _smooth_cuda_field(volume, sigma):
    """Apply a separable Gaussian with reflected edges and one scratch volume."""
    import torch

    radius = int(4 * sigma + .5)
    weights = np.exp(-.5 * (np.arange(-radius, radius + 1) / sigma) ** 2)
    weights /= weights.sum()
    scratch = torch.empty_like(volume)
    for axis in range(volume.ndim):
        source = volume.movedim(axis, 0)
        target = scratch.movedim(axis, 0)
        target.copy_(source).mul_(float(weights[radius]))
        for shift, weight in enumerate(weights[radius+1:], start=1):
            alpha = float(weight)
            target[shift:].add_(source[:-shift], alpha=alpha)
            target[:-shift].add_(source[shift:], alpha=alpha)
            target[:shift].add_(source[:shift].flip((0,)), alpha=alpha)
            target[-shift:].add_(source[-shift:].flip((0,)), alpha=alpha)
        volume, scratch = scratch, volume
    return volume
