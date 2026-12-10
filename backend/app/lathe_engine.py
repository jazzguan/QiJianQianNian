"""基于旋转体几何先验的单图可度量陶瓷三维车削重建引擎（Lathe Engine）。

核心流程：
1. 高清前景分割与高光/阴影净化；
2. RANSAC/IRLS 对称轴估计与画面扶正；
3. 主体轮廓与非旋转附件（双耳/流/把手）残差分离；
4. 口沿椭圆微俯角透视校正与 PCHIP 光滑外/内剖面生成；
5. 128 圈精密车削（Lathe）水密网格 + 附件局部立体补全；
6. 外壁与内腔物理隔离 UV 贴图 + 三色证据分级标记。
"""
from __future__ import annotations

import io
import math
from dataclasses import dataclass

import cv2
import numpy as np
import trimesh
from PIL import Image, ImageOps
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import (
    binary_closing,
    binary_dilation,
    distance_transform_edt,
    gaussian_filter1d,
    label,
)
from skimage.measure import marching_cubes

from .config import DISPLAY_HEIGHT
from .photo_surface import (
    attach_photo_texture,
    balance_glaze,
    inspect_glaze,
    remove_specular_highlights,
)
from .upload_surface import upload_exterior_atlas
from .upload_handles import find_handle_holes, photographed_handle_band


@dataclass
class LatheArtifacts:
    mesh: trimesh.Trimesh | trimesh.Scene
    profile: list[list[float]]
    evidence: np.ndarray
    projection: dict
    perspective: dict
    silhouette: np.ndarray
    silhouette_width: float


def _estimate_axis_tilt(mask: np.ndarray) -> float:
    """从器身中段行中心点用稳健线性拟合估算中心对称轴倾角（度）。"""
    rows, cols = np.where(mask)
    if len(rows) < 40:
        return 0.0
    top, bottom = int(rows.min()), int(rows.max())
    height = bottom - top
    if height < 40:
        return 0.0

    y_lo = top + int(height * 0.22)
    y_hi = top + int(height * 0.85)
    ys, mids, widths = [], [], []
    for y in range(y_lo, y_hi + 1):
        xs = np.flatnonzero(mask[y])
        if len(xs):
            ys.append(float(y))
            mids.append(0.5 * (xs[0] + xs[-1]))
            widths.append(float(xs[-1] - xs[0] + 1))

    if len(ys) < 15:
        return 0.0
    y_arr = np.asarray(ys)
    x_arr = np.asarray(mids)
    w_arr = np.asarray(widths)

    # 先剔除明显宽度突增（双耳/流所在行）
    med_w = np.median(w_arr)
    keep = w_arr < med_w * 1.25
    if keep.sum() < 10:
        keep = np.ones_like(y_arr, dtype=bool)

    y_fit, x_fit = y_arr[keep], x_arr[keep]
    # 两轮 IRLS 稳健回归：x = slope * y + intercept
    weights = np.ones_like(y_fit)
    slope = 0.0
    for _ in range(4):
        W = weights / np.maximum(weights.sum(), 1e-8)
        ym = np.sum(W * y_fit)
        xm = np.sum(W * x_fit)
        denom = np.sum(W * (y_fit - ym) ** 2)
        if denom < 1e-6:
            break
        slope = float(np.sum(W * (y_fit - ym) * (x_fit - xm)) / denom)
        intercept = xm - slope * ym
        resid = np.abs(x_fit - (slope * y_fit + intercept))
        mad = max(float(np.median(resid)) * 1.4826, 1.5)
        weights = np.where(resid <= 2.5 * mad, 1.0, 0.05)

    angle_deg = math.degrees(math.atan(slope))
    if abs(angle_deg) < 0.35 or abs(angle_deg) > 12.0:
        return 0.0
    return angle_deg


def _rotate_and_crop(image: Image.Image, mask: np.ndarray, angle_deg: float):
    """按对称轴倾角扶正图像与掩码，并裁剪紧致包围盒。"""
    if abs(angle_deg) >= 0.35:
        image = image.rotate(-angle_deg, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=(245, 245, 245))
        mask_img = Image.fromarray((mask.astype(np.uint8) * 255))
        mask_img = mask_img.rotate(-angle_deg, resample=Image.Resampling.BILINEAR, expand=True, fillcolor=0)
        mask = np.asarray(mask_img) > 127

    rows, cols = np.where(mask)
    if not len(rows):
        raise ValueError("扶正后未能提取器物前景")
    top, bottom = int(rows.min()), int(rows.max())
    left, right = int(cols.min()), int(cols.max())
    crop_img = image.crop((left, top, right + 1, bottom + 1))
    crop_mask = mask[top:bottom + 1, left:right + 1]
    return crop_img, crop_mask, (left, top, right, bottom)


def _extract_body_and_attachments(mask: np.ndarray):
    """分离旋转对称主器身轮廓与非旋转附件（双耳/流/把手）残差掩码。"""
    h, w = mask.shape
    left_edge = np.zeros(h, dtype=float)
    right_edge = np.zeros(h, dtype=float)
    multi_conn = np.zeros(h, dtype=bool)
    valid = np.zeros(h, dtype=bool)

    for y in range(h):
        bounds = np.flatnonzero(np.diff(np.r_[False, mask[y], False]))
        if len(bounds):
            left_edge[y] = float(bounds[0])
            right_edge[y] = float(bounds[-1] - 1)
            valid[y] = True
            if len(bounds) > 2:
                multi_conn[y] = True

    idx = np.arange(h)
    left_edge = np.interp(idx, idx[valid], left_edge[valid])
    right_edge = np.interp(idx, idx[valid], right_edge[valid])

    # 主体中心线：用中下段稳定行中位中心
    mid_band = (idx >= int(h * 0.28)) & (idx <= int(h * 0.85)) & (~multi_conn)
    axis_x = float(np.median(0.5 * (left_edge[mid_band] + right_edge[mid_band]))) if mid_band.any() else 0.5 * (w - 1)

    r_left = np.maximum(axis_x - left_edge, 1.0)
    r_right = np.maximum(right_edge - axis_x, 1.0)
    # 若单侧明显突出（如执壶单侧流/柄），取较小半宽作为对称参考
    asym = np.abs(r_left - r_right) / np.maximum(r_left + r_right, 1.0)
    r_raw = np.where(asym > 0.14, np.minimum(r_left, r_right), 0.5 * (r_left + r_right))

    # 识别双耳引起的高度带：多连通域行或径向突跳行
    r_smooth_ref = gaussian_filter1d(r_raw, sigma=max(4.0, h * 0.04))
    spike = (r_raw - r_smooth_ref) > max(4.0, w * 0.035)
    attach_rows = multi_conn | spike

    # 仅允许在颈肩区域（5%–60% 高度）插值剔除双耳突刺，保留正常鼓腹与圈足
    neck_band = (idx >= int(h * 0.05)) & (idx <= int(h * 0.60))
    ear_rows = attach_rows & neck_band
    clean_rows = ~ear_rows
    if ear_rows.any() and clean_rows.sum() >= 12:
        interp = PchipInterpolator(idx[clean_rows], r_raw[clean_rows], extrapolate=True)
        r_body = np.where(ear_rows, np.minimum(r_raw, interp(idx)), r_raw)
    else:
        r_body = r_raw

    band = photographed_handle_band(mask, find_handle_holes(mask, axis_x), axis_x)
    if band is not None:
        neck_radius = np.minimum(axis_x - band.bounds[:, 0], band.bounds[:, 1] - axis_x)
        r_body -= band.weight * np.maximum(r_body - neck_radius, 0)
    r_body = np.maximum(gaussian_filter1d(r_body, sigma=max(1.2, h * 0.004)), 1.5)

    # 重建主体二维投影掩码，计算附件残差
    xs = np.arange(w)[None, :]
    # Let confirmed handles overlap the wall slightly at their attachment points.
    inset = 1.5 if band is None else 1.5 - band.weight[:, None] * max(4.5, w * .016)
    outside = np.abs(xs - axis_x) > (r_body[:, None] + inset)
    ear_mask = mask & outside & neck_band[:, None]
    regions, count = label(ear_mask)
    min_area = max(36, int(mask.sum() * 0.006))
    sizes = np.bincount(regions.ravel(), minlength=count + 1)
    keep = sizes >= min_area
    keep[0] = False
    filtered_ear = keep[regions]
    return axis_x, r_body, filtered_ear


def _detect_rim_perspective(crop_rgb: np.ndarray, mask: np.ndarray, r_body: np.ndarray, glaze_info: dict):
    """检测顶部口沿椭圆开孔，反推微俯角与实测口壁厚度。"""
    h, w = mask.shape
    opening = glaze_info.get("opening")
    has_opening = opening is not None and np.any(opening)
    if not has_opening:
        # 兜底检查顶部 18% 内的暗色/浅灰椭圆内口（白瓷内口常呈浅灰，不必像黑洞那么暗）
        light = crop_rgb @ np.array([0.2126, 0.7152, 0.0722])
        top_band = mask & (np.arange(h)[:, None] < h * 0.18)
        if top_band.sum() > 40:
            rim_band = mask & (np.arange(h)[:, None] < h * 0.06)
            ref_light = float(np.quantile(light[rim_band], 0.85)) if rim_band.any() else float(np.median(light[mask]))
            # 只要比口沿亮部低 16% 以上（或绝对低于器身中位 0.78），就视为浅灰敞口内腔
            thresh = max(ref_light * 0.82, float(np.median(light[mask])) * 0.74)
            dark = top_band & (light < thresh)
            regions, count = label(binary_closing(dark, iterations=2))
            for i in range(1, count + 1):
                ry, rx = np.where(regions == i)
                if len(rx) < max(24, int(h * w * 0.002)):
                    continue
                sx, sy = float(np.ptp(rx)), float(np.ptp(ry))
                if sx > 2.0 * sy and sx > 0.22 * r_body[0] * 2:
                    opening = regions == i
                    has_opening = True
                    break

    if not has_opening:
        return False, 0.0, None, None

    ry, rx = np.where(opening)
    a = max(float(np.ptp(rx)) * 0.5, 2.0)
    b = max(float(np.ptp(ry)) * 0.5, 0.5)
    ratio_ba = min(b / a, 0.45)
    pitch_deg = math.degrees(math.asin(ratio_ba))
    # 俯拍时圆形口沿的后半弧会向上拱起，开口中心行才是正视平齐的真实口沿顶部
    rim_front_y = int(round(0.5 * (ry.min() + ry.max())))
    rim_inner_r = a
    return True, pitch_deg, rim_front_y, rim_inner_r


def _build_lathe_mesh(
    r_body: np.ndarray,
    has_opening: bool,
    rim_inner_r: float | None,
    mouth_choice: str,
    depth_ratio: float | None = None,
    segments: int = 128,
):
    """用 PCHIP 外剖面 + 连续内腔剖面绕对称轴车削出带材质分组坐标的网格。"""
    h = len(r_body)
    ys_px = np.arange(h, dtype=float)
    # 归一化高度，底部 y=0，顶部 y=DISPLAY_HEIGHT
    y_norm = (h - 1 - ys_px) * (DISPLAY_HEIGHT / max(h - 1, 1))
    r_norm = r_body * (DISPLAY_HEIGHT / max(h - 1, 1))

    # 在底部与口沿加密采样，用 PCHIP 保形重采样为 128 层
    y_grid = np.linspace(0.0, DISPLAY_HEIGHT, 128)
    outer_interp = PchipInterpolator(y_norm[::-1], r_norm[::-1])
    r_out = np.maximum(outer_interp(y_grid), 0.15)

    # 中国古瓷绝大多数为敞口容器：只要未指定 covered 且顶部没有收敛成细小盖钮，auto 即默认开腔
    lip_r = float(r_out[-1])
    max_body_r = float(r_out.max())
    has_lid_knob = lip_r < max(0.35, max_body_r * 0.12)
    should_open = (mouth_choice == "open") or (mouth_choice == "auto" and (has_opening or not has_lid_knob))
    default_wall = max(0.32, min(0.85, lip_r * 0.14))
    if rim_inner_r is not None:
        measured_wall = lip_r - rim_inner_r * (DISPLAY_HEIGHT / max(h - 1, 1))
        if 0.15 < measured_wall < lip_r * 0.45:
            default_wall = measured_wall

    # 构造二维闭合截面（从底心 [0,0] -> 外壁上行 -> 口唇/内腔下行 -> 内底心）
    outer_pts = np.column_stack([r_out, y_grid])  # y: 0 -> 30
    outer_len = len(outer_pts)

    if should_open and lip_r > default_wall + 0.25:
        floor_y = max(1.2, DISPLAY_HEIGHT * 0.055)
        inner_y = np.linspace(DISPLAY_HEIGHT - default_wall * 0.35, floor_y, 36)
        inner_outer_r = outer_interp(inner_y)
        # 口唇半圆倒角过渡（3 点）
        lip_mid_r = max(lip_r - default_wall * 0.5, 0.1)
        lip_pts = np.array([
            [lip_r * 0.995, DISPLAY_HEIGHT],
            [lip_mid_r, DISPLAY_HEIGHT + default_wall * 0.12],
            [max(lip_r - default_wall, 0.15), DISPLAY_HEIGHT - default_wall * 0.15],
        ])
        # 内壁随深度微微向内收束
        t = (DISPLAY_HEIGHT - inner_y) / max(DISPLAY_HEIGHT - floor_y, 1.0)
        wall = default_wall * (1.0 + 0.18 * t)
        r_in = np.maximum(inner_outer_r - wall, 0.12)
        inner_pts = np.column_stack([r_in, inner_y])
        section = np.vstack([[0.0, 0.0], outer_pts, lip_pts, inner_pts, [0.0, floor_y]])
        # 记录截面各段起止索引，用于精准隔离外壁与内腔 UV
        ext_start, ext_end = 1, 1 + outer_len
    else:
        section = np.vstack([[0.0, 0.0], outer_pts, [0.0, DISPLAY_HEIGHT]])
        ext_start, ext_end = 1, 1 + outer_len

    # 归一化最高点到精确 DISPLAY_HEIGHT
    y_max = section[:, 1].max()
    if y_max > 0:
        section[:, 1] *= DISPLAY_HEIGHT / y_max

    # 使用 trimesh.creation.revolve 生成极点零退化边的标准闭合水密网格
    mesh = trimesh.creation.revolve(section, sections=segments)
    # revolve 默认绕 Z 轴旋转（XY 截面），将其转到 Y 轴竖直、+Z 朝前
    vx, vy, vz = mesh.vertices.T.copy()
    # vx=r*cos(t), vy=r*sin(t), vz=y -> 转为 (r*sin(t), y, r*cos(t))
    new_x, new_y, new_z = vy, vz, vx

    # 若指定了扁平器型（如抱月瓶），对底至肩部施加椭圆截面缩放，颈口平滑回归圆形
    if depth_ratio is not None and 0.25 <= depth_ratio < 0.85:
        neck_blend = np.clip((new_y - DISPLAY_HEIGHT * 0.68) / (DISPLAY_HEIGHT * 0.14), 0.0, 1.0)
        neck_blend = neck_blend * neck_blend * (3.0 - 2.0 * neck_blend)
        z_scale = depth_ratio + (1.0 - depth_ratio) * neck_blend
        new_z = new_z * z_scale

    mesh.vertices = np.column_stack([new_x, new_y, new_z])
    mesh.fix_normals()
    profile = [[round(float(r), 4), round(float(y), 4)] for r, y in outer_pts]
    return mesh, profile, outer_interp, should_open


def _build_ear_mesh(ear_mask: np.ndarray, crop_w: int, crop_h: int, axis_x: float) -> trimesh.Trimesh | None:
    """将残差双耳/把手掩码转换为对称光滑的局部三维附件网格。"""
    if not ear_mask.any():
        return None
    scale = DISPLAY_HEIGHT / max(crop_h - 1, 1)
    rows, cols = np.where(ear_mask)
    y0, x0 = rows.min(), cols.min()
    cropped = np.pad(ear_mask[y0:rows.max() + 1, x0:cols.max() + 1], 1)
    dist = distance_transform_edt(cropped).astype(np.float32)
    max_t = float(dist.max())
    if max_t < 2.0:
        return None
    # 控制附件半厚，避免捏成大肉球
    half_depth = np.where(cropped, np.minimum(dist * 0.85, max(3.5, crop_w * 0.045)), -1)
    extent = int(np.ceil(half_depth.max())) + 2
    z_vals = np.abs(np.arange(-extent, extent + 1, dtype=np.float32))
    vol = half_depth[:, :, None] - z_vals[None, None, :]
    try:
        verts, faces, _, _ = marching_cubes(vol, level=0.0, allow_degenerate=False)
    except ValueError:
        return None
    yy, xx, zz = verts.T
    px = (xx - 1.0 + x0 - axis_x) * scale
    py = (crop_h - yy - y0) * scale
    pz = (zz - extent) * scale
    ear_mesh = trimesh.Trimesh(vertices=np.column_stack([px, py, pz]), faces=faces, process=True)
    ear_mesh.fix_normals()
    return ear_mesh


def _build_lathe_atlas_and_uv(
    mesh: trimesh.Trimesh,
    crop_img: Image.Image,
    crop_mask: np.ndarray,
    glaze_info: dict,
    outer_interp: PchipInterpolator,
    should_open: bool,
):
    """生成外壁与内腔物理隔离的高清图集与精准 UV。"""
    from .front_surface import FrontSurface
    from .photo_surface import attach_wrapped_photo_texture

    surface = FrontSurface(crop_img, crop_mask)
    size = 1536
    # 1. 外壁环绕图集：单色釉与彩绘分流
    if glaze_info.get("lowTexture"):
        rgb = np.asarray(surface.atlas, dtype=np.float32)
        h_s, w_s = rgb.shape[:2]
        band_colors = np.zeros((h_s, 3), dtype=np.float32)
        for y in range(h_s):
            cols = np.flatnonzero(surface.mask[y])
            if len(cols) >= 6:
                c0 = cols[0] + len(cols) // 4
                c1 = cols[-1] - len(cols) // 4
                band_colors[y] = np.median(rgb[y, c0:max(c0 + 1, c1)], axis=0)
            else:
                band_colors[y] = np.median(rgb[max(0, y - 2):min(h_s, y + 3)], axis=(0, 1))
        band_colors = gaussian_filter1d(band_colors, sigma=max(2.0, h_s * 0.01), axis=0)
        rows_resized = np.linspace(0, h_s - 1, size)
        pure = np.column_stack([np.interp(rows_resized, np.arange(h_s), band_colors[:, c]) for c in range(3)])
        ext_arr = np.broadcast_to(pure[:, None, :], (size, size, 3)).astype(np.uint8)
        exterior = Image.fromarray(ext_arr)
    else:
        exterior = upload_exterior_atlas(surface, detail_photo=surface.texture_from_original(crop_img))

    # 2. 右侧拼接内腔素釉渐变区（物理隔离，过滤青花/彩绘颜料与阴影，提取真实素釉底色）
    mouth_w = 128
    width = exterior.width
    gutter = width // 4
    atlas_w = width + gutter + mouth_w
    body_rgb = np.asarray(surface.atlas, dtype=np.float32)
    ph, pw = body_rgb.shape[:2]
    y0, y1 = max(2, int(ph * 0.08)), max(8, int(ph * 0.45))
    x0, x1 = pw // 4, 3 * pw // 4
    patch = body_rgb[y0:y1, x0:x1]
    patch_mask = surface.mask[y0:y1, x0:x1]
    if patch_mask.any():
        fg = patch[patch_mask]
    else:
        fg = patch.reshape(-1, 3)
    fg_light = fg @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    fg_chroma = np.ptp(fg, axis=1)
    # 过滤掉青花/彩绘高饱和像素以及暗阴影，只取纯净素釉底色
    glaze_px = fg[(fg_chroma < 28.0) & (fg_light >= np.quantile(fg_light, 0.55))]
    if len(glaze_px) >= 16:
        base_glaze = np.median(glaze_px, axis=0)
    else:
        base_glaze = np.median(fg[fg_light >= np.quantile(fg_light, 0.65)], axis=0)
    if not glaze_info.get("lowTexture"):
        # 白地青花/彩绘内腔保底温润白釉，避免受阴影或蓝料污染发紫发灰
        base_glaze = np.maximum(base_glaze, np.array([208.0, 206.0, 200.0], dtype=np.float32))
    else:
        base_glaze = np.maximum(base_glaze, 175.0) if base_glaze.mean() > 110 else np.maximum(base_glaze, 95.0)
    depth_ramp = (1.0 - 0.14 * (1.0 - np.exp(-np.linspace(0, 1, size) * 2.5)))[:, None, None]
    mouth_img = Image.fromarray(np.clip(np.rint(base_glaze[None, None, :] * depth_ramp), 0, 255).astype(np.uint8)).resize(
        (mouth_w, size), Image.Resampling.BILINEAR
    )

    atlas = Image.new("RGB", (atlas_w, size))
    atlas.paste(exterior, (0, 0))
    atlas.paste(exterior.crop((1, 0, gutter + 1, size)), (width, 0))
    atlas.paste(mouth_img, (width + gutter, 0))

    atlas_loaded = atlas

    # 3. 先用 attach_wrapped_photo_texture 处理 0/2pi 接缝，再将内壁/底面切分到右侧纯色区
    verts = np.asarray(mesh.vertices)
    u_angle = np.mod(np.arctan2(verts[:, 0], verts[:, 2]) / (2.0 * np.pi), 1.0)
    wrapped = attach_wrapped_photo_texture(mesh, atlas_loaded, u_angle)
    uv = wrapped.visual.uv.copy()
    uv[:, 0] = (0.5 + uv[:, 0] * (width - 1.0)) / atlas_w

    # 根据三角面质心到外轮廓半径与法线朝向，精确识别内壁/口唇/底面
    fc = wrapped.triangles_center
    fn = wrapped.face_normals
    fc_r = np.linalg.norm(fc[:, [0, 2]], axis=1)
    expected_r = np.maximum(outer_interp(np.clip(fc[:, 1], 0.0, DISPLAY_HEIGHT)), 0.15)
    is_bottom = (fc[:, 1] < 0.05) & (fn[:, 1] < -0.5)
    if should_open:
        is_inner = (fc_r < expected_r * 0.94) & (fc[:, 1] > 0.5)
    else:
        is_inner = (fc[:, 1] > DISPLAY_HEIGHT - 0.05) & (fn[:, 1] > 0.5)
    isolated = is_bottom | is_inner

    if isolated.any():
        faces = wrapped.faces.copy()
        in_idx, in_rev = np.unique(faces[isolated], return_inverse=True)
        in_verts = wrapped.vertices[in_idx]
        in_norms = wrapped.vertex_normals[in_idx]
        in_u = (width + gutter + 0.5 * mouth_w) / atlas_w
        in_v = np.clip(in_verts[:, 1] / DISPLAY_HEIGHT, 0.0, 1.0)
        in_uv = np.column_stack([np.full(len(in_idx), in_u), in_v]).astype(np.float32)

        faces[isolated] = len(wrapped.vertices) + in_rev.reshape(-1, 3)
        all_v = np.vstack([wrapped.vertices, in_verts])
        all_n = np.vstack([wrapped.vertex_normals, in_norms])
        all_uv = np.vstack([uv, in_uv])
        out_mesh = trimesh.Trimesh(vertices=all_v, faces=faces, process=False)
        out_mesh.vertex_normals = all_n
        out_mesh.remove_unreferenced_vertices()
        # 若有被删顶点则直接重建映射，否则直接绑定
        if len(out_mesh.vertices) == len(all_v):
            textured = attach_photo_texture(out_mesh, atlas_loaded, all_uv)
        else:
            textured = attach_photo_texture(
                trimesh.Trimesh(vertices=all_v, faces=faces, process=False),
                atlas_loaded,
                all_uv,
            )
    else:
        textured = attach_photo_texture(wrapped, atlas_loaded, uv)
    return textured, surface, atlas_loaded


def _compute_three_tier_evidence(mesh: trimesh.Trimesh, has_ears: bool = False) -> np.ndarray:
    """生成三色证据分级值：0.05=正面直接观测，0.45=对称先验推断，0.92=AI/局部猜测。"""
    verts = np.asarray(mesh.vertices)
    norms = np.asarray(mesh.vertex_normals)
    u = np.full(len(verts), 0.45, dtype=np.float32)
    # 正面朝向且在可见角度内的外壁为直接观测
    front_obs = (verts[:, 2] > 0.0) & (norms[:, 2] > 0.18)
    u[front_obs] = 0.06
    # 内腔深处（内向法线或靠内顶部凹陷）为猜测推断
    radial = np.linalg.norm(verts[:, [0, 2]], axis=1)
    inward = (norms[:, 0] * verts[:, 0] + norms[:, 2] * verts[:, 2]) < -0.05 * np.maximum(radial, 0.2)
    u[inward & (verts[:, 1] > 1.0) & (verts[:, 1] < DISPLAY_HEIGHT - 0.4)] = 0.92
    if has_ears:
        # 附件部分在背面或侧深处同样标为局部推断
        pass
    return u


def reconstruct_lathe(
    image_bytes: bytes,
    progress=None,
    *,
    mouth_choice: str = "auto",
    depth_ratio: float | None = None,
) -> LatheArtifacts:
    """执行完整旋转体几何重建，返回纹理网格、剖面、证据与元数据。"""
    def _tick(stage: str, pct: int):
        if progress:
            progress(stage, pct)

    _tick("高精度前景分割与去高光", 25)
    with Image.open(io.BytesIO(image_bytes)) as raw:
        image = ImageOps.exif_transpose(raw).convert("RGB")
        image.thumbnail((1280, 1600))

    from .image_purifier import _foreground
    foreground, _, _, reflection_cut = _foreground(image, {}, require_intact_outline=False)
    raw_mask = np.asarray(foreground.getchannel("A")) > 128
    tilt = _estimate_axis_tilt(raw_mask)
    crop_img, crop_mask, bounds = _rotate_and_crop(image, raw_mask, tilt)

    _tick("对称轴扶正与口沿透视校正", 45)
    crop_arr = np.asarray(crop_img)
    glaze_info = inspect_glaze(crop_arr, crop_mask)
    clean_arr = crop_arr.astype(np.float32).copy()
    # 仅命中局部极亮死白过曝反光点（>246）或低纹理单色釉上的强白斑，避免擦伤青花白地
    if not glaze_info.get("lowTexture"):
        # 彩绘瓷器只修补纯过曝死白反光点，绝不误伤青花纹饰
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
        clean_arr = remove_specular_highlights(crop_arr, crop_mask, glaze_info.get("opening"))
        if glaze_info.get("sideShadow"):
            clean_arr, _ = balance_glaze(clean_arr, crop_mask, crop_mask, glaze_info)
    crop_img = Image.fromarray(np.clip(np.rint(clean_arr), 0, 255).astype(np.uint8))

    axis_x, r_body, ear_mask = _extract_body_and_attachments(crop_mask)
    has_opening, pitch_deg, rim_y, rim_inner_r = _detect_rim_perspective(
        np.asarray(crop_img), crop_mask, r_body, glaze_info
    )
    # 若未检出明显暗洞但最顶部 6% 内存在“先急剧变宽再收窄成颈”的真局部口沿峰值，截掉俯拍弧顶
    top_cap = max(5, int(len(r_body) * 0.06))
    peak_idx = int(np.argmax(r_body[:top_cap]))
    if (not has_opening or rim_y is None) and mouth_choice != "covered" and 2 <= peak_idx < top_cap - 1 and r_body[0] < r_body[peak_idx] * 0.85 and r_body[peak_idx + 1] <= r_body[peak_idx]:
        rim_y = peak_idx
        has_opening = True
        ratio_ba = min(float(peak_idx) / max(float(r_body[peak_idx]), 2.0), 0.45)
        pitch_deg = math.degrees(math.asin(ratio_ba))

    # 俯拍敞口时，截掉开口中心线以上“后半圈口沿拱起”的透视假顶，还原平齐大口径
    if has_opening and rim_y is not None and 2 <= rim_y < len(r_body) // 3:
        crop_img = crop_img.crop((0, rim_y, crop_img.width, crop_img.height))
        crop_mask = crop_mask[rim_y:, :]
        ear_mask = ear_mask[rim_y:, :]
        r_body = r_body[rim_y:]
        if pitch_deg > 2.5:
            cos_p = max(math.cos(math.radians(pitch_deg)), 0.82)
            new_h = max(40, int(round(len(r_body) / cos_p)))
            crop_img = crop_img.resize((crop_img.width, new_h), Image.Resampling.BICUBIC)
            crop_mask = np.asarray(
                Image.fromarray((crop_mask.astype(np.uint8) * 255)).resize((crop_mask.shape[1], new_h), Image.Resampling.NEAREST)
            ) > 127
            ear_mask = np.asarray(
                Image.fromarray((ear_mask.astype(np.uint8) * 255)).resize((ear_mask.shape[1], new_h), Image.Resampling.NEAREST)
            ) > 127
            r_body = np.interp(np.linspace(0, len(r_body) - 1, new_h), np.arange(len(r_body)), r_body)
            glaze_info = inspect_glaze(np.asarray(crop_img), crop_mask)

    _tick("旋转体剖面车削与内腔构建", 65)
    body_mesh, profile, outer_interp, should_open = _build_lathe_mesh(
        r_body, has_opening, rim_inner_r, mouth_choice, depth_ratio=depth_ratio
    )

    _tick("外壁与内腔物理隔离贴图", 80)
    body_mask = crop_mask
    if ear_mask.any():
        columns = np.arange(crop_mask.shape[1])
        body_mask = crop_mask & (abs(columns - axis_x) <= r_body[:, None] + 1)
    textured_body, _surface, _atlas = _build_lathe_atlas_and_uv(
        body_mesh, crop_img, body_mask, glaze_info, outer_interp, should_open
    )

    ear_mesh = _build_ear_mesh(ear_mask, crop_img.width, crop_img.height, axis_x)
    if ear_mesh is not None:
        # 给双耳附件按正面像素坐标独立贴图
        ev = np.asarray(ear_mesh.vertices)
        scale = DISPLAY_HEIGHT / max(crop_img.height - 1, 1)
        eu = np.clip((ev[:, 0] / scale + axis_x) / max(crop_img.width - 1, 1), 0.0, 1.0)
        ev_coord = np.clip(ev[:, 1] / DISPLAY_HEIGHT, 0.0, 1.0)
        ear_textured = attach_photo_texture(ear_mesh, crop_img, np.column_stack([eu, ev_coord]))
        scene = trimesh.Scene([textured_body, ear_textured])
        merged_for_evidence = trimesh.util.concatenate([textured_body, ear_textured])
        evidence = _compute_three_tier_evidence(merged_for_evidence, has_ears=True)
        out_geom: trimesh.Trimesh | trimesh.Scene = scene
    else:
        evidence = _compute_three_tier_evidence(textured_body, has_ears=False)
        out_geom = textured_body

    projection = {
        "version": 18,
        "geometry": "lathe-profile",
        "coverage": "symmetric-full",
        "method": "旋转体剖面车削、高光修补与内腔隔离贴图",
        "mouth": "open" if should_open else "covered",
        "mouthSource": "auto-ellipse" if has_opening else "default",
        "hasAttachments": ear_mesh is not None,
        "sourceBounds": list(bounds),
    }
    if reflection_cut is not None:
        projection["reflectionCut"] = reflection_cut
    perspective = {
        "axisTiltDeg": round(tilt, 2),
        "estimatedPitchDeg": round(pitch_deg, 2),
        "hasOpening": bool(has_opening),
    }
    return LatheArtifacts(
        mesh=out_geom,
        profile=profile,
        evidence=evidence,
        projection=projection,
        perspective=perspective,
        silhouette=crop_mask,
        silhouette_width=(crop_mask.shape[1] - 1) * DISPLAY_HEIGHT / (crop_mask.shape[0] - 1),
    )
