"""Porcelain-Agent3D orchestration, version storage and publication."""
import io
import logging
import re
import threading
from dataclasses import asdict
from uuid import uuid4
import time
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image

from . import config, storage, vision_agent
from .front_surface import FrontSurface
from .image_purifier import (
    _decode, _foreground, _frame, cloud_front, encode_image, generate_reference, image_edit_configured,
    measure_paired_depth, open_reference, purify, right_anchor, synthesize, usable_reference, view_grid,
)
from .interactive_refine import normalize_scene, refine_scene, regularize_round_vessel
from .morphology import measure_profile
from .providers import ProviderError, provider_status, redact_secrets
from .quality import eligible_round_vessel, remove_dangling_triangles, round_vessel_metrics, round_vessel_sections
from .reconstruction_engine import (
    CLOUD_ENGINES, TURBO_ENGINE, agent_candidates, agent_engine, multiview_transport, reconstruct, reconstruct_cloud, reconstruct_turbo,
)
from .mouth_cavity import geometry_parts, welded_geometry
from .render_critic import reference_grid, render_ab_triplet, render_closeup, review
from .uncertainty import build_report, compute_coarse_shape, make_heatmap_mesh, orient_engine_mesh, reduce_faces, straighten_vessel, vertex_uncertainty
from .vision_diagnose import diagnose, record_capture_evidence, record_glaze_evidence
from .upload_surface import TextureRecipe, default_recipe_from_surface

logger = logging.getLogger(__name__)
artifacts_lock = threading.RLock()
_workers = threading.BoundedSemaphore(2)
ASSET_NAME = re.compile(
    r'(?:diagnosed\.jpg|evidence\.png|(?:side|left|back|top)-original\.jpg|side-purified\.png|'
    r'ref-[0-9a-f]{32}-(?:(?:left|right)\.source|right|back|left|top)\.png|'
    r'(?:part|closeup|triplet)-[0-9a-f]{32}\.png|'
    r'v[1-9][0-9]{0,3}(?:\.glb|\.(?:heatmap\.glb|purified\.png|views_grid\.png|'
    r'render_(?:4view|top)\.png|(?:left|right)\.source\.png|(?:right|back|left|top)\.(?:jpg|png))))'
)
REFERENCE_FIELDS = ('purifiedImageUrl', 'multiviewUrls', 'purificationMethod', 'editedFront',
                    'reflectionCut', 'viewMeta', 'recipe', 'shapeInputAngles')



class TaskInactive(RuntimeError):
    pass


def artifact_dir(task_id):
    return Path(config.OUTPUT_DIR, f'{task_id}.agent')


def _work_active(task, refine):
    if not task:
        return False
    if refine:
        pending = task.get('refinement', {})
        return task['status'] == 'success' and pending.get('status') == 'processing' and pending.get('operationId') == refine
    return task['status'] == 'processing'


def _write(task_id, filename, data, refine=False, *, view_operation=None):
    with artifacts_lock:
        task = storage.reconstruction(task_id)
        permitted = (task and task.get('viewOperation', {}).get('id') == view_operation and task['viewOperation']['status'] == 'processing'
                     if view_operation else _work_active(task, refine))
        if not permitted:
            raise TaskInactive()
        folder = artifact_dir(task_id)
        folder.mkdir(exist_ok=True)
        path = folder / filename
        try:
            temporary = path.with_suffix(path.suffix + '.tmp')
            temporary.write_bytes(data)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return f'/files/{task_id}/{filename}'


def _change(task_id, refine=False, *, trace=None, stage=None, progress=None, **values):
    def mutate(task):
        if not _work_active(task, refine):
            return False
        target = task['refinement'] if refine else task
        if stage:
            target['stage'] = stage
        if progress is not None:
            target['progress'] = max(progress, target.get('progress', 0))
        if trace:
            task.setdefault('agentTrace', []).append({'at': time.time(), **trace})
        task.update(values)
        return True

    result = storage.mutate_reconstruction(task_id, mutate)
    if result is None:
        raise TaskInactive()
    return result


def _trace(task_id, agent, stage, percent, summary, *, refine=False, version=None, **details):
    _change(
        task_id, refine, stage=stage, progress=percent,
        trace={'agent': agent, 'stage': stage, 'summary': summary, 'version': version, **details},
    )


def _surface(image):
    return FrontSurface(image, np.asarray(image.getchannel('A')) > 128)


def _real_top(views, metadata):
    meta = metadata.get('top', {})
    return 'top' in views and meta.get('source') == 'real_photo' and meta.get('role') != 'exclude'


def _front_mouth_evidence(surface):
    from .upload_topology import photo_lip

    return surface is not None and (
        surface.glaze['overheadOpening'] or photo_lip(surface).status == 'open'
    )


def _set_mouth_evidence(diagnosis, surface, views, metadata, source=None):
    if diagnosis.get('mouthMode') == 'covered' or diagnosis.get('mouthObservation') == 'covered':
        return
    if source == 'front' or _front_mouth_evidence(surface):
        diagnosis.update(mouthObservation='open', mouthEvidence='front')
    elif source == 'top' and _real_top(views, metadata):
        diagnosis.update(mouthObservation='open', mouthEvidence='real_top')
    elif diagnosis.get('mouthObservation') == 'open' and diagnosis.get('mouthEvidence') not in {'front', 'real_top'}:
        diagnosis['mouthObservation'] = None


def _can_open_mouth(diagnosis, surface, views, metadata):
    if diagnosis.get('condition') == 'damaged':
        return False
    if diagnosis.get('mouthMode') == 'open':
        return True
    if 'covered' in (diagnosis.get('mouthMode'), diagnosis.get('mouthObservation')):
        return False
    return (diagnosis.get('mouthEvidence') == 'front' or _front_mouth_evidence(surface)
            or (diagnosis.get('mouthEvidence') == 'real_top' and _real_top(views, metadata)))


def _depth_target(diagnosis):
    evidence = diagnosis.get('sideEvidence') or {}
    target = evidence.get('ratio')
    if (evidence.get('source') in ('photo-pair', 'manual')
            and type(target) in (int, float) and .22 <= target <= 1.15):
        return target
    return None


def _check_depth(before, after, diagnosis):
    target = _depth_target(diagnosis)
    if target is None:
        raise ValueError('调整厚度需有通过核验的正侧面照片或配对实测值')
    previous, current = (entry[0]['measurements'].get('depthRatio') for entry in (before, after))
    if (previous is None or current is None or not abs(current - target) < abs(previous - target)):
        raise ValueError('腹部厚宽比未更接近实拍或配对实测值')


def _paired_reference(task_id, original, side_photo, front, front_method, diagnosis, task, *, angle='right'):
    _change(task_id, stage='核验正面和侧面照片比例', progress=31)
    name = 'side-original.jpg' if angle == 'right' else 'left-original.jpg'
    result = {'originalUrl': _write(task_id, name, side_photo), 'source': 'unverified', 'angle': angle,
              'hint': task.get('depthWidthRatioHint')}
    side = None
    try:
        if original == side_photo:
            raise ValueError('两张照片内容相同，请补充与正面相差约 90° 的照片')
        side, method, _, _, side_cut = purify(side_photo, diagnose(side_photo, use_vision=False))
        result.update(purifiedUrl=_write(task_id, 'side-purified.png', encode_image(side, 'PNG')),
                      frontMethod=front_method, sideMethod=method, reflectionCut=side_cut)
        if front is None:
            raise ValueError('正面照片没有通过轮廓核验')
        if diagnosis.get('viewRoles', {}).get(angle, 'shape_texture') != 'shape_texture':
            raise ValueError('当前照片不适合按正交侧视测量厚度')
        measured = measure_paired_depth(front, side)
        override = task.get('depthWidthRatioOverride')
        result.update(**measured, measuredRatio=measured['ratio'])
        result.update(ratio=override if override is not None else measured['ratio'],
                      source='manual' if override is not None else 'photo-pair')
    except ValueError as exc:
        result['warning'] = f'侧面测算未通过。{exc}'
    record_capture_evidence(diagnosis, task.get('captureRisks', ()), result)
    _change(task_id, diagnosis=diagnosis)
    return side


def _references(task_id, version, original, diagnosis, engine, multiview, *,
                manual_cut=None, side_photo=None, additional_photos=None, inferred_photos=None, task=None, recipe=None):
    _change(task_id, stage='提取器物前景', progress=18)
    front, method, edited, warnings, cut = purify(original, diagnosis, manual_cut=manual_cut)
    purified = _write(task_id, f'{version}.purified.png', encode_image(front, 'PNG'))
    _trace(task_id, 'purify', '提取照片前景', 30, f'{method} · ' + ('AI 编辑参考图' if edited else '保留照片前景'),
           version=version, imageUrl=purified, warnings=warnings, reflectionCut=cut)
    real_references = {}
    seen_photos = {original}
    if side_photo is not None:
        side = _paired_reference(task_id, original, side_photo, front, method, diagnosis, task)
        side_evidence = diagnosis['sideEvidence']
        real_references['right'] = (side, {'originalUrl': side_evidence['originalUrl'],
                                          'warning': side_evidence.get('warning')})
        seen_photos.add(side_photo)
    for angle, photo in (additional_photos or {}).items():
        if angle == 'left' and side_photo is None:
            left = _paired_reference(task_id, original, photo, front, method, diagnosis, task, angle='left')
            side_evidence = diagnosis['sideEvidence']
            real_references[angle] = (left, {'originalUrl': side_evidence['originalUrl'],
                                             'warning': side_evidence.get('warning')})
            seen_photos.add(photo)
            continue
        original_url = _write(task_id, f'{angle}-original.jpg', photo)
        try:
            if photo in seen_photos:
                raise ValueError('照片与另一个视角相同')
            if angle == 'top':
                image, *_ = _foreground(_decode(photo, keep_alpha=True))
            else:
                image, *_ = purify(photo, diagnose(photo, use_vision=False))
            real_references[angle] = (image, {'originalUrl': original_url})
        except ValueError as exc:
            real_references[angle] = (None, {'originalUrl': original_url, 'warning': str(exc)})
        seen_photos.add(photo)
    for angle, photo in (inferred_photos or {}).items():
        if angle in real_references:
            continue
        details = {'source': 'ai_inferred', 'provider': 'user_supplied'}
        try:
            size = 2048 if engine == TURBO_ENGINE and angle in ('left', 'right') else 960
            image, *_ = _foreground(_decode(photo, max_size=size, keep_alpha=True))
        except ValueError:
            image = None
            details['warning'] = '提供的 AI 参考图未通过轮廓核验'
        real_references[angle] = (image, details)
    urls, view_meta = {}, {'front': dict(source='real_photo', attempts=0, score=None, provider=None, warning=None)}

    def save_part_source(angle, photo):
        return _write(task_id, f'{version}.{angle}.source.png', encode_image(photo, 'PNG'))

    def on_view(angle, data, _hosted_url, meta):
        view_meta[angle] = meta
        if data is not None:
            urls[angle] = _write(task_id, f'{version}.{angle}.png', data)
        _change(task_id, multiviewUrls=urls, viewMeta=view_meta)

    if multiview or real_references:
        _change(task_id, stage='准备右、背、左与俯视参考', progress=34)
    views, hosted, _ = synthesize(front, diagnosis, real_references=real_references, generate_ai=multiview,
                                  recipe=recipe, on_view=on_view, include_top=engine != TURBO_ENGINE,
                                  prefer_hosted=multiview_transport(engine) == 'hosted',
                                  save_part_source=save_part_source if engine == TURBO_ENGINE else None)
    if views:
        grid = _write(task_id, f'{version}.views_grid.png', encode_image(view_grid(front, views), 'PNG'))
        count = sum(view_meta[a].get('source') == 'real_photo' for a in views)
        _trace(task_id, 'multiview', '多视角参考', 39, f'辅助视角含 {count} 张实拍、{len(views) - count} 张推断图',
               version=version, imageUrl=grid)
    refs = {'purifiedImageUrl': purified, 'multiviewUrls': urls, 'viewMeta': view_meta, 'recipe': recipe,
            'purificationMethod': method, 'editedFront': edited, 'reflectionCut': cut}
    return front, views, hosted, refs


def _shape_views(views, metadata):
    return {angle: views[angle] for angle in ('left', 'back', 'right')
            if angle in views and usable_reference(metadata.get(angle, {}))}


def _plan_single_photo(recipe, observed, engines, directed):
    """An unattended trial uses at most one inferred angle and two local meshes."""
    proposed = observed.get('generateAngles')
    angle = next((a for a in proposed if a in ('right', 'left', 'back') and a in recipe['generateAngles']),
                 None) if isinstance(proposed, list) else None
    if recipe['condition'] != 'intact':
        reason = '残损或保存状态未确认，保留实拍，不补图。'
    elif not directed or not observed:
        reason = '缺少视觉复核，使用单图。'
    elif not angle:
        reason = '未提出需要补画的建形角度，使用单图。'
    elif not recipe['useAiMultiview']:
        reason = '补图服务不可用，使用单图。'
    elif not {'hunyuan', TURBO_ENGINE}.issubset(engines) or recipe['preferredEngine'] in CLOUD_ENGINES:
        reason = '当前引擎组合无法在本地对照两份白模，使用原照。'
    else:
        reason = ''
    recipe['generateAngles'] = [] if reason else [angle]
    recipe['useAiMultiview'] = not reason
    recipe['singlePhotoCheck'] = {'angle': None if reason else angle, 'used': False, 'reason': reason}


def _compare_single_photo(original, candidate, surface, recipe, report):
    from .mouth_cavity import _clean_collapsed_faces, inspect_mouth

    def geometry(scene):
        parts = geometry_parts(scene)
        raw = welded_geometry(parts)
        parts, mesh = _clean_collapsed_faces(parts, raw)
        mouth = inspect_mouth(mesh, recipe)
        checked = {'measurements': {'mouthState': mouth.state if mouth else 'unknown'}}, None, None, mesh
        return checked, scene if mesh is raw else trimesh.Scene(parts)

    before, _ = geometry(original)
    after, candidate = geometry(candidate)
    if not after[3].is_volume or after[3].body_count > before[3].body_count:
        raise ValueError('补图候选未闭合或出现额外分件')
    _guard_geometry(before, after, surface, recipe=recipe, require_improvement=True, projection_stats=report)
    if report['candidateIoU'] - report['originalIoU'] < .005:
        raise ValueError('补图候选的正面轮廓改善不足 0.5 个百分点')
    return candidate


def _single_photo_trial(task_id, front, views, refs, diagnosis, surface, photo):
    recipe = refs['recipe']
    report = recipe['singlePhotoCheck']
    angle = report['angle']
    metadata = refs['viewMeta']
    meta = metadata.setdefault(angle, {'source': 'ai_inferred'})
    meta['role'] = 'shape_only'
    opts = dict(diagnosis=diagnosis, texture_source=photo, defer_texture=True)
    base = _generate(task_id, 'v1', 'hunyuan', front, {}, refs=refs, **opts)
    try:
        if angle not in views or meta.get('source') != 'ai_inferred' or not usable_reference(meta):
            raise ValueError('补图缺失或未通过视觉一致性核验')
        candidate_refs = dict(refs)
        candidate = _generate(task_id, 'v1', TURBO_ENGINE, front, {angle: views[angle]}, refs=candidate_refs, **opts)
        candidate = _compare_single_photo(base, candidate, surface, recipe, report)
    except TaskInactive:
        raise
    except (ProviderError, RuntimeError, ValueError, OSError) as exc:
        meta['role'] = 'exclude'
        report.update(used=False, reason=f'{redact_secrets(exc)[:120]}，保留原照单图模型。')
        return base, 'hunyuan'
    refs['shapeInputAngles'] = candidate_refs['shapeInputAngles']
    report.update(used=True, reason='补图候选更贴近正面实拍，仅用于建形。')
    return candidate, TURBO_ENGINE


def _cloud_views(engine, views, hosted, metadata):
    selected = _shape_views(views, metadata)
    if multiview_transport(engine) == 'hosted':
        # Host URLs are held server-side. TC3 credentials allow transfer of local prepared images.
        from .hunyuan_cloud_engine import tc3_available

        if not tc3_available() or all(angle in hosted for angle in selected):
            return {angle: hosted[angle] for angle in selected if angle in hosted}
    return {angle: cloud_front(open_reference(views[angle])) for angle in selected}


def _generate(task_id, version, engine, front, views, raw=None, refine=False, diagnosis=None, texture_source=None,
              *, hosted=None, refs=None, high_quality=False, defer_texture=False):
    def progress(stage, value):
        _change(task_id, refine, stage=stage, progress=42 + round(value * .33))

    refs = {} if refs is None else refs
    metadata = refs.get('viewMeta') or {}
    refs['shapeInputAngles'] = ['front']
    _trace(task_id, 'generate', '3D 生成', 42, f'{engine} · 开始形状推理', version=version, refine=refine)
    if engine in CLOUD_ENGINES:
        inputs = _cloud_views(engine, views, hosted or {}, metadata)
        if high_quality and engine == 'hunyuan_cloud' and multiview_transport(engine) == 'hosted' and inputs:
            # Hy3D 3.6 requires a hosted front image in multi-view mode.
            _trace(task_id, 'generate', '高精度云端参考图', 43, 'TokenHub 2K 档使用净化正面参考',
                   version=version, refine=refine)
            inputs = {}
        elif views and not inputs:
            _trace(task_id, 'generate', '云端参考图', 43, '当前云端入口缺少可提交的辅助图，使用净化正面参考',
                   version=version, refine=refine)
        refs['shapeInputAngles'].extend(inputs)
        options = {'high_quality': True} if high_quality else {}
        glb = reconstruct_cloud(raw if raw is not None else cloud_front(front), progress, engine, inputs, **options)
        scene = trimesh.load_scene(file_obj=io.BytesIO(glb), file_type='glb', process=False)
        return normalize_scene(scene)
    if engine == TURBO_ENGINE:
        inputs = _shape_views(views, metadata)
        if not inputs:
            raise ValueError('缺少通过核验的侧面或背面，无法进行多视角形状推理')
        mesh = reconstruct_turbo(encode_image(_frame(front, transparent=True), 'PNG'), progress, inputs)
        angles = ['front', *inputs]
        refs['shapeInputAngles'] = angles
        _trace(task_id, 'generate', '原始白模', 78, '混元 2mv Turbo 已完成多视角形状推理',
               version=version, refine=refine, inputAngles=angles)
        return normalize_scene(trimesh.Scene(mesh))
    surface = _surface(front)
    # Keep the validated alpha mask instead of segmenting a flattened reference again.
    engine_input = raw if raw is not None else encode_image(front.crop(front.getbbox()), 'PNG')
    options = {'high_quality': True} if high_quality else {}
    mesh, _ = reconstruct(engine_input, progress, engine=engine, **options)
    mesh = straighten_vessel(orient_engine_mesh(mesh, engine))
    mesh = normalize_scene(trimesh.Scene(mesh)).dump()[0]
    aligned = surface.align_mesh(mesh)
    if aligned is not None:
        mesh = aligned
    mesh = reduce_faces(mesh, ideal=config.HIGH_TARGET_FACES) if high_quality else reduce_faces(mesh)
    # Collapse can leave zero-area triangles that make a closed mesh appear non-manifold.
    # Clear them before UV seams are created, without filling original openings.
    mesh.merge_vertices()
    valid_faces = mesh.nondegenerate_faces() & mesh.unique_faces()
    if not valid_faces.all():
        mesh.update_faces(valid_faces)
        mesh.remove_unreferenced_vertices()
    mesh = remove_dangling_triangles(mesh)
    if defer_texture:
        return trimesh.Scene(mesh)
    if engine == 'hunyuan' and raw is None:
        from .upload_surface import find_opening, polish_opening, upload_texture
        from .upload_topology import photo_lip, quick_handle_band, refine_upload_topology

        evidence = diagnosis or {}
        protected = evidence.get('condition') == 'damaged' or evidence.get('attachmentType') == 'hanging_rings'
        allow_ears = evidence.get('attachmentType') not in ('none', 'spout', 'lid_knob')
        handle_band = quick_handle_band(surface) if allow_ears and not protected else None
        mouth_mode = evidence.get('mouthMode', 'auto')
        if mouth_mode == 'auto':
            observed = evidence.get('mouthObservation')
            if observed in ('open', 'covered'):
                mouth_mode = observed
            elif photo_lip(surface).status == 'open':
                mouth_mode = 'open'
                if diagnosis is not None:
                    diagnosis['mouthObservation'] = 'open'
        if not protected and (handle_band is not None or mouth_mode != 'auto'):
            mesh, mouth, _, _, _ = refine_upload_topology(
                mesh, surface, mouth_mode, handle_band=handle_band, allow_ears=allow_ears,
                target_faces=config.HIGH_TARGET_FACES if high_quality else None,
            )
        else:
            mouth = find_opening(mesh)
        # A frontal silhouette alone cannot establish a circular cross-section.
        if not protected:
            mesh, mouth = polish_opening(mesh, mouth)
        detail = surface.texture_from_original(texture_source) if texture_source is not None else surface.atlas
        plan = refs.get('recipe') or {}
        recipe = TextureRecipe.patched(plan['textureRecipe']) if plan else default_recipe_from_surface(surface, evidence)
        if high_quality:
            progress('烘焙 2K 贴图', 95)
        textured = upload_texture(
            mesh, surface, mouth, handle_band=handle_band, detail_photo=detail, recipe=recipe,
            texture_height=config.HIGH_TEXTURE_HEIGHT if high_quality else 1536,
        )
        if any(usable_reference(metadata.get(a, {}), texture=True) for a in views):
            from .multiview_texture import apply_multiview_texture

            textured, warnings = apply_multiview_texture(textured, surface, detail, views, recipe, metadata=metadata)
            if warnings:
                _trace(task_id, 'texture', '多视角融合', 78, '完成轮廓配准与釉色融合',
                       version=version, refine=refine, warnings=warnings)
        return trimesh.Scene(textured)
    return surface.texture_scene(mesh, diagnosis) if diagnosis is not None else trimesh.Scene(surface.texture(mesh))


def _critique(task_id, version, scene, evidence_surface, diagnosis, engine, original, refine, *, use_vision,
              geometry_note=None, views=None, metadata=None, gray_mode=False):
    _change(task_id, refine, stage='渲染六视图并核对质量', progress=83)
    assessment, quality, grid, mesh, evidence = review(
        scene, evidence_surface, diagnosis, engine, original, use_vision=use_vision,
        allow_redraw=False, views=views, metadata=metadata, gray_mode=gray_mode,
    )
    if geometry_note:
        assessment['note'] = geometry_note
    grid_url = _write(task_id, f'{version}.render_4view.png', encode_image(grid, 'PNG'), refine)
    top_url = None
    if (top := grid.info.get('topView')) is not None:
        top_url = _write(task_id, f'{version}.render_top.png', encode_image(top, 'PNG'), refine)
    _trace(task_id, 'critic', '联合质检', 92, f"{assessment['score']:.1f} 分 · {assessment['note']}",
           version=version, refine=refine, imageUrl=grid_url, topViewUrl=top_url, defects=assessment['defects'])
    return assessment, quality, grid_url, mesh, evidence


def _publish_version(task_id, version, parent, source, scene, assessed, references, started, refine=False, instruction=None):
    assessment, quality, grid_url, mesh, evidence = assessed
    if storage.reconstruction(task_id).get('importStats', {}).get('optimized'):
        from .external_model import optimize_browse_textures

        optimize_browse_textures(scene)
    model_url = _write(task_id, f'{version}.glb', scene.export(file_type='glb'), refine)
    heatmap_url = _write(task_id, f'{version}.heatmap.glb', make_heatmap_mesh(mesh, evidence).export(file_type='glb'), refine)
    record = {
        'id': version, 'parentId': parent, 'source': source, 'instruction': instruction,
        'modelUrl': model_url, 'heatmapUrl': heatmap_url, 'renderUrl': grid_url,
        'assessment': assessment, 'quality': quality, 'elapsedMs': round((time.monotonic() - started) * 1000),
        **references,
    }
    if (artifact_dir(task_id) / f'{version}.render_top.png').is_file():
        record['topViewUrl'] = f'/files/{task_id}/{version}.render_top.png'
    record['geometry'] = _describe_geometry(mesh, evidence, record['elapsedMs'], storage.reconstruction(task_id))
    sizes = {
        texture.size for part in scene.geometry.values()
        if isinstance((texture := getattr(getattr(getattr(part, 'visual', None), 'material', None),
                                          'baseColorTexture', None)), Image.Image)
    }
    if sizes:
        record['geometry']['report']['textureDimensions'] = [list(size) for size in sorted(sizes)]
    if not refine:
        task = storage.reconstruction(task_id)
        _change(task_id, versions=[*task['versions'], record])
    return record


def _describe_geometry(mesh, evidence, elapsed, task):
    from .main import _fingerprint_of

    shape = compute_coarse_shape(mesh)
    params = measure_profile(shape)
    measured = None
    if height := task.get('inputHeightCm'):
        measured = dict(
            heightCm=height, heightSource='input', mouthCm=round(params['mouthDiameter'] * height / 30, 1),
            bellyCm=round(params['maxBellyDiameter'] * height / 30, 1),
            footCm=round(params['footDiameter'] * height / 30, 1), bellyPosition=params['bellyPosition'],
            unit='厘米（按输入的通高换算）', method='重建网格比例按输入通高标定',
        )
    report = build_report(mesh, evidence, elapsed)
    if task['resolvedEngine'] in CLOUD_ENGINES:
        report['note'] = '可观测性按表面朝向估算；单张原图只提供正面证据，合成视图和背面材质均为推断。'
    elif task['resolvedEngine'] == 'external-glb':
        report['note'] = '可观测性按表面朝向估算。模型的几何和材质来自导入文件，热力图为观察角度的启发式提示。'
    return dict(shape=shape, params=params, measured=measured, report=report, fingerprint=_fingerprint_of(params))


def version_geometry(task, record):
    if geometry := record.get('geometry'):
        return geometry
    mesh = trimesh.load_scene(artifact_dir(task['taskId']) / f"{record['id']}.glb", process=False).to_geometry()
    mesh.merge_vertices(merge_tex=True, merge_norm=True)
    return _describe_geometry(mesh, vertex_uncertainty(mesh), record.get('elapsedMs', 0), task)


def select_model_version(task, version):
    record = next((item for item in task.get('versions', []) if item['id'] == version), None)
    if record is None:
        return None
    if version == task['currentVersion']:
        return {**task, 'selectedVersion': version}
    geometry = version_geometry(task, record)
    fields = {key: record.get(key) for key in ('modelUrl', 'heatmapUrl', 'quality', 'assessment', 'purifiedImageUrl',
                                             'multiviewUrls', 'viewMeta', 'recipe', 'shapeInputAngles')}
    porcelain = {**task['porcelain'], 'modelUrl': record['modelUrl'], 'quality': record['quality'],
                 **{key: geometry[key] for key in ('shape', 'params', 'measured', 'fingerprint')}}
    if task['resolvedEngine'] == 'external-glb' and not task.get('originalImageUrl'):
        porcelain['imageUrl'] = record['renderUrl']
    return {**task, **fields, 'porcelain': porcelain, 'selectedVersion': version, 'previewUrl': None,
            'resolvedEngine': record.get('engine', task['resolvedEngine']),
            'shape': geometry['shape'], 'report': geometry['report'], 'measured': geometry['measured']}


def _publish_current(task_id, record, assessed, task, diagnosis, elapsed, refine=False):
    _, quality, _, mesh, evidence = assessed
    geometry = record.get('geometry') or _describe_geometry(mesh, evidence, elapsed, task)
    shape, params, measured = (geometry[key] for key in ('shape', 'params', 'measured'))
    engine = record.get('engine', task['resolvedEngine'])
    cloud = engine in CLOUD_ENGINES
    method = '云端原图直出 · PBR 请求' if task['mode'] == 'cloud-direct' else (
        '智能体云端三维重建 · PBR 请求' if cloud else '智能体本地重建 · 正面照片投影')
    if engine == 'external-glb':
        method = '外部 GLB · 本地优化与质检'
    if engine == TURBO_ENGINE:
        method = ('本地混元 2mv Turbo · 多视角重建与贴图' if record.get('stage') == 'skin'
                  else '本地混元 2mv Turbo · 多视角白模')
    last_review = next((r for r in reversed(task.get('toolTrace', ())) if 'stagePassed' in r
                        and r.get('operationId') == (refine or None)), {})
    status_label = '完成'
    if last_review.get('stagePassed') is False:
        status_label = '白模待复核' if last_review['stage'] == 'bone' else '外观待复核'
    if task['mode'] == 'agentic' and engine == 'hunyuan':
        if status_label == '白模待复核' and not refine:
            method = '智能体本地重建 · 单视角白模'
        elif any(usable_reference((record.get('viewMeta') or {}).get(a, {}), texture=True)
                 for a in (record.get('multiviewUrls') or {})):
            method = '智能体本地重建 · 多视角融合贴图'
    name = diagnosis['type'] if diagnosis['type'] != '未知' else '上传器物'
    display_name = (task.get('porcelain', {}).get('name') if refine else None) or name
    parts = [
        dict(id=key, name=label, yMin=low * 30, yMax=high * 30, formDescription='', history='', knowledge='')
        for key, label, low, high in (
            ('foot', '器足', 0, .12), ('mouth', '器口', .92, 1), ('neck', '器颈', .75, .92),
            ('decoration', '纹饰区域', .45, .60), ('body', '器身', .12, .75),
        )
    ]
    porcelain = dict(
        id=task_id, name=display_name, dynasty='unknown', dynastyName='年代未定', period='', category=diagnosis['category'],
        summary=diagnosis['summary'], description=diagnosis['summary'], history='', parts=parts, sources=[],
        formFeatures=diagnosis['features'], decorationFeatures=diagnosis['decorationFeatures'], craftFeatures=[],
        shape=shape, params=params, measured=measured, modelMethod=method, fingerprint=geometry['fingerprint'],
        imageUrl=record['renderUrl'] if task['resolvedEngine'] == 'external-glb' and not task.get('originalImageUrl')
                 else f'/files/{task_id}/image.jpg', modelUrl=record['modelUrl'], quality=quality,
        glaze=dict(color='#ede5d3', roughness=.38, metalness=.05, clearcoat=.5, decoration='plain'),
    )
    report = {**geometry['report'], 'elapsedMs': int(elapsed)}
    values = dict(
        status='success', stage=status_label, progress=100, currentVersion=record['id'], porcelain=porcelain,
        recognition={**diagnosis, 'type': name, 'note': diagnosis['summary']}, report=report, shape=shape,
        note=method, quality=quality, assessment=record['assessment'], measured=measured,
        **{key: record.get(key) for key in ('modelUrl', 'heatmapUrl', 'purifiedImageUrl', 'multiviewUrls',
                                          'viewMeta', 'recipe', 'shapeInputAngles')},
    )
    if record.get('engine'):
        values['resolvedEngine'] = record['engine']
    if refine and not any(item['id'] == record['id'] for item in task['versions']):
        values['versions'] = [*task['versions'], record]
    if refine:
        values['refinement'] = {'status': 'success', 'version': record['id'],
                                'parentId': record['parentId'], 'progress': 100, 'stage': '精修完成'}
    _change(task_id, refine, **values)


def _better(candidate, best):
    current, previous = candidate['assessment'], best['assessment']
    if current['critical'] != previous['critical']:
        return not current['critical']
    if current['basis'] != previous['basis']:
        return current['geometryScore'] > previous['geometryScore']
    return current['score'] > previous['score']


def _calibrate_from_side(task_id, scene, base, assessed, refs, evidence_surface, diagnosis, engine, original_image):
    evidence = diagnosis.get('sideEvidence', {})
    target = evidence.get('ratio')
    measured = base['assessment']['measurements']['depthRatio']
    if not evidence:
        return None
    if target is None or target >= .78 or measured is None or measured - target <= .15:
        reason = ('侧图厚宽比未通过核验' if target is None else '双图未显示需要压薄的差异')
        _trace(task_id, 'calibrate', '侧图厚度校准', 94, f'{reason}，保留原始厚度')
        return None
    started = time.monotonic()
    version = 'v2'
    try:
        candidate = refine_scene(scene, {'depth': target / measured})
        checked = _critique(task_id, version, candidate, evidence_surface, diagnosis, engine, original_image, False,
                            use_vision=False, geometry_note='以侧面照片检查腹部厚度')
        actual = checked[0]['measurements']['depthRatio']
        _check_depth(assessed, checked, diagnosis)
        _guard_geometry(assessed, checked, evidence_surface, require_photo_holes=False, recipe=refs.get('recipe'))
    except ValueError as exc:
        _trace(task_id, 'calibrate', '侧图厚度校准', 94, f'{exc}，已保留初版')
        return None
    detail = {'before': measured, 'target': target, 'after': actual}
    _trace(task_id, 'calibrate', '侧图厚度校准', 94,
           f'腹部厚宽比 {measured:.2f} → {actual:.2f}，双图目标 {target:.2f}，保留颈口', version=version)
    record = _publish_version(task_id, version, base['id'], 'side-calibrated', candidate, checked,
                              {**refs, 'sideCalibration': detail}, started)
    return candidate, record, checked


def _repair_mouth(task_id, scene, base, refs, evidence_surface, diagnosis, engine, original_image):
    actions = {key: value for key, value in base['assessment']['actions'].items() if key in {'mouth', 'cavity'}}
    if (diagnosis.get('mouthMode') != 'open' and diagnosis.get('mouthEvidence') not in {'front', 'real_top'}
            and not _front_mouth_evidence(evidence_surface)):
        actions.pop('mouth', None)
    if not actions:
        return None
    instruction = '安全打开瓶口' if 'mouth' in actions else '清理瓶口内部拉丝'
    version = f"v{int(base['id'][1:]) + 1}"
    started = time.monotonic()
    try:
        candidate = refine_scene(scene, actions, diagnosis=diagnosis, preserve_pbr=engine in CLOUD_ENGINES)
        checked = _critique(task_id, version, candidate, evidence_surface, diagnosis, engine, original_image, False,
                            use_vision=False, geometry_note='局部开腔与内腔材质复核')
        metrics = checked[0]['measurements']
        if metrics['mouthState'] != 'open' or checked[0]['actions'].keys() & actions.keys():
            raise ValueError('俯视复核未确认修复有效')
        if evidence_surface is not None:
            from .upload_topology import _handle_holes, photo_lip, visible_handle_holes

            holes = _handle_holes(evidence_surface, photo_lip(evidence_surface))
            if holes:
                before = visible_handle_holes(scene.to_geometry(), evidence_surface, holes)
                after = visible_handle_holes(checked[3], evidence_surface, holes)
                if any(seen and not kept for seen, kept in zip(before, after)):
                    raise ValueError('器口修复遮住了原有耳孔')
    except (ValueError, OSError) as exc:
        _trace(task_id, 'retry', '器口安全复核', 94, f'{exc}，保留原版')
        return None
    _trace(task_id, 'retry', '器口自动修复', 94, instruction, version=version)
    record = _publish_version(task_id, version, base['id'], 'auto', candidate, checked, refs, started)
    return candidate, record, checked


def _regularize_round(task_id, scene, base, assessed, refs, evidence_surface, diagnosis, engine, original_image):
    target = _depth_target(diagnosis)
    if target is None or abs(target - 1.) > .05 or diagnosis.get('axisSymmetric') is False:
        return None
    eligible = eligible_round_vessel(assessed[3], evidence_surface, diagnosis)
    if eligible is None:
        return None
    sections, before = eligible
    version = f"v{int(base['id'][1:]) + 1}"
    started = time.monotonic()
    try:
        candidate = regularize_round_vessel(scene, sections)
        checked = _critique(task_id, version, candidate, evidence_surface, diagnosis, engine, original_image, False,
                            use_vision=False, geometry_note='无附件圆器 · 肩部与口沿轴对称复核')
        corrected = round_vessel_sections(checked[3])
        if corrected is None:
            raise ValueError('规整后未取得有效截面')
        after = round_vessel_metrics(corrected)
        defect_keys = ('shoulderRoundError', 'shoulderOffset', 'rimRoundError')
        if (sum(after[key] for key in defect_keys) >= sum(before[key] for key in defect_keys) * .93
                or any(after[key] > before[key] + .04 for key in defect_keys)):
            raise ValueError('规整后未通过肩部和口沿改善复核')
        _guard_geometry(assessed, checked, evidence_surface, recipe=refs.get('recipe'), require_improvement=True)
    except (ValueError, OSError) as exc:
        _trace(task_id, 'round', '圆器规整复核', 94, f'{exc}，保留原版')
        return None
    detail = {'before': before, 'after': after}
    _trace(task_id, 'round', '无附件圆器规整', 94,
           f"肩部圆度误差 {before['shoulderRoundError']:.1%} → {after['shoulderRoundError']:.1%}，保留器足与开口",
           version=version)
    record = _publish_version(task_id, version, base['id'], 'auto', candidate, checked,
                              {**refs, 'roundRegularization': detail}, started)
    return candidate, record, checked


def _load_reference(task_id, url):
    return (artifact_dir(task_id) / url.rsplit('/', 1)[-1]).read_bytes()


def _read_references(task_id, refs):
    views = {angle: _load_reference(task_id, url) for angle, url in (refs.get('multiviewUrls') or {}).items()}
    task = storage.reconstruction(task_id) or {}
    hosted_assets = task.get('_hostedAssets', {})
    hosted = {angle: hosted_assets[url] for angle, url in (refs.get('multiviewUrls') or {}).items()
              if url in hosted_assets}
    return views, hosted


def run_pipeline(task_id, original, baseline=False, side_photo=None, additional_photos=None, *, resume=False,
                 inferred_photos=None):
    started = time.monotonic()
    try:
        with _workers:
            task = storage.reconstruction(task_id)
            if not _work_active(task, False):
                return
            engine = task['resolvedEngine']
            quality_options = {'high_quality': True} if task.get('outputQuality') == 'high' else {}
            use_vision = provider_status()['visionConfigured'] and not baseline
            director_steps = min(task.get('maxRefineRounds', 4), vision_agent.max_auto_steps()) if use_vision else 0
            directed = director_steps > 0
            original_image = _decode(original, max_size=2560)
            manual_cut = task.get('reflectionCutOverride')
            if resume:
                diagnosis = task['diagnosis']
                refs = {key: task.get(key) for key in REFERENCE_FIELDS}
                views, hosted = _read_references(task_id, task)
                front = open_reference(_load_reference(task_id, refs['purifiedImageUrl']))
                evidence_surface = _surface(open_reference((artifact_dir(task_id) / 'evidence.png').read_bytes()))
                source = 'top' if diagnosis.get('mouthEvidence') == 'real_top' else None
                _set_mouth_evidence(diagnosis, evidence_surface, views, refs.get('viewMeta') or {}, source)
            else:
                _change(task_id, stage='视觉导演规划器型与材质', progress=5)
                diagnosis = diagnose(original, use_vision=False)
                plan, observed = vision_agent.plan_reconstruction(
                    original, side_photo, task['engine'], diagnosis=diagnosis, use_vision=use_vision,
                    additional_photos=additional_photos,
                    available_engines=agent_candidates(multiview=True, **quality_options) if use_vision else None,
                )
                if observed:
                    from .vision_diagnose import normalize_diagnosis

                    diagnosis = normalize_diagnosis(observed)
                    diagnosis.update(type=plan.vesselType, category=plan.category, summary=plan.reasoning,
                                     mouthObservation=plan.mouthExpected, hasReflection=plan.hasReflection,
                                     bottomCut=plan.bottomCut, flatProfile=plan.flatProfile, depthRatio=plan.depthRatio)
                diagnosis['mouthMode'] = task.get('mouthMode', 'auto')
                diagnosis.update(condition=plan.condition, attachmentType=plan.attachmentType, viewRoles=plan.viewRoles)
                record_capture_evidence(diagnosis, task.get('captureRisks', ()))
                if task.get('shapePrior') == 'flat':
                    diagnosis.update(flatProfile=True, axisSymmetric=False, depthRatio=diagnosis['depthRatio'] or .33)
                original_url = _write(task_id, 'diagnosed.jpg', original)
                recipe = asdict(plan)
                recipe['useAiMultiview'] = task['enableMultiview'] and plan.useAiMultiview and image_edit_configured()
                if (task['engine'] == 'auto' and not baseline and task['enableMultiview']
                        and not task.get('reviewViewsBefore3d') and not (side_photo or additional_photos or inferred_photos)):
                    _plan_single_photo(recipe, observed, agent_candidates(multiview=True, **quality_options), directed)
                if task['engine'] == 'auto' and not baseline:
                    angles = set(additional_photos or {}) | set(inferred_photos or {}) | ({'right'} if side_photo else set())
                    if recipe['useAiMultiview']:
                        angles.update(recipe['generateAngles'])
                    engine = agent_engine('auto', multiview=bool(angles - {'top'}), preferred=plan.preferredEngine,
                                          **quality_options)
                _change(task_id, diagnosis=diagnosis, originalImageUrl=original_url, recipe=recipe, resolvedEngine=engine)
                _trace(task_id, 'diagnose', '视觉导演规划', 15, diagnosis['summary'], imageUrl=original_url)
                front, views, hosted, refs = None, {}, {}, {}
                if not baseline:
                    front, views, hosted, refs = _references(task_id, 'v1', original, diagnosis, engine,
                                                              recipe['useAiMultiview'], manual_cut=manual_cut,
                                                              side_photo=side_photo, additional_photos=additional_photos,
                                                              inferred_photos=inferred_photos, task=task, recipe=recipe)
                elif engine not in CLOUD_ENGINES:
                    front, _, _, _ = _foreground(original_image)
                evidence_front = front
                if baseline:
                    try:
                        evidence_front = purify(original, diagnosis, manual_cut=manual_cut)[0]
                    except ValueError:
                        evidence_front = None
                evidence_surface = _surface(evidence_front) if evidence_front is not None else None
                if evidence_surface is not None:
                    _write(task_id, 'evidence.png', encode_image(evidence_front, 'PNG'))
                    record_glaze_evidence(diagnosis, evidence_surface.glaze)
                    if not baseline and not observed:
                        recipe['textureRecipe'] = asdict(default_recipe_from_surface(evidence_surface, diagnosis))
                        recipe['surfaceClass'] = recipe['textureRecipe']['strategy']
                    if not baseline and diagnosis.get('sideEvidence', {}).get('ratio') is not None:
                        recipe['flatProfile'] = diagnosis['flatProfile']
                        recipe['depthRatio'] = diagnosis['sideEvidence']['ratio']
                source = observed.get('mouthEvidenceView') if plan.mouthExpected == 'open' else None
                # Older single-image diagnosis providers can report an explicit visible mouth.
                if source is None and observed.get('mouth') == 'open' and not additional_photos:
                    source = 'front'
                _set_mouth_evidence(diagnosis, evidence_surface, views, refs.get('viewMeta') or {}, source)
                if not baseline:
                    mode = diagnosis.get('mouthMode')
                    recipe['mouthExpected'] = mode if mode in {'open', 'covered'} else diagnosis.get('mouthObservation') or 'unknown'
                hosted_assets = {refs['multiviewUrls'][angle]: url for angle, url in hosted.items()}
                _change(task_id, diagnosis=diagnosis, _hostedAssets=hosted_assets, **refs)
                if task.get('reviewViewsBefore3d'):
                    _change(task_id, status='awaiting_review', stage='等待确认多视角参考图', progress=40)
                    return

            attempted = set()
            usable_views = _shape_views(views, refs.get('viewMeta') or {})
            trial = (refs.get('recipe') or {}).get('singlePhotoCheck')
            if task['engine'] == 'auto' and not baseline and not (trial and trial['angle']):
                engine = agent_engine('auto', multiview=bool(usable_views),
                                      preferred=(refs.get('recipe') or {}).get('preferredEngine'), **quality_options)
                _change(task_id, resolvedEngine=engine)
                _trace(task_id, 'generate', '按实拍与配方选择引擎', 41,
                       f'选用 {engine}，通过形状核验的辅助视角 {", ".join(usable_views) or "无"}')
            while True:
                if trial and trial['angle']:
                    scene, engine = _single_photo_trial(task_id, front, views, refs, diagnosis, evidence_surface, original_image)
                    _change(task_id, resolvedEngine=engine, **refs)
                    _trace(task_id, 'critic', '用实拍筛选白模', 80, trial['reason'], version='v1')
                    # Retain the preview and provenance, but never feed the hypothesis
                    # back into structure verification, material baking or inspection.
                    views, hosted = {}, {}
                    break
                try:
                    scene = _generate(task_id, 'v1', engine, front, views, raw=original if baseline else None,
                                      diagnosis=diagnosis, texture_source=original_image, hosted=hosted, refs=refs,
                                      defer_texture=directed, **quality_options)
                    break
                except (ProviderError, RuntimeError, ValueError) as exc:
                    if baseline or task['engine'] != 'auto' or engine not in (*CLOUD_ENGINES, TURBO_ENGINE):
                        raise
                    attempted.add(engine)
                    try:
                        engine = agent_engine('auto', exclude=attempted, multiview=bool(usable_views), **quality_options)
                    except RuntimeError:
                        raise exc from None
                    _change(task_id, resolvedEngine=engine)
                    _trace(task_id, 'generate', '引擎回退', 70,
                           f'{redact_secrets(exc)[:120]}，转用 {engine}')

            turbo = engine == TURBO_ENGINE
            refs = {**refs, 'engine': engine}
            if engine == 'hunyuan' and refs.get('recipe') and any(
                    usable_reference(refs['viewMeta'].get(a, {}), texture=True) for a in views):
                refs['recipe']['textureRecipe']['side_wrap_mode'] = 'multiview'
            assessed = _critique(task_id, 'v1', scene, evidence_surface, diagnosis, engine, original_image, False,
                                 use_vision=use_vision and not directed, views=views, metadata=refs.get('viewMeta'),
                                 gray_mode=directed)
            best = _publish_version(task_id, 'v1', None, 'initial', scene, assessed, refs, started)
            protected = diagnosis.get('condition') == 'damaged' or diagnosis.get('attachmentType') == 'hanging_rings'
            calibrated = None if turbo or directed or protected else _calibrate_from_side(
                task_id, scene, best, assessed, refs, evidence_surface, diagnosis, engine, original_image)
            if calibrated:
                scene, best, assessed = calibrated
            if directed:
                best, assessed = _direct(task_id, scene, best, assessed, diagnosis, evidence_surface, original_image,
                                         views, hosted, max_steps=director_steps)
            elif not baseline and not turbo and not protected:
                if not use_vision and engine not in CLOUD_ENGINES:
                    rounded = _regularize_round(task_id, scene, best, assessed, refs, evidence_surface, diagnosis, engine, original_image)
                    if rounded:
                        scene, best, assessed = rounded
                mouth = _repair_mouth(task_id, scene, best, refs, evidence_surface, diagnosis, engine, original_image)
                if mouth:
                    scene, best, assessed = mouth
            _publish_current(task_id, best, assessed, storage.reconstruction(task_id), diagnosis,
                             (time.monotonic() - started) * 1000)
    except TaskInactive:
        pass
    except Exception as exc:
        _fail(task_id, exc)


def run_view_regeneration(task_id, angle, guidance, operation_id):
    def apply(operation, update=None):
        def mutate(task):
            if task.get('viewOperation', {}).get('id') != operation_id:
                return False
            task['viewOperation'] = {**task['viewOperation'], **operation}
            if update:
                update(task)
        return storage.mutate_reconstruction(task_id, mutate)

    try:
        with _workers:
            task = storage.reconstruction(task_id)
            if not task or task.get('viewOperation', {}).get('id') != operation_id:
                return
            front = open_reference(_load_reference(task_id, task['purifiedImageUrl']))
            views, _ = _read_references(task_id, task)
            engine = task['resolvedEngine']

            def save_source(photo):
                return _write(task_id, f'ref-{operation_id}-{angle}.source.png', encode_image(photo, 'PNG'),
                              view_operation=operation_id)

            data, hosted, meta = generate_reference(
                front, task['diagnosis'], angle, anchor=right_anchor(views, task.get('viewMeta') or {}, angle),
                guidance=guidance, recipe=task.get('recipe'), prefer_hosted=multiview_transport(engine) == 'hosted',
                save_source=save_source if engine == TURBO_ENGINE and angle in ('left', 'right') else None,
            )
            previous = (task.get('viewMeta') or {}).get(angle, {})
            if previous.get('score') is not None and (meta.get('score') or 0) < previous['score'] and not meta.get('consistent'):
                raise ValueError('重画一致性评分低于原参考图，保留原图')
            url = _write(task_id, f'ref-{operation_id}-{angle}.png', data, view_operation=operation_id)

            def update(record):
                record.setdefault('multiviewUrls', {})[angle] = url
                record.setdefault('viewMeta', {})[angle] = meta
                if hosted:
                    record.setdefault('_hostedAssets', {})[url] = hosted
                record.setdefault('toolTrace', []).append({'tool': 'regenerate_view', 'args': {'angle': angle},
                                                            'stage': 'refine', 'status': 'accepted', 'outcome': 'accepted',
                                                            'imageUrl': url, 'at': time.time(),
                                                            'reason': '用户重画参考图'})
            apply({'status': 'success'}, update)
    except TaskInactive:
        return
    except (ValueError, ProviderError, OSError) as exc:
        apply({'status': 'error', 'error': redact_secrets(exc)[:200]})
    except Exception as exc:
        logger.error('View regeneration %s failed (%s)', task_id, type(exc).__name__)
        apply({'status': 'error', 'error': '参考图重画失败'})


def _check_front_projection(reference, old_mask, new_mask, *, require_improvement=False, projection_stats=None):
    """Compare fixed-scale projections so a large belly cannot hide a local loss."""
    before_iou, after_iou = (np.count_nonzero(reference & mask) / max(1, np.count_nonzero(reference | mask))
                             for mask in (old_mask, new_mask))
    if projection_stats is not None:
        projection_stats.update(originalIoU=round(before_iou, 5), candidateIoU=round(after_iou, 5))
    if before_iou - after_iou > .01:
        raise ValueError('正面轮廓与实拍的重合度下降超过 1 个百分点')
    h, w = reference.shape
    # Overlapping windows on each side catch one-sided changes at band edges.
    # Allow two pixels per row for rasterization and mask edge noise at 384 px.
    band = max(2, h // 8)
    for side, columns in (('左', slice(None, w // 2)), ('右', slice(w // 2, None))):
        for start in range(0, h - band + 1, band // 2):
            window = slice(start, start + band), columns
            photo = reference[window]
            old, new = (np.count_nonzero(photo ^ mask[window]) for mask in (old_mask, new_mask))
            if new - old > max(2 * band, .04 * np.count_nonzero(photo)):
                raise ValueError(f'{side}侧距顶 {start/h:.0%} 至 {(start+band)/h:.0%} 的局部轮廓偏离实拍')
    if require_improvement and after_iou <= before_iou:
        raise ValueError('候选轮廓没有更贴近实拍')


def _guard_geometry(before, after, surface, *, require_photo_holes=True, repaired_sides=None, recipe=None,
                    require_improvement=False, projection_stats=None):
    if before[3].is_watertight and not after[3].is_watertight:
        raise ValueError('候选网格破坏了原有水密性')
    if before[3].is_winding_consistent and not after[3].is_winding_consistent:
        raise ValueError('候选网格面片朝向不一致')
    if before[0]['measurements'].get('mouthState') == 'open' and after[0]['measurements'].get('mouthState') != 'open':
        raise ValueError('候选版本影响已确认敞开的器口')
    from .upload_handles import find_handle_holes
    from .upload_topology import _handle_holes, frontal_coverage, photo_lip, registered_handle_passages

    projection_width = max(abs(before[3].bounds[:, 0]).max(), abs(after[3].bounds[:, 0]).max(),
                           surface.width / 2 if surface is not None else 0) * 2.06
    h, w = 384, min(1536, max(20, round(384 * projection_width / 30)))
    old_mask = frontal_coverage(before[3], (h, w), projection_width)
    new_mask = frontal_coverage(after[3], (h, w), projection_width)
    for rows, columns in find_handle_holes(old_mask, (w - 1) / 2):
        if new_mask[rows, columns].mean() >= .45:
            raise ValueError('候选网格堵住了原网格的贯通耳孔')
    if surface is None:
        if require_improvement:
            raise ValueError('缺少正面实拍，无法核验轮廓变化')
        return
    photo_width = min(w, max(1, round((w - 1) * surface.width / projection_width) + 1))
    reference = np.zeros((h, w), dtype=bool)
    left = (w - photo_width) // 2
    reference[:, left:left + photo_width] = np.asarray(
        Image.fromarray(surface.mask).resize((photo_width, h), Image.Resampling.NEAREST))
    _check_front_projection(reference, old_mask, new_mask, require_improvement=require_improvement,
                            projection_stats=projection_stats)
    from .structure import paired_holes

    holes = paired_holes(surface, recipe) if recipe is not None else _handle_holes(surface, photo_lip(surface))
    if holes:
        old = registered_handle_passages(before[3], surface, holes)
        new = registered_handle_passages(after[3], surface, holes)
        if any(seen and not kept for seen, kept in zip(old, new)):
            raise ValueError('候选网格堵住了已验证的耳孔')
        required = [passage for (_, cols), passage in zip(holes, new)
                    if repaired_sides is None or (1 if float(np.mean(cols)) >= surface.mask.shape[1] / 2 else -1)
                    in repaired_sides]
        if require_photo_holes and not all(required):
            raise ValueError('原照可见耳孔在候选网格中未贯通')


def _new_version(task_id, refine):
    def reserve(task):
        if not _work_active(task, refine):
            return False
        sequence = max(task.get('versionSequence', 0), *(int(item['id'][1:]) for item in task['versions']))
        if sequence >= 999:
            raise ValueError('该任务已达到版本上限')
        task['versionSequence'] = sequence + 1

    result = storage.mutate_reconstruction(task_id, reserve)
    if result is None:
        raise TaskInactive()
    return f"v{result['versionSequence']}"


def _director_assets(task_id, record, original, views, metadata):
    grid = open_reference(_load_reference(task_id, record['renderUrl'])).convert('RGB')
    return _director_grid(grid, original, views, metadata)


def _director_grid(grid, original, views, metadata):
    return encode_image(reference_grid(grid, original, views, metadata))


def _stack_images(rows):
    image = Image.new('RGB', (rows[0].width, sum(row.height for row in rows)))
    offset = 0
    for row in rows:
        image.paste(row, (0, offset))
        offset += row.height
    return image


def _same_locked_geometry(before, after):
    # Texture charts may duplicate vertices at seams, but the world-space
    # triangles must stay at the exact coordinates approved during bone review.
    first, second = geometry_parts(before), geometry_parts(after)
    if len(first) == len(second) > 1:
        # A GLB round trip can reorder the scene nodes, including the two rings.
        def key(part):
            return len(part.faces), *part.bounds.mean(axis=0).round(5)

        first.sort(key=key)
        second.sort(key=key)
    old = np.concatenate([part.triangles for part in first])
    new = np.concatenate([part.triangles for part in second])
    return old.shape == new.shape and np.allclose(old, new, rtol=0, atol=2e-6)


def _direct(task_id, scene, best, assessed, diagnosis, surface, original, views, hosted, *, max_steps,
            refine=False, instruction=None, bone_only=False):
    from .multiview_texture import apply_multiview_texture, lock_front_detail, rebake_reference_views
    from .upload_surface import apply_repaired_part_texture, find_opening, upload_texture
    from .upload_topology import quick_handle_band
    from .structure import structure_state

    current_task = storage.reconstruction(task_id)
    high_quality = current_task.get('outputQuality') == 'high'
    quality_options = {'high_quality': True} if high_quality else {}
    engine = best.get('engine') or current_task['resolvedEngine']
    front_url = best.get('purifiedImageUrl')
    front = open_reference(_load_reference(task_id, front_url)) if front_url else None
    refs = {key: best.get(key) for key in REFERENCE_FIELDS}
    if refine and best['id'] == current_task.get('currentVersion'):
        refs.update({key: current_task[key] for key in ('multiviewUrls', 'viewMeta') if current_task.get(key)})
    refs['viewMeta'] = dict(refs.get('viewMeta') or {})
    refs['multiviewUrls'] = dict(refs.get('multiviewUrls') or {})
    detail = (surface.texture_from_original(original) if original is not None else surface.atlas) if surface else None
    photograph = surface.reference_photo(original) if surface is not None else None
    zones = list(best.get('repairedParts') or [])
    stage = 'bone'
    states = {}
    structures = {}
    plan = refs.get('recipe') or {}
    if plan.get('singlePhotoCheck'):
        views = {a: data for a, data in views.items() if refs['viewMeta'].get(a, {}).get('source') == 'real_photo'}
    can_generate = (not plan.get('singlePhotoCheck')
                    and current_task.get('aiMultiview', current_task.get('enableMultiview', False))
                    and plan.get('condition') != 'damaged' and plan.get('useAiMultiview', True)
                    and image_edit_configured())

    def texture_recipe():
        plan = refs.get('recipe') or {}
        return (TextureRecipe.patched(plan['textureRecipe']) if plan.get('textureRecipe')
                else default_recipe_from_surface(surface, diagnosis))

    def bake(model, recipe, reference_views, metadata, repair_zones, *, fusion=True, lock=False, angles=()):
        if surface is None:
            return model
        if engine in (*CLOUD_ENGINES, 'external-glb') and not repair_zones:
            if lock:
                return lock_front_detail(model, surface, detail, recipe)
            if angles:
                textured, warnings = rebake_reference_views(model, surface, detail, reference_views,
                                                            recipe, metadata, angles)
            else:
                return model
        else:
            mesh = welded_geometry(geometry_parts(model))
            repairs = [(zone, open_reference(_load_reference(task_id, zone['photoUrl']))) for zone in repair_zones]
            mouth = find_opening(mesh)
            band = None if plan.get('condition') == 'damaged' or plan.get('attachmentType') == 'none' else quick_handle_band(surface)
            textured = upload_texture(mesh, surface, mouth, handle_band=band,
                                      detail_photo=detail, recipe=recipe,
                                      texture_height=config.HIGH_TEXTURE_HEIGHT if high_quality else 1536)
            warnings = []
            if fusion and any(usable_reference(metadata.get(a, {}), texture=True) for a in reference_views):
                textured, warnings = apply_multiview_texture(textured, surface, detail, reference_views, recipe,
                                                             metadata=metadata, repaired_parts=repairs)
            else:
                textured = apply_repaired_part_texture(textured, surface, repairs)
            if plan.get('attachmentType') == 'hanging_rings' and len(geometry_parts(model)) == 3:
                from .hanging_rings import split_textured
                textured = split_textured(textured, geometry_parts(model))
            else:
                textured = trimesh.Scene(textured)
        if warnings:
            _trace(task_id, 'texture', '多视角融合', 90, '完成配准与贴图', refine=refine, warnings=warnings)
        return textured

    def trace(entry):
        def update(task):
            if not _work_active(task, refine):
                return False
            clean = {**entry, 'at': time.time(), **({'operationId': refine} if refine else {})}
            task.setdefault('toolTrace', []).append(clean)

        if storage.mutate_reconstruction(task_id, update) is None:
            raise TaskInactive()

    def keep(version):
        states[version] = scene, best, assessed, refs, views, hosted, zones, asset

    def observation():
        state = {'version': best['id'], 'engine': engine, 'recipe': refs.get('recipe'), 'views': refs['viewMeta'],
                 'assessment': {key: assessed[0][key] for key in ('score', 'defects', 'measurements')},
                 'acceptedVersions': list(states), 'hasOriginal': surface is not None, 'canGenerateViews': can_generate,
                 'canOpenMouth': _can_open_mouth(diagnosis, surface, views, refs['viewMeta'])}
        if stage == 'bone':
            state['depthTarget'] = _depth_target(diagnosis)
            if not refine:
                state['geometryActions'] = [a for a in vision_agent.ACTIONS
                                            if a not in ('round_shoulder', 'symmetry', 'adjust_depth')]
                if state['depthTarget'] is not None:
                    state['geometryActions'].append('adjust_depth')
                    if abs(1. - state['depthTarget']) <= .05 and diagnosis.get('axisSymmetric') is True:
                        state['geometryActions'].extend(('round_shoulder', 'symmetry'))
            if best['id'] not in structures:
                structures[best['id']] = structure_state(assessed[3], surface, plan, views, refs['viewMeta'],
                                                         assessed[0]['measurements'], state['canOpenMouth'],
                                                         can_split=engine in ('hunyuan', TURBO_ENGINE))
            state.update(structures[best['id']])
        return state, [asset]

    def source_for(region):
        angle = {'side_right': 'right', 'side_left': 'left', 'back': 'back', 'mouth_top': 'top'}.get(region)
        if angle is None:
            return photograph, 'ORIGINAL'
        if refs['viewMeta'].get(angle, {}).get('role') == 'exclude':
            return None, 'EXCLUDED'
        label = 'ORIGINAL' if refs['viewMeta'].get(angle, {}).get('source') == 'real_photo' else 'AI REFERENCE'
        return open_reference(views[angle]) if angle in views else None, label

    def assessment_for(candidate, version):
        return _critique(task_id, version, candidate, surface, diagnosis, engine, original, refine,
                         use_vision=False, gray_mode=stage == 'bone')

    def save_candidate(version, candidate, checked, candidate_refs, started, source):
        record = _publish_version(task_id, version, best['id'], source, candidate, checked,
                                  candidate_refs, started, refine, instruction)
        if refine:
            task = storage.reconstruction(task_id)
            _change(task_id, refine, versions=[*task['versions'], record])
        return record

    def execute(name, args):
        nonlocal scene, best, assessed, refs, views, hosted, zones, asset
        if not _work_active(storage.reconstruction(task_id), refine):
            raise TaskInactive()
        if name in {'finish', 'rollback'}:
            version = args.get('accept_version') or args.get('target_version')
            if version not in states:
                raise ValueError('只能选择当前阶段已通过质检的历史版本')
            if name == 'finish' and version != best['id']:
                raise ValueError('请使用 rollback 返回历史版本')
            changed = version != best['id']
            scene, best, assessed, refs, views, hosted, zones, asset = states[version]
            return {'status': 'rolled_back' if changed else 'accepted', 'version': version,
                    'modelChanged': changed}, None
        if name == 'inspect_closeup':
            region = args['region']
            source, label = source_for(region)
            parts = geometry_parts(scene)
            image = render_closeup(parts, region, source, gray_mode=stage == 'bone', source_label=label)
            if region == 'mouth_top' and photograph is not None:
                rim = render_closeup(parts, 'neck_shoulder', photograph, gray_mode=stage == 'bone',
                                     bbox=(.1, 0, .9, .23), source_label='FRONT PHOTO')
                image = _stack_images([rim, image])
            data = encode_image(image, 'PNG')
            url = _write(task_id, f'closeup-{uuid4().hex}.png', data, refine)
            return {'status': 'observed', 'version': best['id'], 'closeupUrl': url, 'imageUrl': url}, data

        started = time.monotonic()
        edited_recipe = texture_recipe()
        candidate_refs = {**refs, 'engine': engine, 'stage': stage}
        candidate_views, candidate_hosted, candidate_zones = views, hosted, zones
        region = args.get('region', 'side_right')
        bbox = None
        part_iou = None
        pending_host = None
        fix = None
        if stage == 'bone' and plan.get('condition') == 'damaged':
            raise ValueError('保留实拍残损，不自动改变原物拓扑')
        if name == 'separate_rings':
            from .hanging_rings import separate_rings

            angle = region.removeprefix('side_')
            if angle not in observation()[0].get('ringViews', ()):
                raise ValueError('需要有实拍依据的独立环及成对的固定耳孔')
            candidate, fit = separate_rings(assessed[3], surface, views[angle], args['bbox'])
            candidate_refs['ringFit'] = fit
            fix = 'attachments'
        elif name == 'edit_geometry':
            from .interactive_refine import apply_geometry_tool

            action = args['action']
            if action in {'open_mouth', 'deepen_cavity', 'thin_rim'}:
                if region not in {'mouth_top', 'neck_shoulder'}:
                    raise ValueError('编辑内腔前须先检查口沿或顶部特写')
                if action == 'open_mouth' and not _can_open_mouth(diagnosis, surface, views, refs['viewMeta']):
                    raise ValueError('开腔需要用户明确选择或实拍敞口证据')
                if action != 'open_mouth' and assessed[0]['measurements'].get('mouthState') != 'open':
                    raise ValueError('当前网格须已有敞口才能改动内腔')
            candidate = apply_geometry_tool(scene, action, args['value'], diagnosis,
                                            preserve_pbr=engine in (*CLOUD_ENGINES, 'external-glb'))
            fix = {'open_mouth': 'mouth_cavity', 'deepen_cavity': 'mouth_cavity', 'thin_rim': 'mouth_cavity',
                   'trim_foot': 'foot_base'}.get(action, 'silhouette')
        elif name == 'repair_part':
            from .part_repair import repair_part

            if surface is None:
                raise ValueError('局部重造需要核验通过的正面照片')
            if args['part_type'] not in observation()[0]['partTypes']:
                raise ValueError('照片配方不支持该附件手术')
            if args['part_type'] == 'pair_ears' and region not in {'ear_left', 'ear_right', 'neck_shoulder'}:
                raise ValueError('双耳重造需要颈肩或耳部特写')
            bbox = args['bbox']
            camera, window, _ = vision_agent.REGIONS[region]
            mid_x, mid_y = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
            if camera != 'front' or not (window[0] <= mid_x <= window[2] and window[1] <= mid_y <= window[3]):
                raise ValueError('部件框须位于已取证的正面区域')
            part_views = {}
            rank_ears = engine == TURBO_ENGINE and args['part_type'] == 'pair_ears'
            for angle, reference in views.items():
                meta = refs['viewMeta'].get(angle, {})
                if not usable_reference(meta, texture=True):
                    continue
                supplied_hint = (rank_ears and meta.get('source') == 'ai_inferred'
                                 and meta.get('provider') == 'user_supplied' and angle in ('left', 'right'))
                if meta.get('source') == 'real_photo' or supplied_hint:
                    source_url = meta.get('partSourceUrl')
                    if engine == TURBO_ENGINE and source_url:
                        try:
                            reference = _load_reference(task_id, source_url)
                        except FileNotFoundError:
                            pass  # Older task copies may only contain the framed preview.
                    part_views[angle] = reference

            def save_ear_panel(side, panel):
                return _write(task_id, f'triplet-{uuid4().hex}.png', panel, refine)

            if rank_ears:
                _trace(task_id, 'critic', '双耳白模择优', 78, '每只耳最多生成三种局部白模，分别核对轮廓、通孔和斜侧面',
                       refine=refine)
            mesh, _, repaired_zones, crops, part_iou = repair_part(
                assessed[3], surface, original, part_type=args['part_type'], bbox=bbox,
                mirror=args['mirror'], engine=engine, views=part_views,
                reviewer=vision_agent.review_ear_crops if rank_ears else None,
                judge=vision_agent.choose_ear_mesh if rank_ears else None,
                publish=save_ear_panel if rank_ears else None,
            )
            candidate = trimesh.Scene(mesh)
            for zone, crop in zip(repaired_zones, crops):
                zone['photoUrl'] = _write(task_id, f'part-{uuid4().hex}.png', encode_image(crop.photo, 'PNG'), refine)
            replaced = {(zone['side'], zone['knob']) for zone in repaired_zones}
            candidate_zones = [zone for zone in zones if (zone['side'], zone['knob']) not in replaced] + repaired_zones
            fix = 'attachments'
        else:
            if surface is None:
                raise ValueError('外观编辑需要核验通过的正面照片')
            if name == 'retexture':
                edited_recipe = TextureRecipe.patched(args['recipe_patch'], edited_recipe)
                cloud = engine in (*CLOUD_ENGINES, 'external-glb') and not zones
                if cloud and not args.get('lock_front_detail'):
                    raise ValueError('云端贴图支持正面原照细节锁定')
                fusion = args.get('use_multiview_fusion', edited_recipe.side_wrap_mode == 'multiview')
                candidate = bake(scene, edited_recipe, views, refs['viewMeta'], zones,
                                 fusion=fusion, lock=args.get('lock_front_detail', False))
            elif name == 'regenerate_view':
                angle = args['angle']
                if not can_generate:
                    raise ValueError('此任务未启用 AI 视角补全')
                metadata = refs['viewMeta'].get(angle, {})
                if front is None or metadata.get('source') == 'real_photo' or metadata.get('provider') == 'user_supplied':
                    raise ValueError('视角重画需要正面参考，并须保留用户提供的图片')
                asset_stem = f'ref-{uuid4().hex}-{angle}'

                def save_source(photo):
                    return _write(task_id, f'{asset_stem}.source.png', encode_image(photo, 'PNG'), refine)

                data, url, meta = generate_reference(
                    front, diagnosis, angle, anchor=right_anchor(views, refs['viewMeta'], angle),
                    guidance=args['guidance'], recipe=refs.get('recipe'), prefer_hosted=multiview_transport(engine) == 'hosted',
                    save_source=save_source if engine == TURBO_ENGINE and angle in ('left', 'right') else None,
                )
                if not usable_reference(meta, texture=True):
                    return {'status': 'rolled_back', 'reason': '重画未通过视角一致性核验'}, None
                image_url = _write(task_id, f'{asset_stem}.png', data, refine)
                candidate_refs.update(multiviewUrls={**refs['multiviewUrls'], angle: image_url},
                                      viewMeta={**refs['viewMeta'], angle: meta})
                candidate_views = {**views, angle: data}
                candidate_hosted = {key: value for key, value in hosted.items() if key != angle}
                if url:
                    candidate_hosted[angle] = url
                    pending_host = image_url, url
                region = {'front': 'belly', 'right': 'side_right', 'left': 'side_left',
                          'top': 'mouth_top', 'back': 'back'}[angle]
                candidate = bake(scene, edited_recipe, candidate_views, candidate_refs['viewMeta'], zones, angles=[angle])
            else:
                if not can_generate:
                    raise ValueError('此任务未启用 AI 视角补全')
                if front is None:
                    raise ValueError('重新出模需要正面参考图')
                try:
                    selected_engine = agent_engine(args['engine'], **quality_options)
                except RuntimeError as exc:
                    raise ValueError(str(exc)) from None

                def reserve_rerun(task):
                    if not _work_active(task, refine):
                        return False
                    if task.get('directorReruns'):
                        raise ValueError('该任务已执行过一次三维重跑')
                    task['directorReruns'] = 1

                if storage.mutate_reconstruction(task_id, reserve_rerun) is None:
                    raise TaskInactive()
                source_model = _generate(
                    task_id, best['id'], selected_engine, front, views if args['use_views'] else {},
                    refine=refine, diagnosis=diagnosis, texture_source=original,
                    hosted=hosted if args['use_views'] else {}, refs=dict(refs), **quality_options,
                )
                from .render_critic import render_reference_views

                inferred = {angle: data for angle, data in render_reference_views(geometry_parts(source_model)).items()
                            if refs['viewMeta'].get(angle, {}).get('source') != 'real_photo'}
                if not inferred:
                    raise ValueError('所有可回贴视角已有实拍参考')
                candidate = bake(scene, edited_recipe, {**views, **inferred}, refs['viewMeta'], zones, angles=inferred)
            fix = {'foot': 'seams', 'neck_shoulder': 'seams', 'ear_left': 'seams', 'ear_right': 'seams',
                   'mouth_top': 'seams', 'belly': 'front_detail'}.get(region, 'side_back')

        source, label = source_for(region)
        if name == 'repair_part' and vision_agent.REGIONS[region][0] != 'front':
            region, source, label = 'neck_shoulder', photograph, 'ORIGINAL'
        old_parts, new_parts = geometry_parts(scene), geometry_parts(candidate)
        if name == 'separate_rings':
            rows = [render_ab_triplet(old_parts, new_parts, region, source, gray_mode=True, source_label=label),
                    render_ab_triplet(old_parts, new_parts, region, source, gray_mode=True,
                                      bbox=(0., max(0., args['bbox'][1] - .19), 1., min(1., args['bbox'][3] + .10)),
                                      source_label=label),
                    render_ab_triplet(old_parts, new_parts, 'neck_shoulder', photograph, gray_mode=True,
                                      bbox=(0., .14, 1., .65), source_label='FRONT PHOTO')]
            triplet = _stack_images(rows)
        elif name == 'repair_part' and engine == TURBO_ENGINE and args['part_type'] == 'pair_ears':
            rows = []
            for zone in sorted(repaired_zones, key=lambda zone: zone['side']):
                angle = 'left' if zone['side'] < 0 else 'right'
                rows.append(render_ab_triplet(old_parts, new_parts, 'ear_' + angle,
                                              photograph, gray_mode=True, bbox=zone['bbox'],
                                              source_label='ORIGINAL ' + angle.upper()))
                side_image, side_label = source_for('side_' + angle)
                if side_image is not None and angle in part_views:
                    _, top, _, bottom = zone['bbox']
                    rows.append(render_ab_triplet(old_parts, new_parts, 'side_' + angle,
                                                  side_image, gray_mode=True, bbox=(.31, top, .69, bottom),
                                                  source_label=side_label + ' ' + angle.upper()))
            triplet = _stack_images(rows)
        else:
            triplet = render_ab_triplet(old_parts, new_parts, region, source,
                                        gray_mode=stage == 'bone', bbox=bbox, source_label=label)
            if region == 'mouth_top' and photograph is not None:
                rim = render_ab_triplet(old_parts, new_parts, 'neck_shoulder', photograph, gray_mode=stage == 'bone',
                                        bbox=(.1, 0, .9, .23), source_label='FRONT PHOTO')
                triplet = _stack_images([rim, triplet])
        if name == 'edit_geometry' and args['action'] in ('open_mouth', 'deepen_cavity', 'thin_rim'):
            from .render_critic import mouth_sections
            triplet = _stack_images([triplet, mouth_sections(assessed[3], welded_geometry(new_parts))])
        data = encode_image(triplet, 'PNG')
        triplet_url = _write(task_id, f'triplet-{uuid4().hex}.png', data, refine)
        result = {'tripletUrl': triplet_url, 'imageUrl': triplet_url, 'retainedVersion': best['id']}
        if name == 'separate_rings':
            result['ringFit'] = fit
        if part_iou is not None:
            result['partIoU'] = round(part_iou, 3)
            result['partMethods'] = {('left' if zone['side'] < 0 else 'right'): zone['shapeSource']
                                     for zone in repaired_zones if zone.get('shapeSource')}
            guidance = {('left' if zone['side'] < 0 else 'right'): zone['cropGuidance']
                        for zone in repaired_zones if zone.get('cropGuidance')}
            if guidance:
                result['cropGuidance'] = guidance
        version = _new_version(task_id, refine)
        if stage == 'skin' and not _same_locked_geometry(scene, candidate):
            return {**result, 'status': 'rejected', 'reason': '审皮候选改变了锁定网格'}, data
        checked = assessment_for(candidate, version)
        try:
            repaired_sides = ({zone['side'] for zone in repaired_zones}
                              if name == 'repair_part' and engine == TURBO_ENGINE else None)
            action = args.get('action') if name == 'edit_geometry' and not refine else None
            if action == 'adjust_depth':
                _check_depth(assessed, checked, diagnosis)
            _guard_geometry(assessed, checked, surface, require_photo_holes=stage == 'bone',
                            repaired_sides=repaired_sides, recipe=plan,
                            require_improvement=action in ('round_shoulder', 'symmetry', 'trim_foot'))
        except ValueError as exc:
            return {**result, 'status': 'rejected', 'reason': str(exc)}, data
        if checked[0]['critical'] and not assessed[0]['critical']:
            return {**result, 'status': 'rolled_back', 'reason': '候选版本出现新的严重缺陷'}, data
        goal = args['observation']
        if name == 'separate_rings':
            goal += ('。第一排看整器，第二排看侧面环条，第三排看正面双耳。优先对照实拍，逐项判断环条宽度占外径的比例、'
                     '内孔大小、下垂高度、倾角和耳根形状。请说明粗细是否相符。若明显变细、变粗、位置偏移或肩部出现'
                     '切痕，返回 improved=false。分件成功本身不足以证明实物还原准确。')
        if name == 'edit_geometry' and args['action'] in ('open_mouth', 'deepen_cavity', 'thin_rim'):
            metrics = checked[0]['measurements']
            goal += (f'。最后一排是同一中轴剖切的改前、改后真实网格线。改后口部检测为 {metrics["mouthState"]}，'
                     f'腔深与口径比 {metrics["cavityDepthRatio"]}。依据剖面判断开口和深度，'
                     '俯视图有方向光，不能只按明暗判断是否封口。没有实拍的内壁深度只作推断。')
        improved, review_reason = vision_agent.compare_versions(None, None, goal, triplet=data, stage=stage)
        if not improved:
            return {**result, 'status': 'rolled_back', 'reason': review_reason or '候选版本未通过改善复核'}, data
        if review_reason:
            result['reason'] = review_reason

        candidate_refs['recipe'] = {**(refs.get('recipe') or {}), 'textureRecipe': asdict(edited_recipe)}
        if candidate_zones:
            candidate_refs['repairedParts'] = candidate_zones
        record = save_candidate(version, candidate, checked, candidate_refs, started, 'directed')
        if pending_host:
            def retain_asset(task):
                if not _work_active(task, refine):
                    return False
                task.setdefault('_hostedAssets', {})[pending_host[0]] = pending_host[1]

            if storage.mutate_reconstruction(task_id, retain_asset) is None:
                raise TaskInactive()
        scene, best, assessed, refs = candidate, record, checked, candidate_refs
        views, hosted, zones = candidate_views, candidate_hosted, candidate_zones
        asset = _director_assets(task_id, best, original, views, refs['viewMeta'])
        keep(version)
        result.pop('retainedVersion')
        return {**result, 'status': 'accepted', 'version': version, 'modelChanged': True,
                'improvedChecklistItem': fix}, data

    base_id = best['id']
    if refine:
        from .render_critic import render_gray_6view

        gray = render_gray_6view(geometry_parts(scene))
        asset = _director_grid(gray, original, views, refs['viewMeta'])
    else:
        asset = _director_assets(task_id, best, original, views, refs['viewMeta'])
    keep(base_id)
    if not vision_agent.run_agent_loop(observation, execute, trace, stage='bone', max_steps=max_steps,
                                      instruction=instruction) or bone_only:
        return best, assessed

    stage = 'skin'
    if not refine or best['id'] != base_id:
        started = time.monotonic()
        recipe = texture_recipe()
        if views:
            recipe = TextureRecipe.patched({'side_wrap_mode': 'multiview'}, recipe)
        textured = bake(scene, recipe, views, refs['viewMeta'], zones)
        if not _same_locked_geometry(scene, textured):
            raise ValueError('初始贴图改变了锁定网格')
        version = _new_version(task_id, refine)
        checked = _critique(task_id, version, textured, surface, diagnosis, engine, original, refine,
                            use_vision=True, views=views, metadata=refs['viewMeta'])
        candidate_refs = {**refs, 'engine': engine, 'stage': 'skin',
                          'recipe': {**(refs.get('recipe') or {}), 'textureRecipe': asdict(recipe)}}
        if zones:
            candidate_refs['repairedParts'] = zones
        best = save_candidate(version, textured, checked, candidate_refs, started, 'skin-initial')
        scene, assessed, refs = textured, checked, candidate_refs
    asset = _director_assets(task_id, best, original, views, refs['viewMeta'])
    states.clear()
    keep(best['id'])
    vision_agent.run_agent_loop(observation, execute, trace, stage='skin', max_steps=max_steps, instruction=instruction)
    return best, assessed


def run_directed_refinement(task_id, instruction, base_version, operation_id):
    started = time.monotonic()
    try:
        with _workers:
            task = storage.reconstruction(task_id)
            if not _work_active(task, operation_id):
                return
            base = next(record for record in task['versions'] if record['id'] == base_version)
            scene = trimesh.load_scene(artifact_dir(task_id) / f'{base_version}.glb', process=False)
            original_path = Path(config.OUTPUT_DIR, f'{task_id}.jpg')
            original = _decode(original_path.read_bytes(), max_size=2560) if original_path.is_file() else None
            evidence_file = artifact_dir(task_id) / 'evidence.png'
            surface = _surface(open_reference(evidence_file.read_bytes())) if evidence_file.is_file() else None
            views, hosted = _read_references(task_id, task if base_version == task['currentVersion'] else base)
            # Read the accepted version's geometry without replacing its historical rendering.
            from .render_critic import evaluate_geometry

            diagnosis = task['diagnosis']
            mesh, evidence, _, _, _ = evaluate_geometry(scene, surface, diagnosis, task['resolvedEngine'])
            assessed = (base['assessment'], base['quality'], base['renderUrl'], mesh, evidence)
            best, checked = _direct(task_id, scene, base, assessed, diagnosis, surface, original, views, hosted,
                                    max_steps=3, refine=operation_id, instruction=instruction)
            latest = storage.reconstruction(task_id)
            if best['id'] == base_version:
                reference_changes = ({'viewMeta': best['viewMeta'], 'multiviewUrls': best['multiviewUrls']}
                                     if latest['currentVersion'] == base_version else {})
                _change(task_id, operation_id, refinement={'status': 'success', 'stage': '精修检查完成，保留原版本',
                                                          'progress': 100, 'version': base_version},
                        **reference_changes)
                return
            _publish_current(task_id, best, checked, latest, diagnosis, (time.monotonic() - started) * 1000,
                             operation_id)
    except TaskInactive:
        pass
    except Exception as exc:
        _fail(task_id, exc, refine=operation_id)


def run_import(task_id, original, path, name):
    from .external_model import import_external_scene

    started = time.monotonic()
    try:
        with _workers:
            if not _work_active(storage.reconstruction(task_id), False):
                return
            _trace(task_id, 'import', '外部模型导入', 8, '正在读入 GLB 并检查内嵌材质', version='v1')
            scene, stats = import_external_scene(path, lambda stage, progress: _change(task_id, stage=stage, progress=progress))
            task = storage.reconstruction(task_id)
            diagnosis = diagnose(original, use_vision=False)
            diagnosis.update(type=name, category='瓷器', summary='外部 GLB 导入，依据模型几何进行本地质检。')
            if task.get('shapePrior') == 'flat':
                diagnosis.update(flatProfile=True, axisSymmetric=False, depthRatio=.38)
            refs = dict(purifiedImageUrl=None, multiviewUrls={}, editedFront=False, reflectionCut=None)
            original_image = None
            evidence = None
            if original is not None:
                original_image = _decode(original)
                original_url = _write(task_id, 'diagnosed.jpg', original)
                _change(task_id, originalImageUrl=original_url)
                try:
                    front, method, _, warnings, cut = purify(original, diagnosis)
                except ValueError as exc:
                    _trace(task_id, 'purify', '领域净化', 75, '配对照片仅保留供查看', warnings=[str(exc)])
                else:
                    asset = encode_image(front, 'PNG')
                    purified = _write(task_id, 'v1.purified.png', asset)
                    _write(task_id, 'evidence.png', asset)
                    evidence = _surface(front)
                    refs.update(purifiedImageUrl=purified, purificationMethod=method, reflectionCut=cut)
                    _trace(task_id, 'purify', '领域净化', 75, f'{method} · 配对照片作为几何参考',
                           version='v1', imageUrl=purified, warnings=warnings, reflectionCut=cut)
            _change(task_id, diagnosis=diagnosis)
            if stats['optimized']:
                from .external_model import optimize_browse_textures

                optimize_browse_textures(scene)
            _trace(task_id, 'import', '外部模型导入', 78, '已归一化坐标并整理网格与贴图', version='v1')
            assessed = _critique(task_id, 'v1', scene, evidence, diagnosis, 'external-glb', original_image, False,
                                 use_vision=False, geometry_note='外部 GLB 的本地几何与材质质检')
            record = _publish_version(task_id, 'v1', None, 'imported', scene, assessed, refs, started)
            stats.update(browseBytes=(artifact_dir(task_id) / 'v1.glb').stat().st_size,
                         browseFaces=len(assessed[3].faces), browseWatertight=bool(assessed[3].is_watertight))
            _change(task_id, importStats=stats)
            _publish_current(task_id, record, assessed, storage.reconstruction(task_id), diagnosis,
                             (time.monotonic() - started) * 1000)
    except TaskInactive:
        pass
    except Exception as exc:
        _fail(task_id, exc)
    finally:
        path.unlink(missing_ok=True)


def _fail(task_id, exc, refine=False):
    if not isinstance(exc, (ProviderError, ValueError)):
        logger.error('Porcelain-Agent3D task %s failed (%s)', task_id, type(exc).__name__)
    message = redact_secrets(exc)[:240] if isinstance(exc, (ProviderError, ValueError)) else '重建处理失败，请查看服务日志'
    try:
        if refine:
            _change(task_id, refine, refinement={'status': 'error', 'stage': '精修失败', 'error': message})
        else:
            _change(task_id, status='error', stage='失败', error=message)
    except TaskInactive:
        pass
