"""Agent 2: prepare the front evidence and optional AI-generated reference views."""
import io
import os
from functools import lru_cache, partial
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps
from scipy.ndimage import gaussian_filter1d, grey_opening, label

from .image_gen import generate_view, image_gen_status
from .foreground import remove_background
from .providers import ProviderError, post_json

ANGLES = {'right': '右侧正交 90° 视图', 'back': '背面正交 180° 视图',
          'left': '左侧正交 90° 视图', 'top': '正上方 90° 俯视图'}


def image_edit_configured():
    return image_gen_status()['imageEditConfigured']


def usable_reference(meta, *, texture=False):
    """Keep unverified generated images out of both geometry and texture fusion."""
    role = meta.get('role')
    if role in ('exclude', 'reference_only') or (texture and role == 'shape_only'):
        return False
    score = meta.get('score')
    if meta.get('consistent') is False or (score is not None and score < 70):
        return False
    if meta.get('source') == 'ai_inferred' and meta.get('provider') != 'user_supplied':
        return meta.get('consistent') is True and score is not None and score >= 70
    return True


def right_anchor(views, metadata, target):
    meta = metadata.get('right', {})
    return views.get('right') if target != 'right' and usable_reference(meta, texture=True) else None


def encode_image(image, format='JPEG'):
    output = io.BytesIO()
    image.save(output, format=format, **({'quality': 92, 'subsampling': 0} if format == 'JPEG' else {}))
    return output.getvalue()


def _decode(data, *, max_size=960, keep_alpha=False):
    with Image.open(io.BytesIO(data)) as image:
        if image.width * image.height > 25_000_000:
            raise ValueError('参考图像素过大')
        mode = 'RGBA' if keep_alpha and ('A' in image.getbands() or 'transparency' in image.info) else 'RGB'
        result = ImageOps.exif_transpose(image).convert(mode)
    result.thumbnail((max_size, max_size))
    return result


def _edit(prompt, *images):
    result = generate_view(prompt, list(images), _post=post_json)
    return _decode(result.data), result.hosted_url


@lru_cache(maxsize=1)
def _birefnet(path):
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    return ort.InferenceSession(path, sess_options=options, providers=['CPUExecutionProvider'])


def _grabcut(image):
    rgb = np.asarray(image)
    height, width = rgb.shape[:2]
    x = max(1, int(width * .025))
    y = max(1, int(height * .025))
    mask = np.zeros((height, width), np.uint8)
    result = cv2.grabCut(rgb, mask, (x, y, width - 2*x, height - 2*y),
                         np.zeros((1, 65)), np.zeros((1, 65)), 4, cv2.GC_INIT_WITH_RECT)[0]
    return (result == cv2.GC_FGD) | (result == cv2.GC_PR_FGD)


def _birefnet_mask(logits):
    # The ONNX output is a logit. Add only a local, supported border around
    # confident pixels and close tiny gaps without filling enclosed ear holes.
    core = (logits >= .20).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    near = cv2.dilate(core, kernel) > 0
    mask = (core > 0) | (near & (logits >= -.55))
    background, _ = label(~mask)
    exterior = np.unique(np.r_[background[0], background[-1], background[:, 0], background[:, -1]])
    closed = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, kernel) > 0
    return mask | (closed & np.isin(background, exterior) & (logits > -1.1))


def _segment(image):
    warnings = []
    cache = Path(os.getenv('U2NET_HOME', ''))
    bundled = cache / 'BiRefNet-general-epoch_244.onnx'
    path = os.getenv('QJQN_BIREFNET_ONNX') or (str(bundled) if bundled.is_file() else None)
    if path:
        try:
            if not Path(path).is_file():
                raise FileNotFoundError(path)
            session = _birefnet(path)
            pixels = np.asarray(image.resize((1024, 1024), Image.Resampling.LANCZOS), dtype=np.float32) / 255
            normalized = (pixels - (.485, .456, .406)) / (.229, .224, .225)
            tensor = normalized.transpose(2, 0, 1)[None].astype(np.float32)
            pred = session.run(None, {session.get_inputs()[0].name: tensor})[0][0, 0]
            alpha = cv2.resize(pred, image.size, interpolation=cv2.INTER_LINEAR)
            mask = _birefnet_mask(alpha)
            if mask.any():
                return mask, 'BiRefNet', warnings
            warnings.append('BiRefNet 未识别到前景')
        except Exception:
            # Optional weights can fail to load even when ONNXRuntime itself is available.
            warnings.append('BiRefNet 权重或推理不可用')
    if (cache / 'u2netp.onnx').is_file():
        try:
            alpha = np.asarray(remove_background(image))[:, :, 3]
            if (alpha > 150).any():
                return alpha > 150, 'U2NetP', warnings
        except (RuntimeError, ValueError, OSError, ImportError):
            warnings.append('U2NetP 不可用')
    try:
        return _grabcut(image), 'GrabCut', warnings
    except cv2.error:
        raise ValueError('无法提取器物前景，请尝试完整入镜且背景简单的照片') from None


def detect_reflection_cut(image, mask, *, correlation_floor=.28):
    """Find the top of a dark seam between a narrow foot and its reflected texture."""
    height, width = mask.shape
    if height < 80 or not mask.any():
        return None
    widths = gaussian_filter1d(mask.sum(axis=1).astype(float), max(1, height * .0025))
    broadest = int(np.argmax(widths))
    xs = np.flatnonzero(mask[broadest])
    if len(xs) < 20:
        return None
    center = round(float(np.median(xs)))
    radius = round(widths[broadest] * .22)
    gray = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2GRAY)[:, max(0, center-radius):min(width, center+radius)]
    gray = cv2.GaussianBlur(gray, (3, 3), 0).astype(np.float32)
    luminance = gaussian_filter1d(gray.mean(axis=1), max(1, height * .0015))
    gap = max(3, round(height * .008))
    reach = max(gap + 6, round(height * .046))
    offsets = np.arange(gap, reach, max(1, height // 600))
    lookback = max(4, round(height * .024))
    candidates = []
    for row in range(round(height * .62), min(height - reach, round(height * .96))):
        above_width = widths[row - lookback:row - gap].mean()
        below_width = widths[row + gap:row + reach].mean()
        if above_width < widths[broadest] * .23 or not .3 <= widths[row] / above_width <= .94:
            continue
        if not .48 <= below_width / above_width <= 1.3:
            continue
        above, below = gray[row - offsets, ::2], gray[row + offsets, ::2]
        foreground, reflection = float(above.mean()), float(below.mean())
        if foreground < 18 or not .24 <= reflection / foreground <= .93:
            continue
        seam = luminance[row] / max(1, min(foreground, reflection))
        if seam > .68:
            continue
        a, b = above - foreground, below - reflection
        correlation = float(np.sum(a * b) / max(1, np.linalg.norm(a) * np.linalg.norm(b)))
        if correlation >= correlation_floor:
            candidates.append((correlation + .18 * (1 - seam), row, foreground))
    if not candidates:
        return None
    _, seam_row, foreground = max(candidates)
    # Cut at the top edge of the dark seam, before the mirrored object starts.
    row = seam_row
    while row > seam_row - gap and luminance[row - 1] < foreground * .32:
        row -= 1
    return row / height


def _has_side_notch(mask, x, y):
    """Flag a sustained inward jump in a weakly segmented body silhouette."""
    height, width = np.ptp(y) + 1, np.ptp(x) + 1
    body = slice(round(height * .36), round(height * .90))
    crop = mask[y.min():y.max() + 1, x.min():x.max() + 1]
    for edge in (crop.argmax(axis=1), crop[:, ::-1].argmax(axis=1)):
        smooth = grey_opening(edge, size=max(7, round(height * .14)))
        notches, count = label((edge - smooth)[body] > max(4, width * .018))
        if count and np.bincount(notches)[1:].max() >= max(5, round(height * .015)):
            return True
    return False


def _foreground(image, diagnosis=None, *, manual_cut=None, require_intact_outline=True):
    if image.mode == 'RGBA' and image.getchannel('A').getextrema()[0] < 128:
        mask, method, warnings = np.asarray(image.getchannel('A')) > 128, '原照透明前景', []
    else:
        mask, method, warnings = _segment(image.convert('RGB'))
    cut = None
    if diagnosis is not None:
        local = None
        if manual_cut is None:
            local = detect_reflection_cut(image, mask, correlation_floor=.42 if diagnosis.get('hasReflection') is False else .28)
        vision = diagnosis.get('bottomCut')
        for ratio, source in ((manual_cut, 'manual'), (local, 'auto')):
            if ratio is not None:
                cut = {'ratio': ratio, 'source': source, 'row': round(image.height * ratio), 'height': image.height}
                break
        if local is not None and vision is not None and abs(vision - local) > .035:
            warnings.append('视觉建议与像素分界不一致，已采用检测到的反射分界')
        elif manual_cut is None and local is None and vision is not None:
            warnings.append('照片中未确认视觉模型建议的倒影分界，已保留器足')
    if cut:
        clipped = mask.copy()
        clipped[cut['row']:] = False
        removed = int(mask.sum() - clipped.sum())
        if removed and clipped.sum() >= mask.sum() * .65:
            mask = clipped
            cut['removedPixels'] = removed
        else:
            if removed:
                warnings.append('候选切线将裁去过多前景，已保留原始器足')
            cut = None
    regions, count = label(mask)
    if not count:
        raise ValueError('照片中未提取到器物前景')
    sizes = np.bincount(regions.ravel())
    sizes[0] = 0
    mask = regions == sizes.argmax()
    y, x = np.where(mask)
    if np.ptp(y) < 20 or np.ptp(x) < 10 or mask.mean() < .015:
        raise ValueError('器物前景太小，请上传完整入镜的照片')
    if require_intact_outline and method in {'U2NetP', 'GrabCut'} and _has_side_notch(mask, x, y):
        raise ValueError('备用分割在器身边缘留下明显缺口。已暂停出模，请启用 BiRefNet 或换用器身边缘清晰的照片。')
    rgba = image.convert('RGBA')
    rgba.putalpha(Image.fromarray(mask.astype(np.uint8) * 255))
    return rgba, method, warnings, cut


def _frame(foreground, size=800, *, transparent=False):
    foreground = foreground.crop(foreground.getbbox())
    margin = round(size * .08)
    available = size - 2 * margin
    scale = available / max(foreground.size)
    resized = foreground.resize(tuple(max(1, round(n * scale)) for n in foreground.size), Image.Resampling.LANCZOS)
    image = Image.new('RGBA' if transparent else 'RGB', (size, size), (240, 239, 235, 0) if transparent else '#f0efeb')
    image.paste(resized, ((size-resized.width)//2, (size-resized.height)//2),
                None if transparent else resized.getchannel('A'))
    return image


def measure_paired_depth(front, side):
    """Measure the body in two silhouettes after independent height normalization."""
    def body_ratio(image):
        mask = np.asarray(image.getchannel('A')) > 128
        rows, cols = np.nonzero(mask)
        if not len(rows):
            raise ValueError('照片没有可测量的器物前景')
        top, bottom = int(rows.min()), int(rows.max())
        height = bottom - top + 1
        if height < 30 or np.ptp(cols) < 12:
            raise ValueError('器物完整入镜后才能测量厚宽比')
        body = mask[top + round(height * .28):top + round(height * .77)]
        widths = body.shape[1] - body.argmax(axis=1) - body[:, ::-1].argmax(axis=1)
        widths = widths[body.any(axis=1)]
        if len(widths) < height * .35:
            raise ValueError('器身轮廓不连续，请检查侧面照片')
        # A sustained near-maximum is less sensitive to tiny detached projections.
        return float(np.quantile(widths, .9)) / height

    front_ratio, side_ratio = body_ratio(front), body_ratio(side)
    return {'frontWidthHeight': round(front_ratio, 4), 'sideWidthHeight': round(side_ratio, 4),
            'ratio': round(float(np.clip(side_ratio / front_ratio, .22, 1.15)), 4)}


def purify(original, diagnosis, *, cloud=False, instruction=None, manual_cut=None):
    image = _decode(original, keep_alpha=True)
    warnings = []
    defects = [name for key, name in (
        ('hasReflection', '桌面倒影'), ('hasWatermark', '画面水印'),
        ('hasSpecularGlare', '玻璃反光与强高光'), ('hasOcclusion', '外物遮挡'), ('hasTilt', '轻微拍摄倾斜'),
    ) if diagnosis[key]]
    can_edit = cloud and image_edit_configured()
    local_error = None
    try:
        front, method, warnings, cut = _foreground(image, diagnosis, manual_cut=manual_cut)
    except ValueError as exc:
        local_error = exc
        cut = None
    if can_edit and (defects or instruction):
        prompt = ('生成一张同一件瓷器的标准正视修复参考图，浅灰纯色背景，完整保留器足、口沿、附件开孔和原图纹饰。'
                  '移除下列干扰，禁止补画原图清楚展示的纹饰或铭文，输出一张完整器物图。'
                  f'干扰：{defects}。位置：{diagnosis["regions"]}。')
        if instruction:
            prompt += f'定向修改要求：{instruction}'
        try:
            reference = image.crop((0, 0, image.width, cut['row'])) if cut else image
            generated, _ = _edit(prompt, encode_image(reference.convert('RGB')))
            edited_front, edited_method, edited_warnings, _ = _foreground(generated)
            return edited_front, edited_method, True, warnings + edited_warnings, cut
        except ProviderError:
            if instruction:
                raise
            warnings.append('图像编辑失败，使用原照片进行本地分割')
        except ValueError:
            if instruction:
                raise
            warnings.append('编辑图无法提取器物，改用原照片前景')
    if local_error is not None:
        raise local_error
    return front, method, False, warnings, cut


def cloud_front(front):
    return encode_image(_frame(front))


def generate_reference(front, diagnosis, angle, *, anchor=None, guidance=None, recipe=None, prefer_hosted=False,
                       save_source=None):
    from .vision_agent import validate_generated_view

    source = cloud_front(front)
    recipe = recipe or {}
    ratio = (diagnosis.get('sideEvidence') or {}).get('ratio')
    prior = f'器型：{diagnosis["type"]}。附件：{diagnosis["attachments"]}。'
    if ratio:
        prior += f'侧视厚度约为正面宽度的 {ratio:.0%}。'
    if diagnosis.get('axisSymmetric') is True:
        prior += '主体参考旋转对称，按可见证据摆放附件。'
    prompt = (f'第一张是正面参考，输出同一器物的单张正投影{ANGLES[angle]}。{prior}'
              '只移动相机。保持口沿厚度、颈肩转折高度、足部、釉色、残损、附件数量和相对粗细。'
              '保留可见不对称，不把正面图案直接复制到背面。看不到的地方仅延续基础釉色，不增加纹样、部件或文字。'
              '器物完整居中，保持垂直与等尺度，浅灰纯色背景，无地面倒影。')
    if recipe.get('preservationNotes'):
        prompt += '同件实拍中需要保留的特征为' + recipe['preservationNotes']
    if recipe.get('attachmentType') == 'hanging_rings':
        prompt += '分别表现与主体连接的固定耳和穿过耳孔的独立垂环。保留遮挡关系和可见间隙，不把垂环画成器壁浮雕。'
    if anchor is not None:
        prompt += '第二张是右侧参考图，用于保持器型与釉色一致。'
    if angle == 'top':
        prompt += '镜头垂直向下，清楚展示薄口沿、内腔或真实盖钮。'
        if recipe.get('mouthExpected') == 'open':
            prompt += '清晰展示空心敞口和内壁素釉，禁止画作封闭圆盖。'
        if recipe.get('hasGoldRim'):
            prompt += '保留口沿窄金边。'
    if guidance:
        prompt += f'定向修改要求：{guidance}'
    inputs = [source, *([cloud_front(open_reference(anchor))] if anchor is not None else [])]

    def rank(meta):
        return (meta['consistent'] is True and (meta['score'] or 0) >= 70, meta['score'] or 0)

    best = None
    attempts = 0
    for _ in range(2):
        attempts += 1
        try:
            result = generate_view(prompt, inputs, prefer_hosted=prefer_hosted)
            source_image = _decode(result.data, max_size=2048 if save_source else 960, keep_alpha=bool(save_source))
            foreground, method, warnings, _ = _foreground(source_image, require_intact_outline=False)
            framed = _frame(foreground, transparent=True)
            data = encode_image(framed, 'PNG')
            review = validate_generated_view(source, cloud_front(framed), angle, recipe)
        except (ProviderError, ValueError) as exc:
            if best is not None:
                break
            if attempts == 2:
                raise ProviderError('参考图生成或前景提取失败') from exc
            continue
        candidate = (data, result.hosted_url, {
            'source': 'ai_inferred', 'score': review['score'], 'provider': result.provider,
            'warning': '；'.join([*warnings, *review['defects']]) or None,
            'consistent': review['consistent'], 'segmentation': method, 'mouthExpected': review.get('mouthExpected'),
        })
        if best is None or rank(review) > rank(best[2]):
            best = candidate
            best_foreground = foreground
        if review['score'] is None or (review['consistent'] and review['score'] >= 70):
            break
        prompt += '。纠偏要求：' + (review['retryGuidance'] or '严格对照原件器口、肩线、器足和附件')
    best[2]['attempts'] = attempts
    if save_source is not None and best[2]['consistent'] is True and (best[2]['score'] or 0) >= 70:
        best[2]['partSourceUrl'] = save_source(best_foreground)
    return best


def open_reference(data):
    with Image.open(io.BytesIO(data)) as image:
        return image.convert('RGBA')


def synthesize(front, diagnosis, instruction=None, *, side=None, side_uploaded=False, recipe=None, on_view=None,
               prefer_hosted=False, real_references=None, generate_ai=True, include_top=True, save_part_source=None):
    views, hosted, meta = {}, {}, {}
    real_references = dict(real_references or {})
    if side is not None or side_uploaded:
        real_references.setdefault('right', (side, {}))
    recipe = recipe or {}
    for angle, (photo, details) in real_references.items():
        meta[angle] = {'source': 'real_photo', 'score': None, 'attempts': 0, 'provider': None,
                       'role': recipe.get('viewRoles', {}).get(angle, 'shape_texture'),
                       'warning': '实拍前景未通过核验，仅供预览' if photo is None else None, **details}
        if photo is not None:
            views[angle] = encode_image(_frame(photo, transparent=True), 'PNG')
            if save_part_source is not None and angle in ('left', 'right'):
                meta[angle]['partSourceUrl'] = save_part_source(angle, photo)
    for angle in ANGLES:
        if angle == 'top' and not include_top and angle not in real_references:
            continue
        if angle not in meta and generate_ai and angle in recipe.get('generateAngles', ANGLES) and image_edit_configured():
            try:
                save_source = (partial(save_part_source, angle)
                               if save_part_source is not None and angle in ('left', 'right') else None)
                data, url, meta[angle] = generate_reference(
                    front, diagnosis, angle, anchor=right_anchor(views, meta, angle),
                    guidance=instruction, recipe=recipe,
                    prefer_hosted=prefer_hosted, save_source=save_source)
                views[angle] = data
                if url:
                    hosted[angle] = url
            except ProviderError:
                meta[angle] = {'source': 'ai_inferred', 'score': None, 'attempts': 2, 'provider': None,
                               'warning': '该视角生成失败'}
        if on_view and angle in meta:
            on_view(angle, views.get(angle), hosted.get(angle), meta[angle])
    return views, hosted, meta


def view_grid(front, views):
    grid = Image.new('RGB', (240 * (1 + len(views)), 240), '#f0efeb')
    images = [_frame(front), *(_frame(open_reference(views[key])) for key in ANGLES if key in views)]
    for index, image in enumerate(images):
        grid.paste(image.resize((240, 240), Image.Resampling.LANCZOS), (index * 240, 0))
    return grid
