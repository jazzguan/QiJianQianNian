"""Register photographic views against a mesh and bake visibility-weighted glaze."""
import cv2
import numpy as np
import trimesh
from PIL import Image
from scipy.ndimage import distance_transform_edt, map_coordinates

from .image_purifier import open_reference, usable_reference
from .raster import CAMERAS, Orthographic, rasterize, triangle_fragments
from .upload_surface import prepare_recipe_photo


def _profile(mask):
    y, x = np.nonzero(mask)
    if len(x) < 8:
        raise ValueError('参考视角没有有效轮廓')
    coordinates = np.column_stack((x, y)).astype(float)
    center = coordinates.mean(axis=0)
    _, axes = np.linalg.eigh(np.cov(coordinates.T))
    projected = (coordinates - center) @ axes
    extent = np.ptp(np.percentile(projected, [1, 99], axis=0), axis=0)
    return center, axes, np.maximum(extent, 1.)


def _registered(rgb, mask, depth, anchor):
    size = depth.shape[0]
    silhouette = np.isfinite(depth)
    source_center, _, extent = _profile(mask)
    target_center, axes, target_extent = _profile(silhouette)
    ratio = target_extent.max() / extent.max()
    # Initial scale reconciles image resolution and framing. Only the subsequent
    # principal-axis adjustment may stretch the object, bounded to twelve percent.
    yy, xx = np.nonzero(mask)
    source_extent = np.ptp(np.percentile((np.column_stack((xx, yy)) - source_center) @ axes,
                                         [1, 99], axis=0), axis=0)
    adjustment = np.clip(target_extent / np.maximum(source_extent * ratio, 1), .88, 1.12)
    matrix = axes @ np.diag(ratio * adjustment) @ axes.T
    warp = np.column_stack((matrix, target_center - matrix @ source_center))
    matched = cv2.warpAffine(mask.astype('uint8'), warp, (size, size), flags=cv2.INTER_NEAREST) > 0
    iou = np.count_nonzero(matched & silhouette) / max(np.count_nonzero(matched | silhouette), 1)
    safe = distance_transform_edt(mask)
    nearest = distance_transform_edt(~mask, return_distances=False, return_indices=True)
    rgb = rgb[tuple(nearest)]
    if anchor is not None:
        rgb = _match_glaze(rgb, mask, anchor)
    pixels = cv2.warpAffine(rgb, warp, (size, size), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    feather = cv2.warpAffine(np.clip(safe / max(2., max(mask.shape) * .015), 0, 1).astype(np.float32),
                             warp, (size, size), flags=cv2.INTER_LINEAR)
    return pixels, feather, iou


def _glaze_stats(lab, mask):
    values = lab[mask]
    low, high = np.percentile(values[:, 0], [20, 84])
    glaze = values[(values[:, 0] >= low) & (values[:, 0] <= high)]
    return glaze.mean(axis=0), glaze.std(axis=0)


def _match_glaze(rgb, mask, anchor):
    lab = cv2.cvtColor(np.float32(rgb) / 255., cv2.COLOR_RGB2Lab)
    mean, dev = _glaze_stats(lab, mask)
    anchor_mean, anchor_dev = anchor
    ratio = np.clip(anchor_dev / np.maximum(dev, 1.), .78, 1.22)
    shift = np.clip(anchor_mean - mean, [-18, -10, -10], [18, 10, 10])
    adjusted = lab + .55 * ((lab - mean) * (ratio - 1.) + shift)
    return np.uint8(np.clip(cv2.cvtColor(adjusted.astype(np.float32), cv2.COLOR_Lab2RGB) * 255, 0, 255))


def _views(parts, surface, front_photo, views, metadata):
    bounds = np.asarray([np.min([part.bounds[0] for part in parts], axis=0),
                         np.max([part.bounds[1] for part in parts], axis=0)])
    size = 768
    scale = (size - 40) / np.ptp(bounds, axis=0).max()
    front = np.asarray(front_photo.convert('RGB'))
    mask = np.asarray(Image.fromarray(surface.mask).resize(front_photo.size, Image.Resampling.NEAREST))
    anchor = _glaze_stats(cv2.cvtColor(np.float32(front) / 255., cv2.COLOR_RGB2Lab), mask)
    refs = {'front': (front, mask)}
    for angle, data in views.items():
        meta = metadata.get(angle, {})
        if not usable_reference(meta, texture=True):
            continue
        if angle in CAMERAS and angle not in {'front', 'bottom'}:
            pixels = np.asarray(open_reference(data))
            refs[angle] = (pixels[..., :3], pixels[..., 3] > 128)
    calibrated, warnings = {}, []
    for angle, (pixels, mask) in refs.items():
        camera = Orthographic(angle, bounds.mean(axis=0), scale, size)
        depth, *_ = rasterize(parts, camera)
        try:
            colors, feather, iou = _registered(pixels, mask, depth, None if angle == 'front' else anchor)
        except ValueError:
            warnings.append(f'{angle} 视角无法配准')
            continue
        meta = metadata.get(angle, {})
        real = meta.get('source') == 'real_photo'
        priority = 2.5 if angle == 'front' else (1.5 if real else 1.)
        if angle != 'front' and iou < .72:
            priority *= min(.35, max(0., (iou - .40) / .32))
            warnings.append(f'{angle} 视角轮廓 IoU {iou:.2f}，已降低融合权重')
        calibrated[angle] = (camera, depth, colors, feather, priority)
    return calibrated, warnings


def _sample_view(points, normals, entry, exponent, angle_floor=0.):
    camera, depth, colors, feather, priority = entry
    x, y, z = camera.project(points).T
    coordinates = np.vstack((y - .5, x - .5))
    edge = map_coordinates(feather, coordinates, order=1, mode='constant')
    facing = np.clip((camera.facing(normals) - angle_floor) / (1. - angle_floor), 0, 1)
    # Floor sampling matches the pixel-center raster. A small tolerance accounts for slopes.
    ix = np.clip(np.floor(x).astype(int), 0, camera.size - 1)
    iy = np.clip(np.floor(y).astype(int), 0, camera.size - 1)
    visible = np.isfinite(depth[iy, ix]) & (z >= depth[iy, ix] - 2.8 / camera.scale)
    rgb = np.column_stack([map_coordinates(colors[..., c], coordinates, order=1, output=np.float32)
                           for c in range(3)])
    return rgb, priority * facing ** exponent * edge * visible


def _update_texture(part, calibrated, neutral, recipe, *, lock=False, preserve_unsupported=False):
    material = getattr(part.visual, 'material', None)
    texture = getattr(material, 'baseColorTexture', None)
    uv = getattr(part.visual, 'uv', None)
    if texture is None or uv is None:
        return False
    raw = np.asarray(texture.convert('RGBA' if lock or preserve_unsupported else 'RGB'))
    height, width = raw.shape[:2]
    colors = raw.copy().reshape(-1, raw.shape[2])
    coverage = np.zeros(height * width, dtype=np.float32)
    blocked = np.zeros(height * width, dtype=bool)
    updated = colors[:, :3].copy()
    uv = np.asarray(uv[part.faces]).copy()
    if not lock and not preserve_unsupported:
        # Leave the existing wrapped seam's extension intact outside the atlas.
        uv = np.clip(uv, 0., 1.)
    uv_screen = uv * [width, -height] + [0, height]
    neutral = np.asarray(neutral, dtype=float)
    for pixels, faces, bary in triangle_fragments(uv_screen, width, height):
        points = np.einsum('ij,ijk->ik', bary, part.triangles[faces])
        normals = np.einsum('ij,ijk->ik', bary, part.vertex_normals[part.faces[faces]])
        if lock:
            rgb, weights = _sample_view(points, normals, calibrated['front'], 1.,
                                        np.cos(np.radians(recipe.front_direct_angle_deg + 25)))
            facing = calibrated['front'][0].facing(normals)
            blocked[pixels[facing < .12]] = True
            weights = np.clip(weights, 0, 1)
        else:
            total = np.zeros(len(points))
            rgb = np.zeros((len(points), 3))
            for entry in calibrated.values():
                sample, weight = _sample_view(points, normals, entry, 4.)
                total += weight
                rgb += sample * weight[:, None]
            supported = total > .025
            rgb[supported] /= total[supported, None]
            cavity = (points[:, 1] > part.bounds[0, 1] + .55 * part.extents[1]) & (normals[:, 1] > .12)
            rgb[~supported] = neutral * np.where(cavity[~supported], recipe.cavity_floor_tone, 1.)[:, None]
            # Neutral glaze fills unseen surfaces. Feather the transition to the atlas seam.
            weights = np.where(supported, np.clip(total * 5, .25, 1.), 0. if preserve_unsupported else .18)
        order = np.lexsort((-weights, pixels))
        keys, first = np.unique(pixels[order], return_index=True)
        best = order[first]
        better = weights[best] > coverage[keys]
        best, keys = best[better], keys[better]
        coverage[keys] = weights[best]
        updated[keys] = np.uint8(np.clip(np.rint(rgb[best]), 0, 255))
    coverage[blocked] = 0.
    if not coverage.any():
        return False
    alpha = coverage[:, None]
    if (lock or preserve_unsupported) and material.baseColorFactor is not None:
        factor = trimesh.visual.color.to_float(material.baseColorFactor[:3])
        linear = trimesh.visual.color.srgb_to_linear(updated)
        updated = np.clip(trimesh.visual.color.linear_to_srgb(linear / np.maximum(factor, 1e-4)) * 255,
                          0, 255)
    colors[:, :3] = np.uint8(np.rint(colors[:, :3] * (1 - alpha) + updated * alpha))
    material.baseColorTexture = Image.fromarray(colors.reshape(raw.shape))
    return True


def apply_multiview_texture(mesh, front_surface, detail_photo, views, recipe, *, metadata=None, repaired_parts=()):
    """Bake into the local model's seam-aware UV atlas and retain its glaze response."""
    textured = mesh.copy()
    front = prepare_recipe_photo(detail_photo or front_surface.atlas, front_surface, recipe)
    calibrated, warnings = _views([textured], front_surface, front, views, metadata or {})
    neutral = np.median(np.asarray(front_surface.atlas)[front_surface.mask], axis=0)
    _update_texture(textured, calibrated, neutral, recipe)
    material = textured.visual.material
    if material.metallicRoughnessTexture is None:
        size = material.baseColorTexture.size
        material.metallicRoughnessTexture = Image.new('RGB', (max(1, size[0] // 4), max(1, size[1] // 4)),
                                                     (255, 112, 0))
        material.metallicFactor = material.roughnessFactor = 1.
    from .upload_surface import apply_repaired_part_texture

    return apply_repaired_part_texture(textured, front_surface, repaired_parts, projected_views=calibrated), warnings


def rebake_reference_views(scene, surface, detail_photo, views, recipe, metadata, angles):
    """Transfer selected external views to the locked model's existing PBR UVs."""
    from .mouth_cavity import geometry_parts

    parts = geometry_parts(scene)
    calibrated, warnings = _views(parts, surface, detail_photo, views, metadata)
    calibrated = {angle: calibrated[angle] for angle in angles if angle in calibrated}
    neutral = np.median(np.asarray(surface.atlas)[surface.mask], axis=0)
    changed = False
    for part in parts:
        changed |= _update_texture(part, calibrated, neutral, recipe, preserve_unsupported=True)
    if not changed:
        raise ValueError('指定参考图没有可回贴的可见 UV 区域')
    return trimesh.Scene(parts), warnings


def lock_front_detail(scene, surface, detail_photo, recipe):
    """Update only front-visible base-color texels of the original PBR UV atlas."""
    parts = [part for part in scene.dump() if isinstance(part, trimesh.Trimesh) and len(part.faces)]
    calibrated, _ = _views(parts, surface, detail_photo or surface.atlas, {}, {})
    if 'front' not in calibrated:
        raise ValueError('原照与三维网格无法完成正面配准')
    changed = False
    for part in parts:
        changed |= _update_texture(part, calibrated, None, recipe, lock=True)
    if not changed:
        raise ValueError('云端模型没有可安全回贴的正面 UV 区域')
    return trimesh.Scene(parts)
