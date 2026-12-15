"""器见千年 API 与持久化重建任务。"""
import io
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field
from typing import Literal

from .providers import ProviderError, provider_status
from . import config, storage
from .comparison_routes import router as comparison_router
from .fingerprint_routes import router as fingerprint_router
from .morphology_routes import router as morphology_router
from .multiview_routes import router as multiview_router
from .platform_routes import current_user, inspect_image, require_user, router as platform_router
from .profile_routes import router as profile_router
from .profile_study import router as study_router
from .quality import quality_report
from .quality_routes import router as quality_router
from .uncertainty import (
    build_report, compute_coarse_shape, drop_degenerate_components, make_heatmap_mesh,
    normalize_mesh, orient_engine_mesh, reduce_faces, straighten_vessel, vertex_uncertainty,
)

app = FastAPI(title='器见千年 · 文物学习平台')
app.include_router(comparison_router)
app.include_router(fingerprint_router)
app.include_router(morphology_router)
app.include_router(multiview_router)
app.include_router(quality_router)
app.include_router(platform_router)
app.include_router(profile_router)
app.include_router(study_router)
(storage.DATA_DIR / 'images').mkdir(exist_ok=True)
app.mount('/media', StaticFiles(directory=storage.DATA_DIR / 'images'), name='media')
app.add_middleware(CORSMiddleware, allow_origins=[
                       'http://localhost:5173','http://127.0.0.1:5173',
                       'http://localhost','https://localhost','capacitor://localhost'],
                   allow_credentials=True, allow_methods=['*'], allow_headers=['*'])
_worker = threading.Semaphore(1)
_file_signing_key = secrets.token_bytes(32)
MODEL_LOADED = False


def _file_ticket(task_id, filename, expires):
    message = f'{task_id}/{filename}/{expires}'.encode()
    return hmac.new(_file_signing_key,message,hashlib.sha256).hexdigest()


def _valid_file_ticket(task_id, filename, ticket):
    try:
        expires_text,signature = ticket.split('.',1)
        expires = int(expires_text)
    except (AttributeError,ValueError):
        return False
    return expires >= int(time.time()) and hmac.compare_digest(
        signature,_file_ticket(task_id,filename,expires))


def _recognize_for_reconstruction(image_bytes):
    """Use cloud recognition when available without making it a rebuild prerequisite."""
    try:
        return inspect_image(image_bytes), None
    except ProviderError as exc:
        return {
            'category': '未知',
            'type': '上传器物',
            'features': [],
            'decorationFeatures': [],
            'note': '未进行云端器型识别；三维模型由本地重建引擎生成。',
            'model': 'local-fallback',
        }, str(exc)[:200]


def owned_task(task_id, user):
    task = storage.reconstruction(task_id)
    if not task or task['owner_id'] != user['id']: raise HTTPException(404,'任务不存在')
    return task


def update(task_id, **values):
    def mutate(task):
        if task['status'] == 'cancelled':
            return False
        task.update(values)
    if storage.mutate_reconstruction(task_id, mutate) is None:
        raise RuntimeError('任务已取消')


def _warm_explanations(porcelain_id, name, category, context):
    """重建完成后在后台把五个部位的讲解一次生成好，避免进讲解页后逐个部位等待。"""
    try:
        from .platform_routes import explain_parts_for_upload
        explain_parts_for_upload(porcelain_id, name, category, context)
    except Exception:
        pass


def _fingerprint_of(params):
    """重建时顺手算好形制指纹，检索直接用，不必再加载几十兆网格。"""
    from .fingerprint import fingerprint
    try:
        return fingerprint(params)
    except (ValueError, KeyError, TypeError):
        return None


def _run_task(task_id, image_bytes, engine=None, requested_mouth='auto'):
    global MODEL_LOADED
    started = time.time()
    try:
        with _worker:
            update(task_id,stage='器物识别',progress=8)
            recognition, recognition_warning = _recognize_for_reconstruction(image_bytes)
            recognition_update = dict(recognition=recognition,stage='加载三维模型',progress=20)
            if recognition_warning:
                recognition_update['recognitionWarning'] = recognition_warning
            update(task_id,**recognition_update)
            from .photo_surface import photo_surface, apply_photo_texture, export_photo_model
            from .reconstruction_engine import _auto_order, reconstruct
            requested_engine = (engine or os.environ.get('QJQN_RECONSTRUCTION_ENGINE', 'auto')).lower()
            resolved_lathe = requested_engine == 'lathe' or (requested_engine == 'auto' and (_auto_order() or ['lathe'])[0] == 'lathe')
            if resolved_lathe:
                import trimesh
                from .lathe_engine import reconstruct_lathe
                artifacts = reconstruct_lathe(
                    image_bytes,
                    lambda stage, value: update(task_id, stage=stage, progress=value),
                    mouth_choice=requested_mouth,
                )
                engine = 'lathe'
                full_mesh = artifacts.mesh
                flat_mesh = full_mesh.to_geometry() if isinstance(full_mesh, trimesh.Scene) else full_mesh
                geom_check = trimesh.Trimesh(vertices=flat_mesh.vertices, faces=flat_mesh.faces, process=True)
                geom_check.visual = flat_mesh.visual
                uncertainty = artifacts.evidence
                heatmap = make_heatmap_mesh(flat_mesh, uncertainty)
                report = {**build_report(geom_check, uncertainty, (time.time() - started) * 1000), 'perspective': artifacts.perspective}
                projection = artifacts.projection
                model_method = '旋转体几何车削 · 高光修补与内腔隔离'
                update(task_id, stage='写入完整三维模型', progress=90)
                export_photo_model(full_mesh, Path(config.OUTPUT_DIR) / f'{task_id}.glb')
                heatmap.export(str(Path(config.OUTPUT_DIR) / f'{task_id}.heatmap.glb'))
                update(task_id, stage='评估重建质量', progress=92)
                quality = quality_report(flat_mesh, mask=artifacts.silhouette,
                                         silhouette_width=artifacts.silhouette_width,
                                         uncertainty=uncertainty, engine=engine)
                update(task_id, stage='写入浏览模型', progress=96)
                export_photo_model(full_mesh, Path(config.OUTPUT_DIR) / f'{task_id}.preview.glb')
                update(task_id, stage='计算形态参数', progress=98)
                shape = artifacts.profile
                from .morphology import measure_profile
                params = measure_profile(shape)
                parts = [{'id': key, 'name': name, 'yMin': a * 30, 'yMax': b * 30, 'formDescription': '', 'history': '', 'knowledge': ''}
                         for key, name, a, b in [('foot', '器足', 0, .12), ('mouth', '器口', .92, 1), ('neck', '器颈', .75, .92), ('decoration', '纹饰区域', .45, .60), ('body', '器身', .12, .75)]]
                model_url = f'/files/{task_id}/mesh.glb?v=photo-{projection["version"]}'
                preview_url = f'/files/{task_id}/preview.glb?v=photo-{projection["version"]}'
                porcelain = dict(
                    id=task_id, name=recognition['type'], dynasty='unknown', dynastyName='年代未定', period='',
                    category=recognition['category'], summary=recognition['note'], description=recognition['note'], history='',
                    formFeatures=recognition['features'], decorationFeatures=recognition['decorationFeatures'], craftFeatures=[],
                    shape=shape, params=params, parts=parts, sources=[], modelMethod=model_method, textureProjection=projection,
                    imageUrl=f'/files/{task_id}/image.jpg', modelUrl=model_url, fingerprint=_fingerprint_of(params),
                    quality=quality,
                    glaze={'color': '#f5f2eb', 'roughness': .24, 'metalness': .02, 'clearcoat': .85, 'decoration': 'plain', 'bumpScale': .03},
                )
                update(task_id, status='success', stage='完成', progress=100, porcelain=porcelain, shape=shape, resolvedEngine=engine,
                       report={**report, 'elapsedMs': int((time.time() - started) * 1000)}, textureProjection=projection,
                       modelUrl=model_url, previewUrl=preview_url,
                       heatmapUrl=f'/files/{task_id}/heatmap.glb', note=model_method, quality=quality)
                if (os.environ.get('QJQN_WARM_EXPLAIN', 'true').lower() not in {'0', 'false', 'no', 'off'}
                        and recognition.get('model') != 'local-fallback'):
                    context = '；'.join(x for x in [
                        recognition.get('type'), recognition.get('category'),
                        *recognition.get('features', []), *recognition.get('decorationFeatures', []),
                        recognition.get('note') or '',
                    ] if x)
                    threading.Thread(target=_warm_explanations,
                                     args=(task_id, porcelain['name'], recognition.get('category'), context),
                                     daemon=True).start()
                return

            foreground = reflection_cut = None

            def prepare_hunyuan_image():
                from .image_purifier import _foreground, encode_image

                nonlocal foreground, reflection_cut
                update(task_id, stage='提取器物前景并检测倒影', progress=28)
                with Image.open(io.BytesIO(image_bytes)) as image:
                    image.thumbnail((1600, 1600))
                    foreground, _, _, reflection_cut = _foreground(
                        image, {}, require_intact_outline=False,
                    )
                return encode_image(foreground.crop(foreground.getbbox()), 'PNG')

            mesh, engine = reconstruct(
                image_bytes, lambda stage, value: update(task_id, stage=stage, progress=value),
                engine=engine, prepare_hunyuan_image=prepare_hunyuan_image,
            )
            MODEL_LOADED = True
            if engine == 'hunyuan':
                mesh = drop_degenerate_components(mesh)
                if mesh.is_watertight and mesh.volume < 0:
                    mesh.invert()
            mesh = normalize_mesh(straighten_vessel(orient_engine_mesh(mesh, engine)))
            update(task_id,stage='校正正面轮廓与纹饰',progress=79)
            surface = aligned = None
            if engine == 'hunyuan':
                from .front_surface import FrontSurface
                from .upload_surface import (
                    UPLOAD_SURFACE_VERSION, find_opening, fit_opening, polish_opening,
                    upload_exterior_atlas, upload_texture,
                )
                from .upload_topology import preview_preserves_openings, quick_handle_band, refine_upload_topology
                surface = FrontSurface(foreground, np.asarray(foreground.getchannel('A')) > 128)
                aligned = surface.align_mesh(mesh)
            if surface is not None:
                if aligned is not None:
                    mesh = aligned
                handle_band = quick_handle_band(surface)
                mesh, mouth, mouth_status, mouth_source, handle_openings = refine_upload_topology(
                    mesh, surface, requested_mouth, handle_band=handle_band,
                )
                if mouth is not None:
                    mesh = fit_opening(mesh, surface, mouth)
                    mouth = find_opening(mesh) or mouth
                    mesh, mouth = polish_opening(mesh, mouth)
                projection = {
                    **surface.projection, 'version': UPLOAD_SURFACE_VERSION,
                    'geometry': 'photo-aligned',
                    'method': '照片轮廓校正、正面纹饰投影与侧面纹样延续',
                    'mouth': mouth_status, 'mouthSource': mouth_source,
                    'handleOpenings': handle_openings,
                }
                if mouth is not None:
                    projection['method'] += '与器口独立贴图'
                if reflection_cut is not None:
                    projection['reflectionCut'] = reflection_cut
                with Image.open(io.BytesIO(image_bytes)) as original:
                    detail = surface.texture_from_original(original)
                exterior = upload_exterior_atlas(surface, handle_band=handle_band, detail_photo=detail)
                texture_mesh = lambda target: upload_texture(target, surface, mouth, exterior, handle_band=handle_band,
                                                            detail_photo=detail)
                model_method = 'Hunyuan3D 精细重建 · 照片轮廓校正'
            else:
                with Image.open(io.BytesIO(image_bytes)) as image:
                    _, atlas, projection = photo_surface(image)
                texture_mesh = lambda target: apply_photo_texture(target, atlas)
                model_method = f'{engine.upper()} 单图重建 + 前后镜像纹饰'
            # 生成轨原始输出常到五六十万面，手机转不动、GLB 也大；
            # 在拓扑保护下压到 12 万面，轮廓几乎不变，加载和显存都明显轻。
            if len(mesh.faces) > 120_000:
                update(task_id,stage='简化冗余网格',progress=80)
                reduced = reduce_faces(mesh)
                if surface is None or preview_preserves_openings(reduced, surface, handle_openings, mouth is not None):
                    mesh = reduced
            update(task_id,stage='生成可观测性热力图',progress=82)
            uncertainty = vertex_uncertainty(mesh)
            heatmap = make_heatmap_mesh(mesh,uncertainty)
            report=build_report(mesh,uncertainty,(time.time()-started)*1000)
            update(task_id,stage='写入完整三维模型',progress=90)
            full_mesh = texture_mesh(mesh.copy())
            export_photo_model(full_mesh,Path(config.OUTPUT_DIR)/f'{task_id}.glb')
            heatmap.export(str(Path(config.OUTPUT_DIR)/f'{task_id}.heatmap.glb'))
            update(task_id,stage='评估重建质量',progress=92)
            # 评分参照统一取照片前景掩膜；上传路径已有 surface，其余现算一次。
            quality_surface = surface
            if quality_surface is None:
                from .front_surface import FrontSurface as _QualitySurface
                with Image.open(io.BytesIO(image_bytes)) as image:
                    quality_surface = _QualitySurface(image)
            quality = quality_report(full_mesh, mask=quality_surface.mask,
                                     silhouette_width=quality_surface.width,
                                     uncertainty=uncertainty, engine=engine)
            update(task_id,stage='简化浏览网格',progress=93)
            low = mesh.simplify_quadric_decimation(face_count=18000) if len(mesh.faces) > 18000 else mesh.copy()
            if surface is not None and len(low.faces) < len(mesh.faces):
                if (mesh.is_watertight and (not low.is_watertight or low.euler_number != mesh.euler_number)
                        or not preview_preserves_openings(low, surface, handle_openings, mouth is not None)):
                    low = mesh.copy()
            update(task_id,stage='写入浏览模型',progress=96)
            export_photo_model(texture_mesh(low),Path(config.OUTPUT_DIR)/f'{task_id}.preview.glb')
            update(task_id,stage='计算形态参数',progress=98)
            shape = compute_coarse_shape(mesh)
            from .morphology import measure_profile
            params = measure_profile(shape)
            parts = [{'id':key,'name':name,'yMin':a*30,'yMax':b*30,'formDescription':'','history':'','knowledge':''}
                     for key,name,a,b in [('foot','器足',0,.12),('mouth','器口',.92,1),('neck','器颈',.75,.92),('decoration','纹饰区域',.45,.60),('body','器身',.12,.75)]]
            model_url = f'/files/{task_id}/mesh.glb?v=photo-{projection["version"]}'
            preview_url = f'/files/{task_id}/preview.glb?v=photo-{projection["version"]}'
            porcelain = dict(id=task_id,name=recognition['type'],dynasty='unknown',dynastyName='年代未定',period='',
                category=recognition['category'],summary=recognition['note'],description=recognition['note'],history='',
                formFeatures=recognition['features'],decorationFeatures=recognition['decorationFeatures'],craftFeatures=[],
                shape=shape,params=params,parts=parts,sources=[],modelMethod=model_method,textureProjection=projection,
                imageUrl=f'/files/{task_id}/image.jpg',modelUrl=model_url,fingerprint=_fingerprint_of(params),
                quality=quality,
                glaze={'color':'#ede5d3','roughness':.38,'metalness':.05,'clearcoat':.5,'decoration':'plain'})
            if engine == 'hunyuan':
                porcelain['glaze']['bumpScale'] = .10
            update(task_id,status='success',stage='完成',progress=100,porcelain=porcelain,shape=shape,resolvedEngine=engine,
                   report={**report,'elapsedMs':int((time.time()-started)*1000)},textureProjection=projection,
                   modelUrl=model_url,previewUrl=preview_url,
                   heatmapUrl=f'/files/{task_id}/heatmap.glb',note=model_method,quality=quality)
            # 识别成功时顺带把五个部位的讲解生成好：讲解页打开即可直接切换部位，不用逐个等。
            if (os.environ.get('QJQN_WARM_EXPLAIN', 'true').lower() not in {'0', 'false', 'no', 'off'}
                    and recognition.get('model') != 'local-fallback'):
                context = '；'.join(x for x in [
                    recognition.get('type'), recognition.get('category'),
                    *recognition.get('features', []), *recognition.get('decorationFeatures', []),
                    recognition.get('note') or '',
                ] if x)
                threading.Thread(target=_warm_explanations,
                                 args=(task_id, porcelain['name'], recognition.get('category'), context),
                                 daemon=True).start()
    except Exception as exc:
        task = storage.reconstruction(task_id)
        if task and task['status'] != 'cancelled': update(task_id,status='error',error=str(exc)[:600],stage='失败')


@app.on_event('startup')
def startup():
    storage.initialize()
    with storage.connect() as db:
        for row in db.execute('SELECT * FROM reconstructions').fetchall():
            task = json.loads(row['data'])
            if task['status']=='processing':
                task.update(status='error',stage='中断',error='服务重启中断了任务，请重新上传。')
                db.execute('UPDATE reconstructions SET data=? WHERE id=?',(json.dumps(task,ensure_ascii=False),row['id']))
            elif task.get('refinement', {}).get('status') == 'processing':
                task['refinement'] = dict(status='error', stage='精修中断', error='服务重启中断了本次精修。')
                db.execute('UPDATE reconstructions SET data=? WHERE id=?',(json.dumps(task,ensure_ascii=False),row['id']))
            elif task.get('viewOperation', {}).get('status') == 'processing':
                task['viewOperation'].update(status='error', error='服务重启中断了本次重画，可重新提交。')
                db.execute('UPDATE reconstructions SET data=? WHERE id=?',(json.dumps(task,ensure_ascii=False),row['id']))
    if os.environ.get('QJQN_PRELOAD_MODELS','true').lower() not in {'0','false','no','off'}:
        from .reconstruction_engine import start_preload
        start_preload()


@app.get('/health')
def health():
    from .image_gen import image_gen_status
    from .reconstruction_engine import CLOUD_ENGINES, TURBO_ENGINE, status

    engine_status = status()
    model = engine_status.get('hunyuanModel', {})
    installed = {item['name'] for item in engine_status['singleImageEngines'] if item['available']}
    vision, image = provider_status(), image_gen_status()
    return {'ok': True, 'modelLoaded': MODEL_LOADED or model.get('status') == 'ready',
            'device': model.get('device', 'cpu'), 'agentImageEditing': image['imageEditConfigured'],
            'visionOptionalForReconstruction': True, **engine_status, **vision, **image,
            'vlmModel': vision.get('visionModel'), 'cloud3dEngines': [key for key in CLOUD_ENGINES if key in installed],
            'capabilities': {'visionDirector': vision['visionConfigured'], 'imageGeneration': image['imageEditConfigured'],
                             TURBO_ENGINE: engine_status['hunyuanMvTurboInstalled'],
                             **{key: key in installed for key in (*CLOUD_ENGINES, 'hunyuan')}}}


async def _read_reconstruction_image(file, height):
    image_bytes = await file.read(12*1024*1024+1)
    if len(image_bytes)>12*1024*1024: raise HTTPException(413,'图片不能超过12MB')
    height_cm = None
    if height not in (None, ''):
        try:
            height_cm = float(height)
        except (TypeError, ValueError):
            raise HTTPException(422,'器物通高请填写数字（厘米）') from None
        if not 1 <= height_cm <= 500:
            raise HTTPException(422,'器物通高请在 1 到 500 厘米之间')
    try:
        image = Image.open(io.BytesIO(image_bytes))
        if image.width*image.height>25_000_000: raise HTTPException(413,'图片像素过大')
        image = ImageOps.exif_transpose(image).convert('RGB')
        image.thumbnail((2560, 2560), Image.Resampling.LANCZOS)
    except (UnidentifiedImageError,OSError,Image.DecompressionBombError): raise HTTPException(422,'无法读取图片') from None
    output = io.BytesIO()
    image.save(output, format='JPEG', quality=94, subsampling=0)
    return output.getvalue(), height_cm


def _start_reconstruction(image, user, values, worker, args):
    task_id = str(uuid.uuid4())
    task = dict(taskId=task_id, status='processing', stage='等待处理', progress=0, created=time.time(), **values)
    if not storage.reserve_reconstruction(task_id, task, user['id']):
        raise HTTPException(409, '已有重建或精修任务进行中')
    try:
        if image is not None:
            Path(config.OUTPUT_DIR, f'{task_id}.jpg').write_bytes(image)
        threading.Thread(target=worker, args=(task_id, image, *args), daemon=True).start()
    except (OSError, RuntimeError):
        storage.delete_reconstruction(task_id)
        Path(config.OUTPUT_DIR, f'{task_id}.jpg').unlink(missing_ok=True)
        raise HTTPException(500, '无法启动重建任务') from None
    return {'taskId':task_id,'status':'processing','engine':values['engine'], **({'mode': values['mode']} if 'mode' in values else {})}


def _start_agentic(image, user, engine, height, multiview, rounds, baseline=False, shape_prior='auto', reflection_cut=None,
                   side_image=None, depth_hint=None, depth_override=None, capture_risks=(), mouth='auto', review_views=False,
                   output_quality='standard', additional_photos=None):
    from .agent_pipeline import run_pipeline
    from .reconstruction_engine import AGENT_ENGINES, TURBO_ENGINE, agent_engine

    requested = engine.strip().lower() or 'auto'
    if requested not in {'auto', *AGENT_ENGINES}:
        raise HTTPException(422, '不支持的智能体重建引擎')
    if output_quality == 'high' and requested == 'tripo_cloud':
        raise HTTPException(422, '2K 百万面档目前只支持混元引擎')
    if requested == TURBO_ENGINE:
        from .image_purifier import image_edit_configured

        if output_quality == 'high':
            raise HTTPException(422, '混元 2mv Turbo 当前输出标准档白模')
        photos = [image, *([side_image] if side_image is not None else []), *(additional_photos or {}).values()]
        if len(set(photos)) != len(photos):
            raise HTTPException(422, '每个视角请上传不同的照片')
        if side_image is None and not (additional_photos or {}).keys() & {'left', 'back'} and not (multiview and image_edit_configured()):
            raise HTTPException(422, '混元 2mv Turbo 至少需要正面和一张侧面或背面参考图')
    try:
        has_angles = side_image is not None or bool((additional_photos or {}).keys() & {'left', 'back'})
        resolved = agent_engine(requested, high_quality=output_quality == 'high', multiview=has_angles)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from None
    return _start_reconstruction(image, user, dict(
        mode='cloud-direct' if baseline else 'agentic', engine=requested, resolvedEngine=resolved,
        enableMultiview=multiview, aiMultiview=multiview, reviewViewsBefore3d=review_views and multiview, maxRefineRounds=rounds, inputHeightCm=height, shapePrior=shape_prior,
        reflectionCutOverride=reflection_cut,
        depthWidthRatioHint=depth_hint, depthWidthRatioOverride=depth_override, captureRisks=capture_risks,
        mouthMode=mouth, outputQuality=output_quality,
        agentTrace=[], toolTrace=[], versions=[],
        originalImageUrl=None, purifiedImageUrl=None, multiviewUrls={},
    ), run_pipeline, (baseline, side_image, additional_photos))


@app.post('/api/reconstruct/agentic', status_code=202)
async def reconstruct_agentic(
    file: UploadFile=File(...), engine: str=Form('auto'),
    enableMultiview: bool=Form(False), aiMultiview: bool | None=Form(None),
    reviewViewsBefore3d: bool=Form(False), maxRefineRounds: int=Form(4, ge=0, le=4),
    shapePrior: Literal['auto', 'flat']=Form('auto'),
    mouth: Literal['auto', 'open', 'covered']=Form('auto'),
    outputQuality: Literal['standard', 'high']=Form('standard'),
    reflectionCut: float | None=Form(None, ge=.62, le=.97),
    side_image: UploadFile | None=File(None),
    right_image: UploadFile | None=File(None),
    left_image: UploadFile | None=File(None),
    back_image: UploadFile | None=File(None),
    top_image: UploadFile | None=File(None),
    depth_width_ratio_hint: float | None=Form(None, ge=.22, le=1.15),
    depth_width_ratio_override: float | None=Form(None, ge=.22, le=1.15),
    capture_risks: str=Form('', max_length=150),
    height: str=Form(None), user=Depends(require_user),
):
    image, height_cm = await _read_reconstruction_image(file, height)
    right = right_image if right_image is not None else side_image
    side = (await _read_reconstruction_image(right, None))[0] if right is not None else None
    additional_photos = {angle: (await _read_reconstruction_image(photo, None))[0]
                         for angle, photo in (('left', left_image), ('back', back_image), ('top', top_image))
                         if photo is not None}
    if side is None and (depth_width_ratio_hint is not None or depth_width_ratio_override is not None):
        raise HTTPException(422, '厚宽比需配对实际侧面照片')
    from .reconstruction_engine import TURBO_ENGINE

    multiview = (enableMultiview and engine.strip().lower() != TURBO_ENGINE) if aiMultiview is None else aiMultiview
    return _start_agentic(image, user, engine, height_cm, multiview, maxRefineRounds, review_views=reviewViewsBefore3d,
                          shape_prior=shapePrior, reflection_cut=reflectionCut, side_image=side,
                          depth_hint=depth_width_ratio_hint, depth_override=depth_width_ratio_override,
                          capture_risks=capture_risks.split(','), mouth=mouth, output_quality=outputQuality,
                          additional_photos=additional_photos)


@app.post('/api/reconstruct/import', status_code=202)
async def import_reconstruction(model: UploadFile=File(...), photo: UploadFile | None=File(None),
                                shapePrior: Literal['auto', 'flat']=Form('auto'), user=Depends(require_user)):
    from .agent_pipeline import run_import
    from .external_model import MAX_UPLOAD_BYTES

    filename = (model.filename or '').replace('\\', '/').rsplit('/', 1)[-1]
    if not filename.lower().endswith('.glb'):
        raise HTTPException(422, '请选择 .glb 文件')
    if model.size is not None and model.size > MAX_UPLOAD_BYTES:
        raise HTTPException(413, 'GLB 文件不能超过 160 MiB')
    image = (await _read_reconstruction_image(photo, None))[0] if photo is not None else None
    path = None
    submitted = False
    try:
        with tempfile.NamedTemporaryFile(dir=config.OUTPUT_DIR, suffix='.upload', delete=False) as target:
            path = Path(target.name)
            length = 0
            while chunk := await model.read(2 * 1024**2):
                if not length and not chunk.startswith(b'glTF'):
                    raise HTTPException(422, '文件内容不是 GLB')
                length += len(chunk)
                if length > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, 'GLB 文件不能超过 160 MiB')
                target.write(chunk)
        if length < 20:
            raise HTTPException(422, 'GLB 文件不完整')
        result = _start_reconstruction(image, user, dict(
            mode='agentic', engine='external-glb', resolvedEngine='external-glb', shapePrior=shapePrior,
            agentTrace=[], toolTrace=[], versions=[], originalImageUrl=None, purifiedImageUrl=None, multiviewUrls={},
        ), run_import, (path, filename[:-4].strip()[:90] or '导入器物'))
        submitted = True
        return result
    finally:
        if path is not None and not submitted:
            path.unlink(missing_ok=True)


@app.post('/api/reconstruct')
async def reconstruct(file: UploadFile=File(...),engine: str=Form(None),mouth: str=Form('auto'),height: str=Form(None),user=Depends(require_user)):
    from .reconstruction_engine import CLOUD_ENGINES, SINGLE_IMAGE_ENGINES
    image, height_cm = await _read_reconstruction_image(file, height)
    requested = (engine or '').strip().lower() or None
    if requested == 'front':
        requested = 'auto'
    if requested in CLOUD_ENGINES:
        return _start_agentic(image, user, requested, height_cm, False, 0, baseline=True, mouth=mouth)
    if requested and requested not in {'auto',*SINGLE_IMAGE_ENGINES}:
        raise HTTPException(400,'不支持的引擎：'+requested+'，可选 auto、'+'、'.join(SINGLE_IMAGE_ENGINES))
    if mouth not in {'auto', 'open', 'covered'}:
        raise HTTPException(422,'器口状态请选择自动判断、敞口或有盖／封闭')
    return _start_reconstruction(image, user, {'engine': requested or 'auto'}, _run_task, (requested, mouth))


@app.get('/api/task/{task_id}')
def task_status(task_id: str,user=Depends(require_user)):
    task = owned_task(task_id,user)
    result = {key:task.get(key) for key in ('taskId','status','stage','progress','error')}
    for key in ('mode', 'resolvedEngine', 'outputQuality', 'agentTrace', 'diagnosis', 'originalImageUrl', 'purifiedImageUrl',
                'multiviewUrls', 'viewMeta', 'recipe', 'shapeInputAngles', 'toolTrace', 'viewOperation',
                'versions', 'currentVersion', 'refinement', 'importStats'):
        if key in task:
            result[key] = task[key]
    return result


@app.delete('/api/task/{task_id}')
def cancel_task(task_id: str,user=Depends(require_user)):
    owned_task(task_id,user)
    def cancel(task):
        if task['status'] in {'processing', 'awaiting_review'}:
            task.update(status='cancelled', stage='已取消')
            task.pop('viewOperation', None)
        elif task.get('refinement', {}).get('status') == 'processing':
            task['refinement'] = dict(status='cancelled', stage='精修已取消')
    storage.mutate_reconstruction(task_id, cancel)
    return {'ok':True}


class RegenerateViewRequest(BaseModel):
    angle: Literal['right', 'back', 'left', 'top']
    guidance: str = Field(default='', max_length=400)


@app.post('/api/models/{task_id}/regenerate-view', status_code=202)
def regenerate_view(task_id: str, body: RegenerateViewRequest, user=Depends(require_user)):
    from .agent_pipeline import run_view_regeneration
    from .image_purifier import image_edit_configured

    owned_task(task_id, user)
    if not image_edit_configured():
        raise HTTPException(503, '多视角生图服务未配置')
    operation = uuid.uuid4().hex

    def reserve(data):
        if data['status'] not in {'awaiting_review', 'success'} or not data.get('purifiedImageUrl'):
            raise HTTPException(409, '当前任务无法重画参考图')
        if data.get('viewOperation', {}).get('status') == 'processing' or data.get('refinement', {}).get('status') == 'processing':
            raise HTTPException(409, '当前任务已有操作进行中')
        meta = data.get('viewMeta', {}).get(body.angle, {})
        if meta.get('source') == 'real_photo' or meta.get('provider') == 'user_supplied':
            raise HTTPException(409, '用户上传的照片或参考图不能重画')
        if (data.get('recipe') or {}).get('condition') == 'damaged':
            raise HTTPException(409, '需保留实物残损，请用实拍替代生成参考图')
        data['viewOperation'] = {'id': operation, 'status': 'processing', 'angle': body.angle}

    data = storage.mutate_reconstruction(task_id, reserve)
    if data is None:
        raise HTTPException(404, '任务不存在')
    threading.Thread(target=run_view_regeneration, args=(task_id, body.angle, body.guidance, operation), daemon=True).start()
    return {'taskId': task_id, 'status': data['status'], 'viewOperation': data['viewOperation']}


@app.post('/api/models/{task_id}/confirm-views', status_code=202)
def confirm_views(task_id: str, user=Depends(require_user)):
    from .agent_pipeline import run_pipeline

    owned_task(task_id, user)

    def confirm(data):
        if data['status'] != 'awaiting_review' or data.get('viewOperation', {}).get('status') == 'processing':
            raise HTTPException(409, '当前任务无法确认多视角参考图')
        data.update(status='processing', stage='已确认参考图，等待三维生成')

    original = Path(config.OUTPUT_DIR, f'{task_id}.jpg')
    if not original.is_file():
        raise HTTPException(409, '正面原照不可用')
    image = original.read_bytes()
    if storage.mutate_reconstruction(task_id, confirm) is None:
        raise HTTPException(404, '任务不存在')
    threading.Thread(target=run_pipeline, args=(task_id, image), kwargs={'resume': True}, daemon=True).start()
    return {'taskId': task_id, 'status': 'processing'}


class RefineRequest(BaseModel):
    instruction: str = Field(min_length=2, max_length=400)
    mode: Literal['auto', 'fast', 'deep'] = 'auto'
    baseVersion: str | None = Field(default=None, pattern=r'^v[1-9][0-9]{0,2}$')
    visualReview: bool = False


@app.post('/api/models/{task_id}/refine', status_code=202)
def refine_model(task_id: str, body: RefineRequest, user=Depends(require_user)):
    from .agent_pipeline import artifacts_lock
    from .vision_agent import run_refinement_loop

    task = owned_task(task_id, user)
    if task.get('mode') != 'agentic' or task['status'] != 'success':
        raise HTTPException(409, '请选择已完成的智能体重建模型')
    instruction = body.instruction.strip()
    if len(instruction) < 2:
        raise HTTPException(422, '请描述要精修的部位')
    if not provider_status()['visionConfigured']:
        raise HTTPException(503, '自然语言精修需要配置 VLM 视觉导演')

    operation_id = uuid.uuid4().hex

    def reserve(data):
        if data.get('refinement', {}).get('status') == 'processing' or data.get('viewOperation', {}).get('status') == 'processing':
            raise HTTPException(409, '该模型已有操作进行中')
        source = body.baseVersion or data['currentVersion']
        if not any(version['id'] == source for version in data['versions']):
            raise HTTPException(404, '指定的模型版本不存在')
        sequence = data.get('versionSequence') or max(int(version['id'][1:]) for version in data['versions'])
        if len(data['versions']) >= 99 or sequence >= 999:
            raise HTTPException(409, '该任务已达到版本上限')
        data['refinement'] = dict(status='processing', stage='等待精修', progress=0, parentId=source,
                                  route='director', operationId=operation_id, version=f'v{sequence + 1}')

    with artifacts_lock:
        data = storage.mutate_reconstruction(task_id, reserve)
        if data is None:
            raise HTTPException(404, '任务不存在')
        threading.Thread(target=run_refinement_loop, args=(task_id, instruction, data['refinement']['parentId'], operation_id),
                         daemon=True).start()
    return {'taskId': task_id, 'status': data['status'], 'refinement': data['refinement']}


@app.delete('/api/models/{task_id}')
def delete_task(task_id: str,user=Depends(require_user)):
    """彻底删除我的任务：上传图片、三维模型、浏览网格、热力图和数据库记录。"""
    from .agent_pipeline import artifacts_lock

    with artifacts_lock:
        return _delete_task(task_id, user)


def _delete_task(task_id, user):
    task = owned_task(task_id,user)
    if task['status'] in {'processing', 'awaiting_review'} or any(task.get(key, {}).get('status') == 'processing' for key in ('refinement', 'viewOperation')):
        raise HTTPException(409,'任务进行中，请先取消再删除')
    output_dir = Path(config.OUTPUT_DIR)
    # 精确文件名白名单，避免误删；只在产物目录内操作。
    file_names = [
        f'{task_id}.glb', f'{task_id}.preview.glb',
        f'{task_id}.heatmap.glb', f'{task_id}.jpg',
        f'.{task_id}.building.glb',
    ]
    removed_files = 0
    for name in file_names:
        target = output_dir / name
        if target.is_file():
            target.unlink()
            removed_files += 1
    image_dir = output_dir / f'{task_id}.images'
    if image_dir.is_dir():
        shutil.rmtree(image_dir)
    agent_dir = output_dir / f'{task_id}.agent'
    if agent_dir.is_dir():
        removed_files += sum(path.is_file() for path in agent_dir.iterdir())
        shutil.rmtree(agent_dir)
    storage.delete_reconstruction(task_id)
    return {'ok':True,'removedFiles':removed_files}


@app.get('/api/model/{task_id}')
def model(task_id: str, version: str | None = None, user=Depends(require_user)):
    task = owned_task(task_id,user)
    if task['status']!='success': raise HTTPException(409,task.get('error') or '模型尚未完成')
    if version is not None:
        from .agent_pipeline import select_model_version
        try:
            task = select_model_version(task, version)
        except FileNotFoundError:
            raise HTTPException(404, '模型版本文件不存在') from None
        if task is None:
            raise HTTPException(404, '模型版本不存在')
    return {k:v for k,v in task.items() if k != 'owner_id' and not k.startswith('_')}


@app.get('/api/models')
def models(mode: str | None = None, summary: bool = False, user=Depends(require_user)):
    with storage.connect() as db:
        rows = db.execute('SELECT r.*,s.task_id AS saved FROM reconstructions r LEFT JOIN saved_models s ON s.task_id=r.id AND s.user_id=? WHERE r.owner_id=? ORDER BY r.created DESC',(user['id'],user['id'])).fetchall()
    items = [{**{k: v for k, v in json.loads(row['data']).items() if not k.startswith('_')},
              'saved': bool(row['saved'])} for row in rows]
    if mode:
        items = [item for item in items if item.get('mode') == mode]
    if summary:
        return {'items': [
            {key: item.get(key) for key in ('taskId', 'created', 'status', 'currentVersion', 'saved')}
            | {'name': (item.get('porcelain') or {}).get('name', '上传器物')}
            for item in items
        ]}
    return {'items': items}


@app.post('/api/models/{task_id}/save')
def save_model(task_id: str,user=Depends(require_user)):
    task = owned_task(task_id,user)
    if task['status']!='success': raise HTTPException(409,'模型尚未完成')
    with storage.connect() as db: db.execute('INSERT OR IGNORE INTO saved_models VALUES(?,?,?)',(user['id'],task_id,time.time()))
    return {'ok':True}


@app.delete('/api/models/{task_id}/save')
def unsave_model(task_id: str,user=Depends(require_user)):
    owned_task(task_id,user)
    with storage.connect() as db: db.execute('DELETE FROM saved_models WHERE user_id=? AND task_id=?',(user['id'],task_id))
    return {'ok':True}


@app.get('/api/files/access')
def file_access(path: str,user=Depends(require_user)):
    """为原生 WebView 和普通浏览器签发短时、单文件访问地址。"""
    clean_path = urlparse(path).path
    match = re.fullmatch(
        r'/files/([0-9a-fA-F-]{36}|[0-9a-fA-F]{32})/([^/]+)', clean_path,
    )
    if not match: raise HTTPException(422,'文件地址无效')
    task_id,filename = match.groups()
    if filename not in _LEGACY_FILES and not _is_agent_asset(filename):
        raise HTTPException(422,'文件地址无效')
    owned_task(task_id,user)
    expires = int(time.time())+2*60*60
    ticket = f'{expires}.{_file_ticket(task_id,filename,expires)}'
    return {'url':f'/files/{task_id}/{filename}?ticket={ticket}'}


@app.get('/files/{task_id}/{filename}')
def model_file(task_id: str,filename: str,request: Request,ticket: str=''):
    user = current_user(request)
    if user:
        task = owned_task(task_id,user)
    elif _valid_file_ticket(task_id,filename,ticket):
        task = storage.reconstruction(task_id)
        if not task: raise HTTPException(404,'任务不存在')
    else:
        raise HTTPException(401,'请先登录')
    suffix = _LEGACY_FILES.get(filename)
    if suffix:
        path = Path(config.OUTPUT_DIR, f'{task_id}{suffix}')
        if filename != 'image.jpg' and task['status'] != 'success':
            raise HTTPException(404, '文件尚未生成')
    elif task.get('mode') in {'agentic', 'cloud-direct'} and _is_agent_asset(filename):
        path = Path(config.OUTPUT_DIR, f'{task_id}.agent', filename)
    else:
        raise HTTPException(404, '文件不存在')
    if not path.is_file():
        raise HTTPException(404, '文件尚未生成')
    mime = {'.jpg': 'image/jpeg', '.png': 'image/png', '.glb': 'model/gltf-binary'}[path.suffix]
    return FileResponse(path, media_type=mime, headers={'Cache-Control':'private, max-age=7200'})


_LEGACY_FILES = {'mesh.glb':'.glb', 'heatmap.glb':'.heatmap.glb', 'preview.glb':'.preview.glb', 'image.jpg':'.jpg'}
_FRONTEND_PAGES = {
    '', 'library', 'learning', 'auth', 'reconstruction', 'multiview', 'timeline', 'fingerprint',
    'ai-explain', 'shape-reconstruction', 'shape-space', 'shape-learning', 'shape-study',
}


def _is_agent_asset(filename):
    from .agent_pipeline import ASSET_NAME
    return filename != 'evidence.png' and ASSET_NAME.fullmatch(filename) is not None


@app.get('/{page:path}',include_in_schema=False)
def frontend(page:str):
    dist=Path(__file__).resolve().parents[2]/'dist'
    target=(dist/page).resolve()
    if not target.is_relative_to(dist.resolve()):raise HTTPException(404,'页面不存在')
    entry = dist / 'index.html'
    if target == entry or (not target.is_file() and page.split('/')[0] in _FRONTEND_PAGES):
        if entry.is_file():
            if os.getenv('QJQN_OFFLINE_DEMO') == '1':
                html = re.sub(r'<!--\s*QJQN_REMOTE_FONTS_START\s*-->.*?<!--\s*QJQN_REMOTE_FONTS_END\s*-->',
                              '', entry.read_text(encoding='utf-8'), flags=re.S)
                return HTMLResponse(html)
            return FileResponse(entry)
    if target.is_file():return FileResponse(target)
    raise HTTPException(404,'页面不存在')
