"""Public shape tools with local reconstruction and traceable catalogue data."""
from __future__ import annotations

import base64
import io
import json
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import Literal

import numpy as np
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field

from . import storage
from .platform_routes import current_user
from .profile_catalog import catalogue
from .profile_export import export_diagram
from .profile_geometry import image_from_bytes, normalize_pairs, profile_record, reconstruct_profile
from .providers import ProviderError, text_completion


router = APIRouter(prefix='/api/profiles', tags=['形制计算'])
MAX_PHOTO = 12 * 1024 * 1024
EXPERIMENTS = storage.DATA_DIR / 'profile_experiments.json'
READINGS = storage.DATA_DIR / 'qj_profile_readings.json'


class SearchShape(BaseModel):
    points: list[tuple[float, float]] = Field(min_length=4, max_length=512)


class CompareQuestion(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=2)
    question: str = Field(min_length=1, max_length=280)


class LessonAnswer(BaseModel):
    task: str = Field(max_length=80)
    choices: list[str] = Field(min_length=1, max_length=10)


def _export_unlit_glb(scene) -> bytes:
    """导出带 KHR_materials_unlit 的内存 GLB，供前端自动升级为瓷釉物理材质。"""
    import tempfile
    from pygltflib import GLTF2

    raw = scene.export(file_type='glb')
    with tempfile.NamedTemporaryFile(suffix='.glb', delete=False) as tmp:
        tmp.write(raw)
        tmp_path = Path(tmp.name)
    try:
        gltf = GLTF2().load_binary(str(tmp_path))
        for material in gltf.materials:
            material.extensions = {**(material.extensions or {}), 'KHR_materials_unlit': {}}
        gltf.extensionsUsed = list(dict.fromkeys([*(gltf.extensionsUsed or []), 'KHR_materials_unlit']))
        gltf.save_binary(str(tmp_path))
        return tmp_path.read_bytes()
    finally:
        tmp_path.unlink(missing_ok=True)


def _data_uri(data, mime):
    return f'data:{mime};base64,{base64.b64encode(data).decode("ascii")}'


def _read_photo(file):
    data = file.file.read(MAX_PHOTO + 1)
    if len(data) > MAX_PHOTO:
        raise HTTPException(413, '单张照片最大为 12 MB')
    try:
        return image_from_bytes(data)
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, str(exc) if isinstance(exc, ValueError) else '无法读取图片，请使用 JPEG、PNG 或 WebP') from None


def _photo_preview(image):
    output = io.BytesIO()
    if 'A' in image.getbands():
        background = Image.new('RGB', image.size, '#ede7da')
        background.paste(image, mask=image.getchannel('A'))
        image = background
    else:
        image = image.convert('RGB')
    image.thumbnail((500, 500))
    image.save(output, 'JPEG', quality=86)
    return _data_uri(output.getvalue(), 'image/jpeg')


@router.get('/catalog')
def list_profiles():
    collection = catalogue()
    return {'items': [collection.summary(key) for key in collection.records],
            'explainedVariance': collection.variance, 'metadata': collection.metadata}


@router.get('/evolution')
def evolution():
    return {'groups': catalogue().evolution()}


@router.get('/experiments')
def experiments():
    return json.loads(EXPERIMENTS.read_text(encoding='utf-8')) if EXPERIMENTS.is_file() else {'geometry': [], 'classification': []}


@router.post('/search')
def find_similar(query: SearchShape):
    try:
        profile = profile_record(normalize_pairs(query.points))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return catalogue().search(profile)


@router.post('/reconstruct')
def reconstruct(
    front: UploadFile = File(...), side: UploadFile | None = File(None),
    scale_kind: Literal['height', 'rim'] = Form('height'), scale_mm: float | None = Form(None, gt=1, le=5000),
    mouth: Literal['auto', 'covered', 'open'] = Form('auto'),
    rim: float | None = Form(None, ge=0, le=.45), foot: float | None = Form(None, ge=.55, le=1),
):
    started = time.perf_counter()
    front_image = _read_photo(front)
    side_image = _read_photo(side) if side is not None else None
    try:
        profile, model, evidence, outline = reconstruct_profile(
            front_image, side_image, height_mm=scale_mm if scale_kind == 'height' else None,
            rim_mm=scale_mm if scale_kind == 'rim' else None, mouth=mouth, rim=rim, foot=foot,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    profile['views'] = [{'role': 'front', 'name': Path(front.filename or '正面图').name, 'dataUrl': _photo_preview(front_image)}]
    if side is not None:
        profile['views'].append({'role': 'side', 'name': Path(side.filename or '侧面图').name, 'dataUrl': _photo_preview(side_image)})
    profile['correctedPreview'] = _photo_preview(outline.image)
    profile['elapsedMs'] = round((time.perf_counter() - started) * 1000)
    return {'profile': profile,
            'modelUrl': _data_uri(_export_unlit_glb(model), 'model/gltf-binary'),
            'evidenceUrl': _data_uri(evidence.export(file_type='glb'), 'model/gltf-binary'),
            'diagram': export_diagram(profile), 'search': catalogue().search(profile, top=3)}


@lru_cache(maxsize=1)
def _museum_readings():
    return json.loads(READINGS.read_text(encoding='utf-8'))


def _cited_answer(answer, source_count):
    retained = []
    for claim in re.split(r'[。！？\n]+', answer or ''):
        citations = re.findall(r'\[(\d+)\]', claim)
        statement = re.sub(r'\[\d+\]', '', claim)
        if citations and all(1 <= int(number) <= source_count for number in citations) and not re.search(r'\d|https?://', statement):
            retained.append(claim.strip())
    return '。'.join(retained) + '。' if retained else None


@router.post('/compare/explain')
def explain_comparison(query: CompareQuestion):
    collection = catalogue()
    if any(key not in collection.records for key in query.ids):
        raise HTTPException(404, '馆藏器物不存在')
    profiles = [collection.records[key] for key in query.ids]
    left = profiles[0][1]['measurements']
    right = profiles[1][1]['measurements'] if len(profiles) == 2 else None
    labels = {'heightBellyRatio': '高腹比', 'mouthBellyRatio': '口腹比', 'footBellyRatio': '足腹比', 'bellyPosition': '腹径位置'}
    facts = []
    for metric, label in labels.items():
        a, b = left[metric]['value'], right[metric]['value'] if right else None
        facts.append({'metric': label, 'left': a, 'right': b, 'delta': round(a - b, 4) if b is not None else None})
    citations = [{'kind': 'catalogue', 'name': item['name'], 'url': item.get('sourceUrl'), 'date': item.get('date'),
                  'institution': item.get('institution'), 'measurements': item.get('measurementsText')} for item, _ in profiles]
    citations.append({'kind': 'measurement', 'name': '本页照片外剖面计算', 'metrics': facts})
    seen = set(query.ids)
    for _, profile in profiles:
        for neighbor in collection.search(profile, top=2)['matches']:
            if neighbor['id'] in seen:
                continue
            seen.add(neighbor['id'])
            citations.append({'kind': 'neighbor', 'id': neighbor['id'], 'name': neighbor['name'],
                              'date': neighbor.get('date'), 'institution': neighbor.get('institution'),
                              'url': neighbor.get('sourceUrl'), 'metrics': neighbor['metrics']})
    for reading in _museum_readings():
        if any(item.get('category') in reading['categories'] and item.get('dynasty') in reading['dynasties']
               for item, _ in profiles):
            citations.append({'kind': 'reading', **reading})
    for index, citation in enumerate(citations, 1):
        citation['number'] = index
    context = json.dumps({'证据': citations}, ensure_ascii=False)
    try:
        answer = text_completion([
            {'role': 'system', 'content': '你是陶瓷形制教学助理。用中文回答，每句话末尾注明证据编号，例如 [1]。'
             '只使用所给材料。把照片数据称作形制估计，把相似器物称作比较样本。只用相对表述，不输出编号以外的阿拉伯数字。'
             '不要把历史阅读中关于其他器物的结论套到当前器物。历史和工艺原因需要独立来源，材料不足时写为待查证。'},
            {'role': 'user', 'content': f'{context}\n问题：{query.question}'},
        ], max_tokens=450)
    except ProviderError:
        answer = None
    return {'facts': facts, 'citations': citations, 'answer': _cited_answer(answer, len(citations))}


def _lesson_assignments():
    collection = catalogue()
    by_category = {}
    for key in collection.records:
        item = collection.summary(key)
        by_category.setdefault(item['category'], []).append(item)
    eligible = [(name, items) for name, items in by_category.items() if len(items) >= 4]
    if not eligible:
        return {}
    ranked = sorted(eligible, key=lambda group: (-len(group[1]), group[0]))
    category, group = next((item for item in ranked if item[0] in {'瓶', '梅瓶', '罐'}), ranked[0])
    order = sorted(group, key=lambda row: row['metrics']['heightBellyRatio'])
    sample = [order[round(index * (len(order) - 1) / 3)] for index in range(4)]
    arranged = [sample[2], sample[0], sample[3], sample[1]]
    left, right = sample[1], sample[2]
    features = {'heightBellyRatio': '高腹比', 'mouthBellyRatio': '口腹比', 'footBellyRatio': '足腹比', 'bellyPosition': '最大腹径位置'}
    compare_options, comparison_answer = [], []
    for key, label in features.items():
        a, b = left['metrics'][key], right['metrics'][key]
        if abs(a - b) < .015:
            continue
        compare_options.append({'value': key + '+', 'label': f'左件的{label}更大'})
        compare_options.append({'value': key + '-', 'label': f'右件的{label}更大'})
        comparison_answer.append(key + ('+' if a > b else '-'))
    shape = collection.records[sample[-1]['id']][1]['outerProfile']
    tasks = {
        'qj-outline-era': ({'type': 'era', 'title': '由剪影提出时代判断', 'prompt': '观察外轮廓并结合已学器形，选择这件样本的馆藏编目朝代。',
                            'shape': shape, 'options': [{'value': dynasty, 'label': dynasty} for dynasty in ('唐', '宋', '元', '明', '清')]},
                           [sample[-1]['dynasty']], '结果依据馆藏编目。相似轮廓可见于多个朝代。'),
        'qj-rank-ratios': ({'type': 'rank', 'title': '给四件同类器物排序', 'prompt': f'按高腹比从小到大点击这四件{category}。',
                            'ids': [row['id'] for row in arranged],
                            'options': [{'value': row['id'], 'label': row['name']} for row in arranged]},
                           [row['id'] for row in sample], '高腹比等于通高除以最大腹部宽度。'),
        'qj-compare-features': ({'type': 'compare', 'title': '对照剖面找出差异', 'prompt': '选择所有与双器剖面和形制数据一致的描述。',
                                 'ids': [left['id'], right['id']], 'options': compare_options},
                                comparison_answer, '判分依据馆藏剖面估计的比例差异。'),
    }
    return {key: ({'id': key, **task}, answer, note) for key, (task, answer, note) in tasks.items() if all(answer)}


@router.get('/lessons')
def lessons():
    return {'items': [task for task, _, _ in _lesson_assignments().values()]}


@router.post('/lessons/answer')
def grade_lesson(result: LessonAnswer, user=Depends(current_user)):
    record = _lesson_assignments().get(result.task)
    if not record:
        raise HTTPException(404, '学习任务不存在')
    task, expected, note = record
    correct = result.choices == expected if task['type'] == 'rank' else sorted(result.choices) == sorted(expected)
    if user:
        with storage.connect() as db:
            db.execute('INSERT INTO attempts(user_id,task_id,answer,correct,feedback,created) VALUES(?,?,?,?,?,?)',
                       (user['id'], result.task, json.dumps(result.choices, ensure_ascii=False), correct, note, time.time()))
    return {'correct': correct, 'expected': expected, 'note': note}


@router.get('/catalog/{artifact_id}')
def get_profile(artifact_id: str):
    collection = catalogue()
    if artifact_id not in collection.records:
        raise HTTPException(404, '馆藏器物不存在')
    item, profile = collection.records[artifact_id]
    return {'item': collection.summary(artifact_id), 'profile': profile,
            'diagram': export_diagram(profile, item['name']), 'search': collection.search(profile, top=3)}
