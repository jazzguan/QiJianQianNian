"""Rank independently generated ear meshes in a common photographic frame."""
import io
from dataclasses import dataclass

import numpy as np
import trimesh
from PIL import Image, ImageDraw
from scipy.ndimage import binary_fill_holes

from .config import DISPLAY_HEIGHT
from .image_purifier import encode_image
from .raster import Orthographic, rasterize
from .render_critic import render_camera


@dataclass
class EarCandidate:
    label: str
    method: str
    crop: object
    mesh: trimesh.Trimesh
    alignment: float


def _iou(a, b):
    return float(np.count_nonzero(a & b) / max(1, np.count_nonzero(a | b)))


def _reference(crop, surface):
    # Use exactly the same origin and scale for all candidates, including
    # those aligned against a different matte of this region.
    left, top, right, bottom = crop.bounds
    center = np.array([((left + right) / 2 - .5) * surface.width,
                       (1 - (top + bottom) / 2) * DISPLAY_HEIGHT, 0.])
    width = (right - left) * surface.width
    height = (bottom - top) * DISPLAY_HEIGHT
    scale = 320 / max(width, height)
    camera = Orthographic('front', center, scale, 320)
    size = max(1, round(width * scale)), max(1, round(height * scale))
    # RGBA resizing premultiplies by alpha and erases the surrounding photo.
    photo = crop.photo.convert('RGB').resize(size, Image.Resampling.LANCZOS)
    photo.putalpha(crop.photo.getchannel('A').resize(size, Image.Resampling.LANCZOS))
    frame = Image.new('RGBA', (320, 320), (242, 239, 232, 0))
    frame.paste(photo, ((320 - photo.width) // 2, (320 - photo.height) // 2))
    return camera, frame


def _measure(candidate, camera, reference, openings):
    depth = rasterize([candidate.mesh], camera)[0]
    mask = np.isfinite(depth)
    holes = binary_fill_holes(mask) & ~mask
    outline = _iou(mask, reference)
    aperture = _iou(openings, holes) if openings.any() else None
    score = outline if aperture is None else .7 * outline + .3 * aperture
    return dict(id=candidate.label, method=candidate.method, silhouette=round(outline, 4),
                aperture=None if aperture is None else round(aperture, 4), score=round(score, 4))


def _panel(reference, camera, side, side_png, candidates):
    # The source RGB under the cut-out is retained so the reviewer can see
    # the neck join, rather than taking the automatic cut as ground truth.
    panel = Image.new('RGB', (320 * (1 + len(candidates)), 3 * 348), '#f2efe8')
    draw = ImageDraw.Draw(panel)

    def put(col, row, caption, picture):
        x, y = 320 * col, 348 * row
        draw.text((x + 10, y + 6), caption, fill='#183a39')
        panel.paste(picture, (x, y + 26))

    put(0, 0, 'PHOTO', reference.convert('RGB'))
    cut = Image.new('RGB', reference.size, '#f2efe8')
    cut.paste(reference, mask=reference.getchannel('A'))
    put(0, 1, 'INITIAL CUT', cut)
    with Image.open(io.BytesIO(side_png)) as im:
        hint = im.convert('RGBA').resize((320, 320), Image.Resampling.LANCZOS)
    flat = Image.new('RGB', hint.size, '#f2efe8')
    flat.paste(hint, mask=hint.getchannel('A'))
    put(0, 2, 'SIDE HINT', flat)
    sign = -1 if side == 'left' else 1
    for col, candidate in enumerate(candidates, 1):
        mesh = candidate.mesh
        origin = camera.center.copy()
        origin[2] = mesh.bounds.mean(0)[2]
        rotated = mesh.copy()
        rotated.apply_transform(trimesh.transformations.rotation_matrix(
            -sign * np.pi / 4, [0, 1, 0], origin))
        side_camera = Orthographic(side, origin, camera.scale, camera.size)
        for row, (caption, part, view) in enumerate([
            ('FRONT', mesh, camera), ('45 DEG', rotated, camera), ('SIDE', mesh, side_camera),
        ]):
            put(col, row, f'{candidate.label}  {caption}', render_camera([part], view, gray_mode=True))
    return encode_image(panel, 'PNG')


def select_ear(candidates, crop, surface, side, side_png, judge, rejected, publish=None):
    camera, reference = _reference(crop, surface)
    target = np.asarray(reference.getchannel('A')) > 128
    openings = binary_fill_holes(target) & ~target
    rows = [_measure(item, camera, target, openings) for item in candidates]
    eligible = []
    for item, row in zip(candidates, rows):
        if row['silhouette'] < .55 or (row['aperture'] is not None and row['aperture'] < .20):
            rejected.append({**row, 'reason': '对照同一张正面图，外轮廓或孔位偏差过大'})
        else:
            eligible.append((item, row))
    if not eligible:
        raise ValueError('没有通过共同轮廓和孔位检查的耳模，保留原版本')
    best, metrics = max(eligible, key=lambda pair: pair[1]['score'])
    report = dict(candidates=[row for _, row in eligible], rejected=rejected,
                  selected=best.label, source='geometry', reason='按共同轮廓及耳孔重合度选择')
    panel = _panel(reference, camera, side, side_png, [item for item, _ in eligible])
    if publish:
        report['imageUrl'] = publish(side, panel)
    if len(eligible) == 1:
        report.update(source='single', reason='仅此方案通过几何检查')
        return best, report
    decision = judge(side, panel, report['candidates'])
    if decision:
        label, reason = decision
        if label == 'reject':
            raise ValueError(f'{side} 侧白模全部未通过视觉核对，保留原版本。{reason}')
        for item, row in eligible:
            if item.label != label:
                continue
            if row['score'] + .06 < metrics['score']:
                report.update(reason='视觉建议与照片重合度偏差过大，改用几何最优项', visualChoice=label)
                break
            report.update(selected=label, source='vision', reason=reason)
            return item, report
    return best, report
