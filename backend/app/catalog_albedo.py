"""Remove photographic lighting from the catalog's measured surface colors."""

from functools import lru_cache
from io import BytesIO

import cv2
import numpy as np
from PIL import Image, ImageCms, ImageOps
from scipy.ndimage import gaussian_filter1d


ALBEDO_MODEL = 'prs-eth/marigold-iid-lighting-v1-1'
ALBEDO_REVISION = '08c3930bb641abf786ba44ce92547507ebefbc16'

# Neutral exposure references from the same photographs, in linear light.
_DIFFUSE_GAIN = {'cma-76524': 1.12}
_ENGRAVING_START = {'cma-76524': .14, 'cma-140168': .083}
# Visible span of the carved bands, normal gain, and correction to body exposure.
_CARVED_GLAZE = {
    'cma-284746': (.101, .959, 1.43, 0),
    'cma-311692': (.116, .943, 1.48, .155),
}
# Contact shadow where the gourd's lobes meet and where the molded
# handles meet the wall. Positions are fractions of the cropped photo height.
_CAST_SHADOWS = {
    'cma-94798': {'bands': ((.520, .599),), 'protect_kiln_marks': False},
    'cma-140187': {'bands': ((.31, .56), (.85, .98)), 'protect_kiln_marks': True},
}
_LUMINANCE = np.array([.2126, .7152, .0722], dtype=np.float32)
_CODE_VALUES = np.arange(256, dtype=np.float32) / 255
_LINEAR_RGB = np.where(_CODE_VALUES <= .04045, _CODE_VALUES / 12.92,
                       ((_CODE_VALUES + .055) / 1.055)**2.4)


@lru_cache(maxsize=1)
def _pipeline(device):
    import torch
    from diffusers import MarigoldIntrinsicsPipeline
    from huggingface_hub import snapshot_download

    path = snapshot_download(ALBEDO_MODEL, revision=ALBEDO_REVISION,
                             allow_patterns=['*.json', '*.txt', '*.fp16.safetensors'])
    cuda = str(device).startswith('cuda')
    pipeline = MarigoldIntrinsicsPipeline.from_pretrained(
        path, variant='fp16', torch_dtype=torch.float16 if cuda else torch.float32,
        local_files_only=True, use_safetensors=True,
    )
    if cuda:
        pipeline.enable_model_cpu_offload(device=device)
    pipeline.set_progress_bar_config(disable=True)
    return pipeline


def _estimate_intrinsics(image, device):
    import torch

    pipe = _pipeline(device)
    result = pipe(image, generator=torch.Generator(device='cpu').manual_seed(2491),
                  num_inference_steps=6, ensemble_size=3, processing_resolution=1024,
                  match_input_resolution=False, batch_size=1)
    names = pipe.target_properties['target_names']
    prediction = result.prediction[[names.index(name) for name in ('albedo', 'shading', 'residual')]]
    if not np.isfinite(prediction).all():
        raise ValueError('Albedo inference produced invalid pixels')
    return prediction


def _blur(image, sigma):
    if sigma < 8:
        return cv2.GaussianBlur(image, (0, 0), sigma)
    height, width = image.shape[:2]
    downsample = max(2, round(sigma / 4))
    reduced = cv2.resize(image, ((width + downsample - 1) // downsample,
                                 (height + downsample - 1) // downsample), interpolation=cv2.INTER_AREA)
    return cv2.resize(cv2.GaussianBlur(reduced, (0, 0), sigma / downsample), (width, height))


def _detail_confidence(photo, shading, residual, distance, scale):
    # The residual is up to scale. Treat large predictions as a confidence
    # penalty and also look for clipped neutral peaks in the real color image.
    peak = np.minimum(photo.min(axis=2), .9)
    clipped = np.clip((peak - .67) / .17, 0, 1)
    specular = np.maximum(np.clip((residual - .08) / .16, 0, 1), clipped)
    spread = max(3, round(7 * scale))
    specular = _blur(cv2.dilate(specular, np.ones((spread, spread), np.uint8)), 2 * scale)
    luminance = photo @ _LUMINANCE
    foreground = np.clip((distance - 4 * scale) / (13 * scale), 0, 1)
    reliability = foreground * (1 - specular) * np.clip((luminance - .016) / .065, 0, 1)

    # Stop luminance transfer around the model's shadow boundaries. Chroma can
    # still contribute there because its log ratio cancels scalar shading.
    light = _blur(shading, 3.4 * scale)
    gx = cv2.Sobel(light, cv2.CV_32F, 1, 0, ksize=3, scale=.125)
    gy = cv2.Sobel(light, cv2.CV_32F, 0, 1, ksize=3, scale=.125)
    edge = cv2.magnitude(gx, gy) * scale
    return reliability, np.clip((.016 - edge) / .013, 0, 1), specular


def _engraving_height(photo_lightness, confidence, shadow_free, scale, start, *, end=.985):
    """Find the recessed strokes that remain visible in the white glaze photos."""
    height = len(photo_lightness)
    vertical = np.linspace(0, 1, height, dtype=np.float32)[:, None]
    body = np.clip((vertical - start) / .05, 0, 1) * np.clip((end - vertical) / .04, 0, 1)
    # Band-pass filters reject the broad photographic light falloff, and a
    # soft threshold keeps sensor grain from becoming bumps in the glaze.
    detail = _blur(photo_lightness, 1.5 * scale) - _blur(photo_lightness, 7 * scale)
    grooves = -np.clip(-detail - .0032, 0, .022)
    height = _blur(grooves, 1.15 * scale) * confidence * shadow_free * body
    return Image.fromarray(np.rint(128 + height * 4800).astype(np.uint8))


def _srgb_image(linear):
    srgb = np.where(linear <= .0031308, linear * 12.92, 1.055 * linear**(1 / 2.4) - .055)
    return Image.fromarray(np.rint(srgb * 255).astype(np.uint8))


def _source_glaze_reflectance(photo, diffuse, residual, mask, extents):
    """Correct the photographed turquoise glaze with a scalar illumination field."""
    height, width = mask.shape
    left, right, mask_width = extents
    rows = np.arange(height, dtype=np.float32)
    source_rows = rows * ((len(left) - 1) / (height - 1))
    position = np.arange(len(left))
    scale_x = (width - 1) / (mask_width - 1)
    center = np.interp(source_rows, position, (left + right) * .5).astype(np.float32) * scale_x
    radius = np.interp(source_rows, position, (right - left) * .5).astype(np.float32) * scale_x

    # Measure the light falloff across corresponding parts of each vessel row.
    # The foreground weighting keeps the backdrop out of the fitted light.
    fraction = np.linspace(-1, 1, 257, dtype=np.float32)
    columns = center[:, None] + radius[:, None] * fraction
    vertical = np.broadcast_to(rows[:, None], columns.shape).copy()

    def sample(image):
        return cv2.remap(image, columns, vertical, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    photo_light = np.log(np.maximum(photo @ _LUMINANCE, .005))
    illumination = sample(photo_light)
    valid = (sample(mask.astype(np.float32)) > .98) & (np.abs(fraction) < .985)
    valid &= sample(residual) < .13
    # The narrow bronze lip and silhouette endpoints are excluded from the
    # light fit. Their actual colors are still sampled in the output below.
    valid[:round(.025 * height)] = False
    valid[round(.994 * height):] = False
    moments = np.stack((illumination * valid, valid), axis=2, dtype=np.float32)
    filtered = cv2.GaussianBlur(moments, (0, 0), sigmaX=4.5, sigmaY=max(2, height * .0045))
    illumination = filtered[..., 0] / np.maximum(filtered[..., 1], 1e-4)
    center_slice = slice(109, 148)
    observed_center = filtered[:, 128, 1] > .12
    observed_rows = valid[:, center_slice].any(axis=1)
    if not observed_center.any() or not observed_rows.any():
        raise ValueError('The glaze photo has no reliable illumination samples')
    center_illumination = np.interp(rows, rows[observed_center], illumination[observed_center, 128])
    for column, samples in enumerate(illumination.T):
        measured = filtered[:, column, 1] > .12
        illumination[:, column] = np.interp(rows, rows[measured], samples[measured]) if measured.any() else center_illumination

    reference = np.log(np.maximum(np.median(sample(diffuse @ _LUMINANCE)[:, center_slice], axis=1), .055))
    reference = np.interp(rows, rows[observed_rows], reference[observed_rows]).astype(np.float32)
    reference = gaussian_filter1d(reference, max(2, height * .014))
    log_gain = gaussian_filter1d(reference[:, None] - illumination, max(1, height * .0023), axis=0)

    photo_columns = np.arange(width, dtype=np.float32)
    horizontal = (photo_columns - center[:, None]) / np.maximum(radius[:, None], 1)
    lookup = (horizontal.clip(-.985, .985) + 1) * ((fraction.size - 1) / 2)
    scanlines = np.broadcast_to(rows[:, None], lookup.shape).copy()
    light_gain = cv2.remap(log_gain, lookup, scanlines, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    # Bound correction on the thin metal rim and separately projected ears.
    # Smooth material masks avoid creating new edges in the corrected colors.
    relative_height = rows[:, None] / height
    rim = np.clip((.031 - relative_height) / .006, 0, 1)
    warm = np.clip((photo[..., 0] / np.maximum(photo[..., 1], .007) - .67) / .24, 0, 1)
    light_gain -= rim * warm * np.maximum(light_gain - .16, 0)
    # The visible inner lip is lit directly. The deep neck's gain does not
    # apply to this strip, where the camera recorded an exposed surface.
    inside = np.clip((.016 - relative_height) / .005, 0, 1) * (1 - warm)
    light_gain -= inside * np.maximum(light_gain - .04, 0)
    ears = np.clip((np.abs(horizontal) - .96) / .07, 0, 1) * np.clip((relative_height - .085) / .018, 0, 1)
    ears *= np.clip((.32 - relative_height) / .02, 0, 1)
    light_gain -= ears * np.maximum(light_gain - .55, 0)
    expected = cv2.remap(illumination, lookup, scanlines, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    confidence = np.maximum(np.clip((residual - .105) / .1, 0, 1), rim * warm)
    glint = confidence * np.clip(photo_light - expected - .09, 0, .65)
    rgb = photo * np.exp(light_gain.clip(-.82, 1.7) - glint)[..., None]
    # Avoid clipping individual channels on the metal trim and light glaze.
    return _srgb_image(rgb / np.maximum(rgb.max(axis=2, keepdims=True), 1))


def _smooth_weight(value):
    value = np.clip(value, 0, 1)
    return value**2 * (3 - 2 * value)


def _green_jar_reflections(photo, base, residual, bounds, scale):
    """Remove the measured lamp reflections on the Tang green-glazed jar."""
    height, width = residual.shape
    left, top, right, bottom = bounds
    x = np.linspace(left, right, width, dtype=np.float32)[None, :]
    y = np.linspace(top, bottom, height, dtype=np.float32)[:, None]
    residual = _blur(residual, 9 * scale)
    # Centers, radii and residual floors in the 1024 px reference photo.
    # The last two spots are just below the central applied ornament.
    below_right_wing = _smooth_weight((y - 354 - .20 * (x - 515)) / 15)
    below_center = _smooth_weight((y - 387) / 11)
    spots = (
        (458, 174, 86, 15, .024, 1), (469, 236, 69, 17, .022, 1),
        (651, 306, 24, 34, .056, 1), (650, 371, 27, 33, .055, 1),
        (542, 391, 40, 49, .026, below_right_wing), (471, 398, 48, 31, .029, below_center),
    )
    specular = np.zeros_like(residual)
    for cx, cy, rx, ry, floor, support in spots:
        distance = np.sqrt(((x - cx) / rx)**2 + ((y - cy) / ry)**2)
        region = _smooth_weight((1 - distance) / .53) * support
        np.maximum(specular, region * np.maximum(residual - floor, 0), out=specular)
    specular = np.minimum(specular, .21)

    # Estimate the additive lamp component in linear RGB at a wider scale
    # than the photograph's glaze grain. Keep the measured fine color ratios.
    coarse = _blur(photo, 9 * scale)
    neutral = (coarse.min(axis=2) + .018) / (coarse.max(axis=2) + .018)
    excess = 4.3 * specular * (.76 + .24 * _smooth_weight((neutral - .55) / .30))
    cleaned = coarse - np.minimum(excess, .55 * coarse.min(axis=2))[..., None]
    base_luma = base @ _LUMINANCE
    tint = (cleaned @ _LUMINANCE / np.maximum(base_luma, .01))[..., None] * base
    mix = .37 * _smooth_weight((specular - .042) / .106)
    cleaned += (tint - cleaned) * mix[..., None]
    cleaned *= np.exp(-2.95 * np.maximum(specular - .012, 0))[..., None]
    return photo + photo * ((cleaned - coarse) / np.maximum(coarse, .002)), specular


def _green_jar_reflectance(photo, base, shading, residual, mask, bounds, extents):
    """Keep the jar's pigments and grain while correcting measured light variation."""
    scale = max(.5, max(mask.shape) / 2000)
    distance = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_5)
    diffuse, specular = _green_jar_reflections(photo, base, residual, bounds, scale)
    rows = np.linspace(0, 1, len(mask), dtype=np.float32)[:, None]
    # Estimate broad shading from the adjacent green glaze. The much lighter
    # amber and cream pigments would bias an exposure fit to predicted albedo.
    green = (diffuse[..., 1] + .012) / (diffuse[..., 0] + .012)
    glaze = _smooth_weight((green - 1.08) / .18)
    weight = np.clip((distance - 7 * scale) / (15 * scale), 0, 1) * (.16 + .84 * glaze)
    weight *= 1 - .86 * _smooth_weight(specular / .16)
    shade = shading @ _LUMINANCE
    log_shade = np.log(shade + .045)
    field = _blur(log_shade * weight, 64 * scale) / np.maximum(_blur(weight, 64 * scale), .004)
    broad = (.71 * (np.log(.865) - field)).clip(-.245, .31)
    # The glaze and exposed clay are darker near the foot in the source.
    foot = _smooth_weight((rows - .79) / .14)
    broad -= foot * np.maximum(broad - .14, 0)
    # Lift short shadows at the shoulder where the inferred shading drops
    # relative to the broad field. Leave the neck and foot color breaks sharp.
    shoulder = _smooth_weight((rows - .155) / .034) * _smooth_weight((.51 - rows) / .075)
    cast = np.clip(field - _blur(log_shade, 3.4 * scale) - .52, 0, .34)
    broad += cast * shoulder

    # Foreshortened plain glaze contains real side shadow. Fit its exposure
    # against the model's albedo near the silhouette of the neck and belly,
    # leaving the brighter pigments on the decorated shoulder intact.
    photo_light = photo @ _LUMINANCE
    albedo_light = base @ _LUMINANCE
    reliable = np.clip((distance - 3 * scale) / (6 * scale), 0, 1)
    reliable *= np.clip((photo_light - .002) / .014, .12, 1)
    reliable *= np.clip((shade - .018) / .095, .12, 1) * (1 - .92 * _smooth_weight(specular / .11))
    edge_gain = _fitted_illumination(np.log(photo_light + .0025), np.log(albedo_light + .0025),
                                     np.log(shade + .018), reliable, scale).clip(-1.05, 2.18)
    left, right, mask_width = extents
    x_scale = (mask.shape[1] - 1) / (mask_width - 1)
    sample_rows = rows[:, 0] * (len(left) - 1)
    source_rows = np.arange(len(left))
    center = np.interp(sample_rows, source_rows, (left + right) * .5).astype(np.float32)[:, None] * x_scale
    radius = np.interp(sample_rows, source_rows, (right - left) * .5).astype(np.float32)[:, None] * x_scale
    horizontal = np.abs(np.arange(mask.shape[1], dtype=np.float32) - center) / np.maximum(radius, 1)
    edge = _smooth_weight((horizontal - .53) / .21)
    plain = np.maximum(_smooth_weight((rows - .425) / .125), _smooth_weight((.170 - rows) / .045))
    broad += edge * plain * (edge_gain + np.log(1.20) - broad)
    diffuse *= np.exp(broad)[..., None]
    return _srgb_image(diffuse / np.maximum(diffuse.max(axis=2, keepdims=True), 1))


def _fitted_illumination(photo_light, albedo_light, shade_light, weight, scale):
    """Fit scalar log exposure while retaining the photograph's pigment boundaries."""
    height, width = photo_light.shape
    step = max(height, width) / 480
    size = (min(width, round(width / max(step, 1))), min(height, round(height / max(step, 1))))
    log_gain = (albedo_light - photo_light).clip(-1.5, 2.6)
    measured = cv2.resize(np.stack((log_gain * weight, shade_light * weight,
                                    albedo_light * weight, weight), axis=-1),
                          size, interpolation=cv2.INTER_AREA)
    broad = max(2.5, min(size) * .047)

    def fit(sigma):
        moments = cv2.GaussianBlur(measured, (0, 0), sigma)
        return moments[..., :3] / np.maximum(moments[..., 3:], 1e-5)

    coarse = fit(broad)
    narrow = fit(max(1, 3.5 * scale / max(step, 1)))
    # Remove a narrower shadow only if both the predicted shading and the
    # measured exposure ratio support it. Reduce correction at pigment changes.
    gain_detail, shade_detail, pigment_detail = np.moveaxis(narrow - coarse, -1, 0)
    support = np.clip((-gain_detail * np.sign(shade_detail) - .02) / .10, 0, 1)
    support *= np.clip((np.abs(shade_detail) - .5 * np.abs(pigment_detail)) / .12, 0, 1)
    edge = np.sign(gain_detail) * np.minimum(np.abs(gain_detail), np.abs(shade_detail))
    correction = coarse[..., 0] + support * edge.clip(-.50, .50)
    return cv2.resize(correction, (width, height), interpolation=cv2.INTER_LINEAR)


def _incised_glaze(photo, base, shading_log, residual, distance, scale, gain, start, *, photo_chroma=False):
    """Remove colored cast light from the two documented single-glaze carvings."""
    confidence, shadow_free, specular = _detail_confidence(photo, shading_log, residual, distance, scale)
    rgb = np.log(photo + .0025)
    material = np.log(base + .0025)
    reference = distance > 16 * scale
    color = np.median(material[reference], axis=0)
    # These pale jars have one glaze. Keep the source's small color and tone
    # variations, while fitting the hard lighting break in the jar photograph.
    weight = np.clip((distance - 2 * scale) / (5 * scale), 0, 1) * (1 - .985 * specular)
    source = _blur(rgb * weight[..., None], 17 * scale)
    support = _blur(weight, 17 * scale)
    local = source / np.maximum(support[..., None], .004)
    narrow_weight = _blur(weight, 4.2 * scale)
    narrow = _blur(rgb * weight[..., None], 4.2 * scale) / np.maximum(narrow_weight[..., None], .004)
    shade_edge = np.abs(_blur(shading_log, 4.2 * scale) - _blur(shading_log, 17 * scale))
    definite_shadow = np.clip((shade_edge - .020) / .105, 0, 1) * np.clip((narrow_weight - .08) / .35, 0, 1)
    local += (narrow - local) * definite_shadow[..., None]
    reference_light = (color @ _LUMINANCE) + .16 * (_blur(material @ _LUMINANCE, 27 * scale) - color @ _LUMINANCE)
    reference = reference_light[..., None] + color - color @ _LUMINANCE
    if photo_chroma:
        # The upper shoulder has the same pale glaze as the lower body.
        # Its well-exposed area provides channel ratios in linear sRGB.
        rows, cols = distance.shape
        shoulder = np.s_[round(.22 * rows):round(.31 * rows), round(.42 * cols):round(.59 * cols)]
        shoulder_photo = photo[shoulder]
        measured = (distance[shoulder] > 16 * scale) & (specular[shoulder] < .80)
        measured &= shoulder_photo.max(axis=2) < .90
        if measured.any():
            source = shoulder_photo[measured]
            source_color = np.median(source, axis=0)
            old_color = np.exp(color) - .0025
            source_color *= (old_color @ _LUMINANCE) / max(source_color @ _LUMINANCE, .01)
            reference += np.log(source_color + .0025) - color
    detail = np.clip(rgb - local, -.23, .22)
    # Keep the incisions in the tangent-space relief. A highlight or a hard
    # cast edge cannot become a second, painted version of the same relief.
    detail_weight = (1 - specular) * (.36 + .52 * shadow_free)
    detail_weight *= np.clip((support - .01) / .25, 0, 1)
    height = _engraving_height(rgb @ _LUMINANCE, confidence, shadow_free, scale, start)
    recess = 128 - np.asarray(height, dtype=np.float32)
    groove = cv2.dilate(recess, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    detail_weight *= 1 - .84 * np.clip(groove / 26, 0, 1)
    result = (np.exp(reference + detail * detail_weight[..., None]) - .0025) * gain
    return _srgb_image(result.clip(0, 1)), height


def _remove_cast_shadows(color, photo, base, shade_light, mask, scale, *, bands, protect_kiln_marks):
    """Correct the deep cast shadows confirmed in the catalog source photos."""
    base_light = base @ _LUMINANCE
    photo_light = photo @ _LUMINANCE
    # The brown kiln marks have a real red excess. Retain that pigment when
    # it overlaps the same band as a cast shadow or the exposed clay foot.
    if protect_kiln_marks:
        warmth = photo[..., 0] / np.maximum(photo[..., 1], .003)
        glaze = 1 - np.clip((warmth - 1.08) / .20, 0, 1)
        reference_mask = mask & (glaze > .8)
    else:
        glaze = 1
        reference_mask = mask
    reference = np.median(base_light[reference_mask if reference_mask.any() else mask])
    local = _blur(base_light, 4 * scale)
    target = np.maximum(local, .91 * reference)
    intensity = color @ _LUMINANCE
    delta = np.log((target + .0025) / (intensity + .0025))
    shade = np.clip((.56 - shade_light) / .29, 0, 1)
    if not protect_kiln_marks:
        shade = np.maximum(shade, np.clip((.22 - photo_light) / .10, 0, 1))
    rows = np.linspace(0, 1, mask.shape[0], dtype=np.float32)
    region = np.zeros(rows.shape, dtype=np.float32)
    for start, end in bands:
        edge = min(.017, (end - start) / 3)
        weight = np.clip(np.minimum(rows - start, end - rows) / edge, 0, 1)
        region = np.maximum(region, weight**2 * (3 - 2 * weight))
    strength = region[:, None] * shade * glaze
    gain = np.clip(delta - .04, 0, 2.5) * strength
    color *= np.exp(gain[..., None])
    # Deep or clipped shadows have unreliable channel ratios. Interpolate
    # the small unmeasured areas toward the same glaze's predicted color.
    uncertain = strength * np.clip((.065 - photo_light) / .042, 0, .88)
    if not protect_kiln_marks:
        uncertain = strength * np.clip((.16 - photo_light) / .10, 0, .96)
    chroma = base / np.maximum(base_light[..., None], .015)
    color += (chroma * target[..., None] - color) * uncertain[..., None]


def _longquan_glaze(rgb, photo, photo_light, shade_light, residual, distance, scale, bounds, extents):
    """Restore the ring-handled bottle's glaze exposure without flattening its iron spots."""
    height, width = distance.shape
    left, top, right, bottom = bounds
    columns = np.linspace(left, right, width, dtype=np.float32)[None, :]
    rows = np.linspace(top, bottom, height, dtype=np.float32)[:, None]
    outer_left, outer_right, _ = extents
    profile_rows = np.arange(len(outer_left))
    source_rows = np.linspace(0, 1, height, dtype=np.float32) * profile_rows[-1]
    centers = np.interp(source_rows, profile_rows, (outer_left + outer_right) * .5).astype(np.float32) + left
    radii = np.interp(source_rows, profile_rows, (outer_right - outer_left) * .5).astype(np.float32)
    lateral = np.abs(columns - centers[:, None]) / np.maximum(radii[:, None], 1)

    # Estimate a broad correction from the front glaze, where neither the
    # iron pigment nor the camera reflections should anchor the exposure.
    pigment = _smooth_weight(((photo[..., 0] + .005) / (photo[..., 1] + .005) - 1.11) / .32)
    glint = _smooth_weight((residual - .044) / .083)
    weight = _smooth_weight((.79 - lateral) / .29) * _smooth_weight((.55 - lateral) / .16)
    weight *= _smooth_weight((distance - 7 * scale) / (24 * scale))
    weight *= (1 - .96 * glint) * (1 - .94 * pigment) * _smooth_weight((shade_light - .15) / .22)
    log_ratio = np.log((photo_light + .004) / (rgb @ _LUMINANCE + .004))
    support = _blur(weight, 61 * scale)
    exposure = (_blur(log_ratio * weight, 61 * scale) / np.maximum(support, .006)).clip(0, .34)

    # Source coordinates on the reference photograph. Stop before the foot
    # contours and taper inward from the periodic seams and the ring ears.
    belly = _smooth_weight((rows - 443) / 63) * _smooth_weight((777 - rows) / 85)
    front = _smooth_weight((.77 - lateral) / .19)
    confidence = _smooth_weight((support - .022) / .19)
    spot_distance = np.hypot((columns - 357) / 38, (rows - 644) / 58)
    main_spot = _smooth_weight((1 - spot_distance) / .67)
    glaze = 1 - (.62 - .55 * main_spot) * pigment
    return rgb * np.exp(exposure * belly * front * confidence * glaze)[..., None]


def _carved_glaze(rgb, photo, shading_log, residual, distance, scale, settings):
    """Separate photographed engraving relief from the glaze color."""
    start, end, _, exposure = settings
    confidence, shadow_free, _ = _detail_confidence(photo, shading_log, residual, distance, scale)
    height = _engraving_height(np.log(photo + .0025) @ _LUMINANCE, confidence, shadow_free, scale, start, end=end)
    groove = 128 - np.asarray(height, dtype=np.float32)
    groove = cv2.dilate(groove, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    log_light = np.log(rgb @ _LUMINANCE + .0025)
    detail = _blur(log_light, .9 * scale) - _blur(log_light, 9 * scale)
    rows = np.linspace(0, 1, len(distance), dtype=np.float32)[:, None]
    body = _smooth_weight((rows - .24) / .15) * _smooth_weight((.96 - rows) / .09)
    attenuation = .65 * _smooth_weight(groove / 24)
    rgb *= np.exp(exposure * body - attenuation * detail.clip(-.16, .16))[..., None]
    return height


def _photo_reflectance(photo, base, shading, residual, mask, *, gain, engraving_start,
                       cast_shadows=None, artifact_id=None, source_bounds=None, source_extents=None):
    """Transfer only supported lighting corrections to the high resolution photo."""
    scale = max(.5, max(mask.shape) / 2000)
    distance = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_5)
    photo_light = photo @ _LUMINANCE
    shade_light = shading @ _LUMINANCE
    albedo_light = base @ _LUMINANCE
    photo_log = np.log(photo_light + .0025)
    albedo_log = np.log(albedo_light + .0025)
    shade_log = np.log(shade_light + .018)
    if engraving_start is not None:
        return _incised_glaze(photo, base, shade_log, residual, distance, scale, gain, engraving_start,
                              photo_chroma=artifact_id == 'cma-140168')
    fore = np.clip((distance - 3 * scale) / (6 * scale), 0, 1)
    # Marigold's residual has an arbitrary global scale. Its local peaks,
    # together with near-clipped source pixels, identify likely reflections.
    halo = residual - _blur(residual, 42 * scale)
    clipped = np.clip((photo.min(axis=2) - .76) / .17, 0, 1)
    peak = np.maximum(clipped, np.clip((halo - .073) / .065, 0, 1))
    diameter = 2 * max(2, round(5 * scale)) + 1
    glare = cv2.dilate(peak, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (diameter, diameter)))
    reflection = np.maximum(np.clip((halo - .014) / .085, 0, 1), _blur(glare, 2.5 * scale))
    weight = fore * (1 - .92 * reflection) * np.clip((photo_light - .002) / .014, .12, 1)
    weight *= np.clip((shade_light - .018) / .095, .12, 1)
    log_gain = _fitted_illumination(photo_log, albedo_log, shade_log, weight, scale)
    log_gain = log_gain.clip(-1.05, 2.18)

    # Original RGB ratios and small scratches, grains and brush strokes survive
    # scalar correction. A locally corroborated glint needs additive cleanup.
    excess = np.clip(photo_log + log_gain - _blur(albedo_log, 5 * scale) - .075, 0, 2.3)
    glint = reflection * np.clip(excess / .13, 0, 1)
    corrected = photo * np.exp(log_gain - excess * glint)[..., None]
    intensity = corrected @ _LUMINANCE
    diffuse_chroma = base / np.maximum(albedo_light[..., None], .005)
    corrected += (intensity[..., None] * diffuse_chroma - corrected) * (.78 * glint[..., None])

    if cast_shadows:
        _remove_cast_shadows(corrected, photo, base, shade_light, mask, scale, **cast_shadows)
    rgb = corrected * gain
    if artifact_id == 'cma-140187':
        rgb = _longquan_glaze(rgb, photo, photo_light, shade_light, residual, distance, scale,
                              source_bounds, source_extents)
    settings = _CARVED_GLAZE.get(artifact_id)
    relief = _carved_glaze(rgb, photo, shade_log, residual, distance, scale, settings) if settings else None
    return _srgb_image(rgb / np.maximum(rgb.max(axis=2, keepdims=True), 1)), relief


def _restore_detail(source, mask, prediction, region_size, origin, *, gain, engraving_start,
                    source_extents=None, cast_shadows=None, source_bounds=None, artifact_id=None):
    height, width = source.shape[:2]
    ph, pw = prediction.shape[1:3]
    sx, sy = pw / region_size[0], ph / region_size[1]
    x, y = origin
    transform = np.array([[sx, 0, (x + .5) * sx - .5], [0, sy, (y + .5) * sy - .5]], dtype=np.float32)

    def align(pixels):
        return cv2.warpAffine(pixels.astype(np.float32), transform, (width, height),
                              flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP,
                              borderMode=cv2.BORDER_REPLICATE).clip(0, 1)

    base = align(prediction[0])
    residual = align(prediction[2] @ _LUMINANCE)
    photo = _LINEAR_RGB[source]
    if artifact_id == 'cma-119577':
        return _green_jar_reflectance(photo, base, align(prediction[1]), residual, mask,
                                      source_bounds, source_extents), None
    if source_extents is not None and artifact_id != 'cma-140187':
        return _source_glaze_reflectance(photo, base, residual, mask, source_extents), None
    return _photo_reflectance(photo, base, align(prediction[1]), residual, mask, gain=gain,
                             engraving_start=engraving_start, cast_shadows=cast_shadows, artifact_id=artifact_id,
                             source_bounds=source_bounds, source_extents=source_extents)


def _srgb_photo(photo):
    image = ImageOps.exif_transpose(photo)
    profile = image.info.get('icc_profile')
    if profile:
        return ImageCms.profileToProfile(image, BytesIO(profile), ImageCms.createProfile('sRGB'), outputMode='RGB')
    return image.convert('RGB')


def _repair_black_glaze_glints(albedo, photo):
    """Recover grain around the three clipped camera reflections on this jar."""
    pixels = np.array(albedo)
    scale = np.array([photo.shape[1] / 2274, photo.shape[0] / 2635])
    # The right of the upper glint and of the lower large glint are different
    # glazes. Source the grain on the left side of those material boundaries.
    regions = (
        ((990, 519, 1280, 741), (-245, 18), 36),
        ((1220, 1042, 1356, 1161), (-62, 56), 26),
        ((1342, 992, 1408, 1060), (-34, -18), 15),
    )
    for box, offset, feather in regions:
        x0, y0, x1, y1 = np.rint(np.asarray(box) * np.tile(scale, 2)).astype(int)
        dx, dy = np.rint(np.asarray(offset) * scale).astype(int)
        target = np.s_[y0:y1, x0:x1]
        seed = (photo[target].min(axis=2) >= 228).astype(np.uint8)
        if not np.any(seed):
            continue
        seed = cv2.morphologyEx(seed, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        distance = cv2.distanceTransform(1 - seed, cv2.DIST_L2, cv2.DIST_MASK_5)
        radius = feather * scale.mean()
        alpha = np.clip(1 - distance / radius, 0, 1)
        alpha = alpha**2 * (3 - 2 * alpha)
        border = cv2.distanceTransform(np.pad(np.ones_like(seed), 1), cv2.DIST_L2, cv2.DIST_MASK_5)[1:-1, 1:-1]
        alpha *= np.clip((border - 1) / (.28 * radius), 0, 1)
        known = np.clip((distance - .86 * radius) / (.45 * radius), 0, 1)
        size = max(3, .23 * min(seed.shape))
        values = pixels[target].astype(np.float32)
        source = pixels[y0 + dy:y1 + dy, x0 + dx:x1 + dx].astype(np.float32)
        ring = (distance > 1.15 * radius) & (distance < 1.8 * radius)
        reference = np.median(values[ring] if ring.any() else source.reshape(-1, 3), axis=0)
        average = (_blur(values * known[..., None], size) + .10 * reference) / (_blur(known, size)[..., None] + .10)
        grain = source - _blur(source, 4 * scale.mean())
        replacement = average + grain
        pixels[target] = np.rint(values + alpha[..., None] * (replacement - values)).clip(0, 255)
    return Image.fromarray(pixels)


def _pale_jar_material(albedo, source, mask, bounds):
    """Align this jar's pale glaze and dry foot to the web reference photo."""
    height, width = mask.shape
    left, top, right, bottom = bounds
    columns = np.linspace(left, right, width, dtype=np.float32)[None, :]
    rows = np.linspace(top, bottom, height, dtype=np.float32)[:, None]
    # Measured glaze/foot boundary in the 807x900 reference photo.
    edge = np.interp(columns, (295, 320, 350, 380, 409, 440, 470, 498, 516),
                     (752, 759, 765, 767, 767.5, 766, 762, 756, 751)).astype(np.float32)
    foot = _smooth_weight((rows - edge - 1) / 15)

    color = _LINEAR_RGB[np.asarray(albedo)]
    intensity = color @ _LUMINANCE
    # Per-material chromaticity ratios measured after converting the print
    # photograph's ROMM profile. Keep the high-resolution photo's details.
    glaze_rgb = np.array([.946, 1.018, .992], dtype=np.float32)
    clay_rgb = np.array([.741, 1.148, 1.245], dtype=np.float32)
    color *= glaze_rgb + (clay_rgb - glaze_rgb) * foot[..., None]
    color *= (intensity / np.maximum(color @ _LUMINANCE, 1e-6) * (1 - .31 * foot))[..., None]

    scale = max(.5, max(mask.shape) / 2000)
    distance = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_5)
    grain = _smooth_weight((distance - 12 * scale) / (23 * scale)) * (1 - foot)
    neutral_peak = _LINEAR_RGB[source.min(axis=2)]
    grain *= 1 - _smooth_weight((neutral_peak - .60) / .18)
    luma = np.log(np.maximum(intensity, .012))
    fine = _blur(luma, .8 * scale) - _blur(luma, 4.5 * scale)
    color *= np.exp(.32 * fine.clip(-.095, .070) * grain)[..., None]

    # Shallow cracks modulate the normal near the measured lines. Suppress
    # the lip and highlights, and keep the handling rings and cavity smooth.
    belly = _smooth_weight((rows - top - 92) / 30)
    recessed = np.clip(-fine - .011, 0, .052)
    height_map = _blur(recessed * grain * belly, 1.1 * scale)
    relief = Image.fromarray(np.rint(128 - 950 * height_map).astype(np.uint8))
    return _srgb_image(color / np.maximum(color.max(axis=2, keepdims=True), 1)), relief


def collection_albedo(media, name, surface, *, device):
    """Return aligned material color and optional photographed engraving height."""
    from .catalog_handles import CATALOG_HANDLES, polygon_mask
    from .front_surface import FrontSurface

    left, top, right, bottom = surface.projection['sourceBounds']
    original = media / f'{name}.jpg'
    with Image.open(original) as photo:
        low = ImageOps.exif_transpose(photo)
        low.thumbnail((1024, 1536))
        width, height = low.size
    print_photo = media / f'{name}.print.jpg'
    with Image.open(print_photo if print_photo.is_file() else original) as photo:
        image = _srgb_photo(photo)
        image.thumbnail((4096, 4096), Image.Resampling.LANCZOS)
    sx, sy = (image.width - 1) / (width - 1), (image.height - 1) / (height - 1)
    x0, y0, x1, y1 = (round(left * sx), round(top * sy), round(right * sx) + 1, round(bottom * sy) + 1)
    # The decomposition benefits from a little context outside the silhouette.
    pad = round(.09 * max(x1 - x0, y1 - y0))
    x, y = max(0, x0 - pad), max(0, y0 - pad)
    region = image.crop((x, y, min(image.width, x1 + pad), min(image.height, y1 + pad)))
    prediction = _estimate_intrinsics(region, device)
    crop = region.crop((x0 - x, y0 - y, x1 - x, y1 - y))
    spec = CATALOG_HANDLES.get(name)
    photo_mask = surface.mask
    openings = [handle.opening for handle in spec['handles'] if handle.mirrored and handle.opening] if spec else []
    if openings:
        photo_mask = photo_mask.copy()
        for opening in openings:
            photo_mask &= ~polygon_mask(opening, photo_mask.shape, left, top)
    mask = np.asarray(Image.fromarray(photo_mask).resize(crop.size, Image.Resampling.NEAREST))
    source_extents = None
    if name in {'cma-93946', 'cma-119577', 'cma-140187'}:
        from .catalog_texture import _row_extents

        source_extents = (*_row_extents(surface, spec), surface.mask.shape[1])
    albedo, relief = _restore_detail(np.asarray(crop), mask, prediction, region.size, (x0 - x, y0 - y),
                                     gain=_DIFFUSE_GAIN.get(name, 1), engraving_start=_ENGRAVING_START.get(name),
                                     source_extents=source_extents, cast_shadows=_CAST_SHADOWS.get(name),
                                     source_bounds=(left, top, right, bottom), artifact_id=name)
    if name == 'cma-94820':
        albedo = _repair_black_glaze_glints(albedo, np.asarray(crop))
    elif name == 'cma-111799':
        albedo, relief = _pale_jar_material(albedo, np.asarray(crop), mask, surface.projection['sourceBounds'])
    inset = 3 if name == 'cma-93946' else max(3, 1.4 * min(sx, sy))
    return FrontSurface._extend_foreground(albedo, mask, inset), relief


def _green_jar_relief(surface, spec, mouth, rect, atlas, device, artifact_id):
    """Infer shallow relief at the visible applied ornaments and beadwork."""
    from .catalog_texture import catalog_body_chart

    left, top, _, _ = surface.projection['sourceBounds']
    rows, columns = np.indices(surface.mask.shape, dtype=np.float32)
    columns += left
    rows += top

    def region(cx, cy, rx, ry):
        radius = np.hypot((columns - cx) / rx, (rows - cy) / ry)
        return _smooth_weight((1 - radius) / .27)

    beads = .86 * region(468, 337, 42, 41)
    wings = .20 * (region(406, 317, 75, 66) + region(516, 315, 68, 66))
    sides = .39 * (region(267, 311, 73, 80) + region(673, 302, 81, 80))
    glare = np.maximum(region(469, 278, 37, 20), region(547, 385, 43, 28))
    distances = cv2.distanceTransform(surface.mask.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_5)
    support = np.clip(beads + wings + sides, 0, 1) * (1 - .92 * glare)
    support *= _smooth_weight((distances - 5) / 14)
    mask = Image.fromarray(np.rint(support * 255).astype(np.uint8)).convert('RGB')
    x, y, width, height, _, _ = rect
    chart = catalog_body_chart(surface, spec, width, height, mouth, device=device,
                               image=mask, artifact_id=artifact_id)
    influence = np.asarray(chart, dtype=np.float32)[:, :-1, 0] / 255
    angle = np.linspace(0, 360, width, dtype=np.float32)[:-1]
    distance_to_join = np.abs(angle % 180 - 90)
    influence *= _smooth_weight((distance_to_join - 10) / 12)

    # Read the finished color chart so the relief stays on the same texels.
    color = np.asarray(atlas.crop((x, y, x + width - 1, y + height)), dtype=np.float32)
    light = np.log(color @ _LUMINANCE + 27)
    detail = _blur(light, 1.6) - _blur(light, 7.5)
    depth = np.sign(detail) * np.clip(np.abs(detail) - .009, 0, .15)
    return _blur(depth * influence, .8)


def catalog_relief_normal(surface, relief, *, mouth, layout, device, artifact_id=None,
                          spec=None, atlas=None):
    """Bake tangent-space slopes in the exterior chart and keep the cavity smooth."""
    from .catalog_texture import CATALOG_HD_SIZE, _paste_chart, catalog_body_chart

    rect = layout['body']
    _, _, width, height, _, _ = rect
    if artifact_id == 'cma-119577':
        scalar = _green_jar_relief(surface, spec, mouth, rect, atlas, device, artifact_id)
        strength, limit = .0032, .19
    elif relief is not None:
        height_chart = catalog_body_chart(surface, spec, width, height, mouth, device=device,
                                          image=relief.convert('RGB'), artifact_id=artifact_id)
        strength, limit = .016 / 4000, .56
        if artifact_id == 'cma-111799':
            strength, limit = .0000028, .26
        elif artifact_id == 'cma-140168':
            strength *= 1.6
        elif artifact_id in _CARVED_GLAZE:
            strength *= _CARVED_GLAZE[artifact_id][2]
            limit = .35
        scalar = np.asarray(height_chart, dtype=np.float32)[:, :-1, 0]
    else:
        return None
    dx = .5 * (np.roll(scalar, -1, axis=1) - np.roll(scalar, 1, axis=1))
    dy = np.gradient(scalar, axis=0)
    slopes = np.stack((-dx, -dy), axis=2)
    slopes *= np.array([width, height], dtype=np.float32) * strength
    slopes = np.clip(slopes, -limit, limit)
    length = np.sqrt(1 + (slopes * slopes).sum(axis=2))
    normals = np.dstack((slopes, np.ones_like(length))) / length[..., None]
    normals = np.rint(127.5 + 127.5 * normals).astype(np.uint8)
    periodic = np.concatenate((normals, normals[:, :1]), axis=1)
    result = Image.new('RGB', (CATALOG_HD_SIZE, CATALOG_HD_SIZE), (128, 128, 255))
    _paste_chart(result, Image.fromarray(periodic), rect, periodic=True)
    return result
