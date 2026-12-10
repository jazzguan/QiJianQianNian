"""Outline-based ceramic geometry and source-aware measurements."""
from __future__ import annotations

import io
import math
import re
from dataclasses import dataclass

import numpy as np
import trimesh
from PIL import Image, ImageOps
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import median_filter

from . import fingerprint
from .lathe_engine import (
    _build_ear_mesh, _detect_rim_perspective,
    _extract_body_and_attachments, _rotate_and_crop,
)
from .photo_surface import (
    attach_photo_texture, attach_wrapped_photo_texture, balance_glaze,
    inspect_glaze, photo_surface, remove_specular_highlights, segment_photo,
)


LEVELS = np.linspace(0.0, 1.0, 128)
EVIDENCE = {
    'photo': ('正面实拍', [49, 146, 114, 255]),
    'prior': ('对称补全', [77, 132, 202, 255]),
    'unobserved': ('推测区域', [227, 148, 65, 255]),
}


@dataclass
class Outline:
    radius: np.ndarray
    samples: np.ndarray
    image: Image.Image
    mask: np.ndarray
    attachments: np.ndarray
    axis: float
    tilt: float
    pitch: float | None
    pitch_corrected: bool
    visible_opening: bool
    inner_radius: float | None
    divisions: tuple[float, float]
    asymmetry: float


def image_from_bytes(data: bytes) -> Image.Image:
    with Image.open(io.BytesIO(data)) as decoded:
        if decoded.width * decoded.height > 25_000_000 or min(decoded.size) < 40:
            raise ValueError('请选择 40 像素以上、2500 万像素以内的图片')
        image = ImageOps.exif_transpose(decoded).copy()
    image.thumbnail((960, 1200))
    return image


def estimate_axis(mask):
    """RANSAC fit on rows with a single foreground span in the vessel body."""
    found = np.flatnonzero(mask.any(axis=1))
    if len(found) < 32:
        return 0.0
    region = found[round(len(found) * .19):round(len(found) * .86)]
    samples = []
    for y in region:
        boundaries = np.flatnonzero(np.diff(np.r_[False, mask[y], False]))
        if len(boundaries) == 2:
            samples.append((y, (boundaries[0] + boundaries[1] - 1) * .5, boundaries[1] - boundaries[0]))
    if len(samples) < 16:
        return 0.0
    y, middles, widths = np.asarray(samples).T
    separation = max(8, (y[-1] - y[0]) * .3)
    tolerance = max(1.5, float(np.median(widths) * .025))
    anchors = np.linspace(0, len(y) - 1, min(len(y), 12)).round().astype(int)
    best = np.zeros(len(y), dtype=bool)
    for a in anchors:
        for b in anchors:
            if y[b] - y[a] < separation:
                continue
            slope = (middles[b] - middles[a]) / (y[b] - y[a])
            residual = np.abs(middles - (middles[a] + slope * (y - y[a])))
            inliers = residual <= tolerance
            if inliers.sum() > best.sum():
                best = inliers
    if best.sum() < max(12, .52 * len(y)):
        return 0.0
    slope = np.polyfit(y[best], middles[best], 1)[0]
    angle = math.degrees(math.atan(slope))
    return float(angle) if .35 <= abs(angle) <= 14 else 0.0


def outline_from_image(image, *, mask=None, axis=True, pitch=True, smooth=True, rim=None, foot=None):
    """Read one body-width profile in units of image-derived vessel height."""
    if mask is None and 'A' in image.getbands():
        alpha = np.asarray(image.getchannel('A'))
        if 0.02 < (alpha < 128).mean() < 0.96:
            mask = alpha >= 128
    image = image.convert('RGB')
    if mask is None:
        mask = segment_photo(image, keep_openings=True)
    mask = np.asarray(mask, dtype=bool)
    if mask.shape != (image.height, image.width) or not 0.015 < mask.mean() < 0.96:
        raise ValueError('前景轮廓不完整，请选择器物完整、四周留白的照片')
    tilt = estimate_axis(mask) if axis else 0.0
    cropped, body, _ = _rotate_and_crop(image, mask, tilt)
    if min(cropped.size) < 32:
        raise ValueError('器物区域过小，请换一张更清晰的近侧视照片')
    center, filtered, attachments = _extract_body_and_attachments(body)
    widths = np.empty(len(body), dtype=float)
    fragmented = np.zeros(len(body), dtype=bool)
    for row, line in enumerate(body):
        bounds = np.flatnonzero(np.diff(np.r_[False, line, False]))
        widths[row] = (bounds[-1] - bounds[0]) / 2 if len(bounds) else filtered[row]
        fragmented[row] = len(bounds) > 2

    # Width spikes alone can be a real shoulder or foot. A visible gap is stronger evidence of an attachment.
    has_recognizable_attachment = (fragmented & attachments.any(axis=1)).sum() >= max(4, len(body) * .025)
    if has_recognizable_attachment:
        widths = np.where(attachments.any(axis=1), filtered, widths)
    else:
        attachments = np.zeros_like(body)
    if smooth:
        widths = median_filter(widths, size=3)
    pixels = np.asarray(cropped)
    has_rim, estimated_pitch, rim_row, inner_radius = _detect_rim_perspective(
        pixels, body, widths, inspect_glaze(pixels, body),
    )
    acceptable_pitch = has_rim and 2.0 <= estimated_pitch <= 35.0
    if pitch and not acceptable_pitch:
        # 1) 极顶部 6% 局部小口沿弧；2) 上宽下窄敞口碗/盘在俯拍时口沿椭圆可下探至 40% 高度，峰值后单调收窄
        top_cap = max(5, int(len(widths) * 0.06))
        peak_idx = int(np.argmax(widths[:top_cap]))
        bowl_cap = max(8, int(len(widths) * 0.42))
        bowl_peak = int(np.argmax(widths[:bowl_cap]))
        if 2 <= peak_idx < top_cap - 1 and widths[0] < widths[peak_idx] * 0.85 and widths[peak_idx + 1] <= widths[peak_idx]:
            rim_row = peak_idx
            estimated_pitch = math.degrees(math.asin(min(peak_idx / max(widths[peak_idx], 2.0), 0.55)))
            acceptable_pitch = 2.0 <= estimated_pitch <= 35.0
        elif (2 <= bowl_peak < bowl_cap - 2 and widths[0] < widths[bowl_peak] * 0.78
              and widths[min(len(widths) - 1, bowl_peak + max(4, int(len(widths) * 0.15)))] < widths[bowl_peak] * 0.90):
            rim_row = bowl_peak
            estimated_pitch = math.degrees(math.asin(min(bowl_peak / max(widths[bowl_peak], 2.0), 0.55)))
            acceptable_pitch = 2.0 <= estimated_pitch <= 35.0
    calculated_top = rim_row if pitch and acceptable_pitch and rim_row is not None else 0
    top = round(rim * (len(filtered) - 1)) if rim is not None else calculated_top

    # 俯拍时圆形底足前半弧会向下凸出约 r_foot * sin(pitch)，仅对这几行极底弧线做保守截除
    calculated_bottom = len(filtered) - 1
    if pitch and acceptable_pitch and foot is None:
        foot_ref_idx = max(0, len(widths) - max(4, int(len(widths) * 0.05)))
        foot_r = float(np.max(widths[foot_ref_idx:]))
        drop = int(round(foot_r * math.sin(math.radians(estimated_pitch)) * 0.85))
        if 1 <= drop < len(widths) * 0.12 and widths[-1] < widths[-1 - drop] * 0.90:
            calculated_bottom = len(widths) - 1 - drop

    bottom = round(foot * (len(filtered) - 1)) if foot is not None else calculated_bottom
    if bottom - top < 24 or bottom - top < 0.5 * len(filtered):
        raise ValueError('口沿与底部标记之间的高度过小，请重新标注')

    span = bottom - top
    correction = math.cos(math.radians(min(estimated_pitch, 34.0))) if pitch and acceptable_pitch else 1.0
    physical_pixel_height = span / correction
    heights = np.linspace(0.0, 1.0, span + 1)
    raw_radius = widths[top:bottom + 1][::-1] / physical_pixel_height
    radius = PchipInterpolator(heights, raw_radius)(LEVELS) if smooth else np.interp(LEVELS, heights, raw_radius)
    radius = np.maximum(radius, 0.001)
    left, right = [], []
    for line, remainder in zip(body[top:bottom + 1], attachments[top:bottom + 1]):
        xs = np.flatnonzero(line & ~remainder)
        if len(xs):
            left.append(center - xs[0])
            right.append(xs[-1] - center)
    imbalance = float(np.median(np.abs(np.asarray(left) - right)) / max(1.0, np.median(filtered))) if left else 1.0
    selected = cropped.crop((0, top, cropped.width, bottom + 1))
    selected_mask = body[top:bottom + 1]
    if correction != 1.0:
        height = round(physical_pixel_height) + 1
        selected = selected.resize((selected.width, height), Image.Resampling.BICUBIC)
        selection = np.linspace(top, bottom, height).round().astype(int)
        selected_mask = body[selection]
        selected_attachments = attachments[selection]
    else:
        selected_attachments = attachments[top:bottom + 1]
    return Outline(radius, np.column_stack((raw_radius, heights)), selected, selected_mask, selected_attachments,
                   center, tilt, estimated_pitch if has_rim else None, bool(pitch and acceptable_pitch),
                   bool(has_rim), inner_radius / physical_pixel_height if inner_radius is not None else None,
                   (top / (len(filtered) - 1), bottom / (len(filtered) - 1)), imbalance)


def _rows(radius, scale, evidence):
    return [{'y': round(float(y * scale), 5), 'r': round(float(r * scale), 5), 'evidence': evidence}
            for y, r in zip(LEVELS, radius)]


def pairs(points):
    return [[point['r'], point['y']] for point in points]


def normalize_pairs(points):
    values = np.asarray(points, dtype=float)
    if values.ndim != 2 or values.shape[1:] != (2,) or len(values) < 4 or not np.isfinite(values).all():
        raise ValueError('剖面至少需要四个有效的半径与高度坐标')
    levels = values[:, 1]
    levels, indexes = np.unique(levels, return_inverse=True)
    radius = np.zeros(len(levels))
    np.maximum.at(radius, indexes, values[:, 0])
    height = levels[-1] - levels[0]
    if len(levels) < 4 or height <= 0 or radius.max() <= 0:
        raise ValueError('剖面高度或宽度不足')
    return np.interp(LEVELS, (levels - levels[0]) / height, radius / height)


def height_from_catalog(value):
    """Use a named height or CMA's leading overall vessel dimension."""
    for prefix in (r'\bheight\s*:', r'\boverall\s*:'):
        match = re.search(prefix + r'\s*(\d+(?:\.\d+)?)(?=\s*(?:[x×]|cm\b|mm\b))[^;(]*?\b(cm|mm)\b', value or '', re.I)
        if match:
            size = float(match[1]) * (10 if match[2].lower() == 'cm' else 1)
            if 5 <= size <= 5000:
                return size
    return None


def profile_record(front_radius, *, side_radius=None, height_mm=None, rim_mm=None, scale_source=None,
                   artifact_id=None, observed_source='front_outline'):
    radius = np.asarray(front_radius, dtype=float)
    side = np.asarray(side_radius, dtype=float) if side_radius is not None else radius
    scale = float(height_mm) if height_mm is not None else (float(rim_mm) / (2 * radius[-1]) if rim_mm is not None else 1.0)
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError('比例尺必须是有效的正数')
    calibrated = height_mm is not None or rim_mm is not None
    index = int(radius.argmax())
    widest = float(2 * radius[index])
    rim_r = float(np.max(radius[-3:]))
    foot_r = float(np.max(radius[:3]))
    shoulder = float((np.interp(min(LEVELS[index] + .18, 1), LEVELS, radius) - radius[index]) / .18)
    bow = float(np.mean(LEVELS[np.isclose(radius, radius[index], rtol=.004)]))
    dimensions = {
        'height': (scale, scale_source or ('known_height' if height_mm is not None else 'scaled_from_rim' if rim_mm is not None else observed_source)),
        'mouthDiameter': (2 * rim_r * scale, 'known_rim' if rim_mm is not None else observed_source),
        'maxBellyDiameter': (widest * scale, observed_source),
        'footDiameter': (2 * foot_r * scale, observed_source),
        'heightBellyRatio': (1 / widest, observed_source),
        'mouthBellyRatio': (2 * rim_r / widest, observed_source),
        'footBellyRatio': (2 * foot_r / widest, observed_source),
        'bellyPosition': (bow, observed_source),
        'shoulderSlope': (shoulder, observed_source),
        'bellyDepthWidthRatio': (float(side[index] / radius[index]) if side_radius is not None else None,
                                 'paired_outlines' if side_radius is not None else 'unobserved'),
        'mouthInnerDiameter': (None, 'unobserved'),
        'capacity': (None, 'unobserved'),
    }
    return {
        'schemaVersion': 1, 'artifactId': artifact_id, 'unit': 'mm' if calibrated else 'relative',
        'scaleSource': scale_source or ('known_height' if height_mm is not None else 'known_rim' if rim_mm is not None else None),
        'outerProfile': _rows(radius, scale, observed_source),
        'sideProfile': _rows(side, scale, 'side_outline') if side_radius is not None else None,
        'innerProfile': [], 'nonRotationalParts': [],
        'sectionModel': 'elliptical' if side_radius is not None else 'rotational',
        'measurements': {key: {'value': round(value, 6) if value is not None else None, 'source': source}
                         for key, (value, source) in dimensions.items()},
        'fingerprint': fingerprint.extract_with_ratio(np.column_stack((radius, LEVELS))),
    }


def geometry_from_profile(profile, *, mouth='covered'):
    height = profile['measurements']['height']['value']
    front = np.asarray(pairs(profile['outerProfile']))
    side = np.asarray(pairs(profile['sideProfile'])) if profile['sideProfile'] else front
    radius = front[:, 0] / height
    rim = radius[-1]
    floor = .06
    outside = np.column_stack((radius, LEVELS))
    interior = None
    if mouth == 'open' and rim > .012:
        inner_height = np.linspace(1, floor, 40)
        aperture = profile['measurements']['mouthInnerDiameter']['value']
        wall = rim - aperture / (2 * height) if aperture else np.clip(rim * .13, .006, .025)
        inner_radius = np.maximum(np.interp(inner_height, LEVELS, radius) - wall, .002)
        interior = np.column_stack((inner_radius, inner_height))
        section = np.vstack(([0, 0], outside, interior, [0, floor]))
    else:
        section = np.vstack(([0, 0], outside, [0, 1]))
    mesh = trimesh.creation.revolve(section, sections=96)
    local_x, local_z, local_y = mesh.vertices.T.copy()
    thickness_scale = np.interp(local_y, LEVELS, np.clip(side[:, 0] / front[:, 0], .06, 4.0))
    mesh.vertices = np.column_stack((local_z, local_y, local_x * thickness_scale))
    mesh.fix_normals()
    return mesh, interior


def _evidence_mesh(mesh, has_side, *, attachment=False):
    normals = mesh.face_normals
    centers = mesh.triangles_center
    radial_dot = np.einsum('ij,ij->i', centers[:, (0, 2)], normals[:, (0, 2)])
    outside = radial_dot > 1e-5
    covered = outside & ((normals[:, 2] > .24) | (has_side & (normals[:, 0] > .24)))
    names = np.full(len(mesh.faces), 'prior', dtype='U12')
    names[covered] = 'photo'
    names[~outside] = 'unobserved'
    if attachment:
        names[:] = 'unobserved'
        names[normals[:, 2] > .65] = 'photo'
    evidence = trimesh.Trimesh(vertices=mesh.vertices.copy(), faces=mesh.faces.copy(), process=False)
    evidence.visual.face_colors = [EVIDENCE[name][1] for name in names]
    areas = {name: float(mesh.area_faces[names == name].sum()) for name in EVIDENCE}
    return evidence, areas


def reconstruct_profile(image, side=None, *, height_mm=None, rim_mm=None, mouth='auto', include_mesh=True,
                        mask=None, side_mask=None, axis=True, pitch=True, smooth=True, rim=None, foot=None):
    started_front = outline_from_image(image, mask=mask, axis=axis, pitch=pitch, smooth=smooth, rim=rim, foot=foot)
    side_outline = outline_from_image(side, mask=side_mask, axis=axis, pitch=pitch, smooth=smooth) if side is not None else None
    profile = profile_record(started_front.radius, side_radius=side_outline.radius if side_outline else None,
                             height_mm=height_mm, rim_mm=rim_mm)
    current_height = profile['measurements']['height']['value']
    profile['perspectiveCorrection'] = {'axisTiltDeg': round(started_front.tilt, 2),
                                        'estimatedPitchDeg': round(started_front.pitch, 2) if started_front.pitch is not None else None,
                                        'corrected': started_front.pitch_corrected,
                                        'rimFraction': started_front.divisions[0], 'footFraction': started_front.divisions[1]}
    profile['warnings'] = []
    if started_front.asymmetry > .14:
        profile['warnings'].append('左右轮廓差异较大，主体剖面采用对称近似。请核对器耳、流和裁切边缘。')
    if started_front.pitch is not None and started_front.pitch > 15:
        profile['warnings'].append('口沿椭圆可能受俯拍或非圆口影响。形制计量建议补一张低俯仰照片。')
    if not side_outline:
        profile['warnings'].append('厚度按旋转对称近似。扁壶可补同一器物的 90° 侧面。')

    has_lid_knob = started_front.radius[-1] < max(0.015, float(started_front.radius.max()) * 0.14)
    opening = mouth == 'open' or (mouth == 'auto' and (started_front.visible_opening or not has_lid_knob))
    profile['mouth'] = 'open_estimate' if opening else 'unknown' if mouth == 'auto' else 'covered'
    if opening and started_front.inner_radius and .35 < started_front.inner_radius / started_front.radius[-1] < .96:
        profile['measurements']['mouthInnerDiameter'] = {'value': round(2 * started_front.inner_radius * current_height, 6),
                                                        'source': 'rim_opening_estimate'}
    if not include_mesh:
        return profile, None, None, started_front
    mesh, interior = geometry_from_profile(profile, mouth='open' if opening else 'covered')
    if interior is not None:
        profile['innerProfile'] = [{'r': round(float(r * current_height), 5), 'y': round(float(y * current_height), 5),
                                    'evidence': 'unobserved'} for r, y in interior[::-1]]
        if profile['unit'] == 'mm':
            base_radius, level = interior[::-1].T
            ratio = np.interp(level, LEVELS, side_outline.radius / started_front.radius) if side_outline else 1.0
            areas = np.pi * base_radius**2 * ratio
            volume = np.sum((areas[1:] + areas[:-1]) * .5 * np.diff(level)) * current_height**3 / 1000
            profile['measurements']['estimatedCapacity'] = {'value': round(float(volume), 2), 'source': 'inferred_interior'}

    textured_main = _texture_profile_vessel(
        mesh, started_front.image, started_front.mask, started_front.radius, opening
    )

    def textured_attachment(part):
        vertices = part.vertices
        px = vertices[:, 0] * (started_front.image.height - 1) + started_front.axis
        uv = np.column_stack((np.clip(px / (started_front.image.width - 1), 0, 1), np.clip(vertices[:, 1], 0, 1)))
        return attach_photo_texture(part.copy(), started_front.image, uv)

    evidence, areas = _evidence_mesh(mesh, side_outline is not None)
    parts = [textured_main]
    evidence_parts = [evidence]
    attachment = _build_ear_mesh(started_front.attachments, started_front.image.width,
                                started_front.image.height, started_front.axis)
    if attachment is not None:
        attachment.apply_scale(1.0 / 30.0)
        parts.append(textured_attachment(attachment))
        part_evidence, part_areas = _evidence_mesh(attachment, False, attachment=True)
        evidence_parts.append(part_evidence)
        areas = {key: areas[key] + part_areas[key] for key in EVIDENCE}
        profile['nonRotationalParts'].append({'type': 'outline_residual', 'evidence': 'unobserved'})
    area = sum(areas.values())
    profile['evidenceCoverage'] = {key: round(value / area, 4) for key, value in areas.items()}
    profile['textureSource'] = 'front_photo_projection_with_mirrored_back'
    model = trimesh.Scene(parts)
    evidence_model = trimesh.Scene(evidence_parts)
    if profile['unit'] == 'mm':
        for scene in (model, evidence_model):
            scene.apply_scale(current_height / 1000)
    return profile, model, evidence_model, started_front


def _texture_profile_vessel(mesh, crop_img, crop_mask, outer_radius, should_open):
    """对车削器身生成去高光外贴图，并把口唇与内腔物理隔离到右侧纯净素釉区。"""
    import cv2
    from scipy.ndimage import binary_dilation, gaussian_filter1d

    crop_arr = np.asarray(crop_img)
    glaze_info = inspect_glaze(crop_arr, crop_mask)
    clean_arr = crop_arr.astype(np.float32).copy()
    if not glaze_info.get('lowTexture'):
        light_arr = clean_arr @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
        chroma_arr = np.ptp(clean_arr, axis=2)
        pure_glare = crop_mask & (light_arr > 246) & (chroma_arr < 15)
        if pure_glare.any() and pure_glare.sum() < crop_mask.sum() * 0.03:
            clean_arr = cv2.inpaint(
                clean_arr.astype(np.uint8),
                binary_dilation(pure_glare, iterations=1).astype(np.uint8) * 255,
                3,
                cv2.INPAINT_TELEA,
            )
    else:
        clean_arr = remove_specular_highlights(crop_arr, crop_mask, glaze_info.get('opening'))
        if glaze_info.get('sideShadow'):
            clean_arr, _ = balance_glaze(clean_arr, crop_mask, crop_mask, glaze_info)
    clean_img = Image.fromarray(np.clip(np.rint(clean_arr), 0, 255).astype(np.uint8))

    size = 1024
    if glaze_info.get('lowTexture'):
        rgb = np.asarray(clean_img, dtype=np.float32)
        h_s, _ = rgb.shape[:2]
        band_colors = np.zeros((h_s, 3), dtype=np.float32)
        for y in range(h_s):
            cols = np.flatnonzero(crop_mask[y])
            if len(cols) >= 6:
                c0 = cols[0] + len(cols) // 4
                c1 = cols[-1] - len(cols) // 4
                band_colors[y] = np.median(rgb[y, c0:max(c0 + 1, c1)], axis=0)
            else:
                band_colors[y] = np.median(rgb[max(0, y - 2):min(h_s, y + 3)], axis=(0, 1))
        band_colors = gaussian_filter1d(band_colors, sigma=max(2.0, h_s * 0.01), axis=0)
        rows_resized = np.linspace(0, h_s - 1, size)
        pure = np.column_stack([np.interp(rows_resized, np.arange(h_s), band_colors[:, c]) for c in range(3)])
        exterior = Image.fromarray(np.broadcast_to(pure[:, None, :], (size, size, 3)).astype(np.uint8))
    else:
        _, exterior, _ = photo_surface(clean_img, crop_mask, size=size, neutral_glaze=False)

    # 提取纯净素釉内腔色调（过滤青花/彩绘与暗影）
    mouth_w = 96
    gutter = size // 4
    atlas_w = size + gutter + mouth_w
    body_rgb = np.asarray(clean_img, dtype=np.float32)
    ph, pw = body_rgb.shape[:2]
    y0, y1 = max(2, int(ph * 0.08)), max(8, int(ph * 0.45))
    x0, x1 = pw // 4, 3 * pw // 4
    patch = body_rgb[y0:y1, x0:x1]
    patch_mask = crop_mask[y0:y1, x0:x1]
    fg = patch[patch_mask] if patch_mask.any() else patch.reshape(-1, 3)
    fg_light = fg @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    fg_chroma = np.ptp(fg, axis=1)
    glaze_px = fg[(fg_chroma < 28.0) & (fg_light >= np.quantile(fg_light, 0.55))]
    if len(glaze_px) >= 16:
        base_glaze = np.median(glaze_px, axis=0)
    else:
        base_glaze = np.median(fg[fg_light >= np.quantile(fg_light, 0.65)], axis=0)
    if not glaze_info.get('lowTexture'):
        base_glaze = np.maximum(base_glaze, np.array([208.0, 206.0, 200.0], dtype=np.float32))
    else:
        base_glaze = np.maximum(base_glaze, 175.0) if base_glaze.mean() > 110 else np.maximum(base_glaze, 95.0)
    depth_ramp = (1.0 - 0.14 * (1.0 - np.exp(-np.linspace(0, 1, size) * 2.5)))[:, None, None]
    mouth_img = Image.fromarray(np.clip(np.rint(base_glaze[None, None, :] * depth_ramp), 0, 255).astype(np.uint8)).resize(
        (mouth_w, size), Image.Resampling.BILINEAR
    )

    atlas = Image.new('RGB', (atlas_w, size))
    atlas.paste(exterior, (0, 0))
    atlas.paste(exterior.crop((0, 0, gutter, size)), (size, 0))
    atlas.paste(mouth_img, (size + gutter, 0))
    buf = io.BytesIO()
    atlas.save(buf, format='JPEG', quality=94, subsampling=0)
    atlas_loaded = Image.open(io.BytesIO(buf.getvalue()))

    verts = np.asarray(mesh.vertices)
    u_angle = np.mod(np.arctan2(verts[:, 0], verts[:, 2]) / (2.0 * np.pi), 1.0)
    wrapped = attach_wrapped_photo_texture(mesh, atlas_loaded, u_angle)
    uv = wrapped.visual.uv.copy()
    uv[:, 0] = (0.5 + uv[:, 0] * (size - 1.0)) / atlas_w

    fc = wrapped.triangles_center
    fn = wrapped.face_normals
    fc_r = np.linalg.norm(fc[:, [0, 2]], axis=1)
    expected_r = np.maximum(np.interp(np.clip(fc[:, 1], 0.0, 1.0), LEVELS, outer_radius), 0.005)
    is_bottom = (fc[:, 1] < 0.003) & (fn[:, 1] < -0.5)
    if should_open:
        is_inner = (fc_r < expected_r * 0.94) & (fc[:, 1] > 0.02)
    else:
        is_inner = (fc[:, 1] > 0.997) & (fn[:, 1] > 0.5)
    isolated = is_bottom | is_inner

    if isolated.any():
        faces = wrapped.faces.copy()
        in_idx, in_rev = np.unique(faces[isolated], return_inverse=True)
        in_verts = wrapped.vertices[in_idx]
        in_norms = wrapped.vertex_normals[in_idx]
        in_u = (size + gutter + 0.5 * mouth_w) / atlas_w
        in_v = np.clip(in_verts[:, 1], 0.0, 1.0)
        in_uv = np.column_stack([np.full(len(in_idx), in_u), in_v]).astype(np.float32)
        faces[isolated] = len(wrapped.vertices) + in_rev.reshape(-1, 3)
        all_v = np.vstack([wrapped.vertices, in_verts])
        all_n = np.vstack([wrapped.vertex_normals, in_norms])
        all_uv = np.vstack([uv, in_uv])
        clean_mesh = trimesh.Trimesh(vertices=all_v, faces=faces, process=False)
        clean_mesh.vertex_normals = all_n
        return attach_photo_texture(clean_mesh, atlas_loaded, all_uv)
    return attach_photo_texture(wrapped, atlas_loaded, uv)
