"""Test a single reconstruction policy on different photographed vessels."""
import argparse
import json
import os
import time
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

import trimesh

from app import agent_pipeline as pipeline, config, storage, vision_agent
from app.image_purifier import _decode, open_reference
from app.mouth_cavity import geometry_parts, welded_geometry
from app.providers import provider_status
from app.reconstruction_engine import TURBO_ENGINE, agent_engine
from app.structure import structure_state
from app.vision_diagnose import normalize_diagnosis, record_glaze_evidence


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def local_probe(folder, output, *, seed):
    """Regenerate locally with the stored observations. Never submit a review or generate photos."""
    from app import hunyuan_engine
    from app.hanging_rings import separate_rings
    from app.mouth_cavity import open_mouth

    started = time.monotonic()
    name = folder.name
    dest = output / 'fresh-local'
    dest.mkdir(exist_ok=True)
    _, observed = json.loads((output / name / 'plan.json').read_text(encoding='utf-8'))
    original = (folder / 'front.png').read_bytes()
    photos = {a: (folder / f'{a}.png').read_bytes() for a in vision_agent.ANGLES if (folder / f'{a}.png').is_file()}
    diagnosis = normalize_diagnosis(observed)
    recipe = asdict(vision_agent.normalize_plan(observed, diagnosis, photos))
    recipe['useAiMultiview'] = False
    diagnosis.update(type=recipe['vesselType'], mouthMode='auto', mouthObservation=recipe['mouthExpected'],
                     **{key: recipe[key] for key in ('category', 'condition', 'attachmentType', 'viewRoles',
                                                      'flatProfile', 'depthRatio', 'hasReflection', 'bottomCut')})

    def route(available):
        return agent_engine('auto', allow_cloud=False, multiview=bool(available), preferred=recipe['preferredEngine'])

    task = uuid4().hex
    data = dict(taskId=task, status='processing', mode='agentic', engine='auto',
                versions=[], toolTrace=[], progress=0, created=time.time())
    storage.save_reconstruction(task, data)
    front, views, _, refs = pipeline._references(task, 'v1', original, diagnosis, route(photos.keys() - {'top'}),
                                                False, side_photo=photos.pop('right', None), additional_photos=photos,
                                                task=data, recipe=recipe)
    meta = refs['viewMeta']
    engine = route(pipeline._shape_views(views, meta))
    photo, surface = _decode(original, max_size=2560), pipeline._surface(front)
    record_glaze_evidence(diagnosis, surface.glaze)
    pipeline._set_mouth_evidence(diagnosis, surface, views, meta,
                                 observed.get('mouthEvidenceView') if recipe['mouthExpected'] == 'open' else None)
    hunyuan_engine.torch.manual_seed(seed)
    scene = pipeline._generate(task, 'v1', engine, front, views, diagnosis=diagnosis, texture_source=photo, refs=refs,
                               defer_texture=True)
    scene.export(dest / f'{name}-fresh.glb')
    before = pipeline._critique(task, 'v1', scene, surface, diagnosis, engine, photo, False,
                                use_vision=False, gray_mode=True)
    mesh = before[3]
    state = structure_state(mesh, surface, recipe, views, meta, before[0]['measurements'],
                            pipeline._can_open_mouth(diagnosis, surface, views, meta), can_split=True)
    metrics = dict(sample=name, engine=engine, inputAngles=refs['shapeInputAngles'], faces=len(mesh.faces),
                   volume=mesh.is_volume, measurements=before[0]['measurements'], state=state, seed=seed,
                   seconds=round(time.monotonic() - started, 2))
    candidate = None
    try:
        if 'mouth_cavity' in state['geometryIssues']:
            candidate, mouth = open_mouth(scene, .55, diagnosis)
            metrics.update(opened=mouth.state, depth=mouth.depth_ratio)
        elif state['ringViews']:
            review = json.loads((output / name / 'review.json').read_text(encoding='utf-8'))
            for entry in reversed(review['trace']):
                if entry['tool'] != 'separate_rings' or entry['status'] != 'accepted':
                    continue
                angle = entry['args']['region'].removeprefix('side_')
                if angle in state['ringViews']:
                    candidate, metrics['rings'] = separate_rings(mesh, surface, views[angle], entry['args']['bbox'])
                    break
        if candidate is not None:
            after = pipeline._critique(task, 'v2', candidate, surface, diagnosis, engine, photo, False,
                                       use_vision=False, gray_mode=True)
            pipeline._guard_geometry(before, after, surface, recipe=recipe)
            candidate.export(dest / f'{name}-probe.glb')
            metrics['after'] = after[0]['measurements']
    except (ValueError, RuntimeError) as exc:
        metrics['blocked'] = str(exc)
    save(dest / f'{name}.json', metrics)
    print(name, json.dumps(metrics, ensure_ascii=False), flush=True)


def audit_retained(dest):
    """Recheck a saved model after a truncated response, without repeating edits."""
    review = json.loads((dest / 'review.json').read_text(encoding='utf-8'))
    task = review['taskId']
    record = next(v for v in storage.reconstruction(task)['versions'] if v['id'] == review['version'])
    recipe = record['recipe']
    front = pipeline._load_reference(task, record['purifiedImageUrl'])
    views, _ = pipeline._read_references(task, record)
    meta = record['viewMeta']
    surface = pipeline._surface(open_reference(front))
    mesh = welded_geometry(geometry_parts(trimesh.load_scene(pipeline.artifact_dir(task) / f"{record['id']}.glb",
                                                             process=False)))
    state = structure_state(mesh, surface, recipe, views, meta, review['after'],
                            recipe.get('mouthExpected') == 'open', can_split=True)
    state.update(version=record['id'], recipe=recipe, assessment={k: record['assessment'][k]
                                                               for k in ('score', 'defects', 'measurements')})
    grid = pipeline._director_assets(task, record, _decode(front, max_size=2560), views, meta)
    result = vision_agent.review_snapshot('bone', state, [grid])
    save(dest / 'snapshot-review.json', dict(taskId=task, version=record['id'], **result))
    print(dest.name, result, flush=True)


def replay(folder, output, *, plan_only, reuse_plan):
    front_png = (folder / 'front.png').read_bytes()
    views = {a: (folder / f'{a}.png').read_bytes() for a in vision_agent.ANGLES if (folder / f'{a}.png').is_file()}
    engine, mesh = (TURBO_ENGINE, 'turbo.glb') if (folder / 'turbo.glb').is_file() else ('hunyuan', 'mini.glb')
    dest = output / folder.name
    dest.mkdir(exist_ok=True)
    plan_path = dest / 'plan.json'
    if reuse_plan:
        _, observed = json.loads(plan_path.read_text(encoding='utf-8'))
        recipe = asdict(vision_agent.normalize_plan(observed, normalize_diagnosis({}), views))
        save(plan_path, [recipe, observed])
    else:
        plan, observed = vision_agent.plan_reconstruction(
            front_png, additional_photos=views, available_engines=['hunyuan', TURBO_ENGINE], strict=True)
        if not observed:
            raise RuntimeError('视觉模型没有提交配方，请核对连接和接口返回')
        recipe = asdict(plan)
        save(plan_path, [recipe, observed])
    print(folder.name, json.dumps(recipe, ensure_ascii=False), flush=True)
    if plan_only:
        return
    diagnosis = normalize_diagnosis(observed)
    diagnosis.update(type=recipe['vesselType'], category=recipe['category'], mouthObservation=recipe['mouthExpected'],
                     mouthMode='auto', condition=recipe['condition'], attachmentType=recipe['attachmentType'])
    surface = pipeline._surface(open_reference(front_png))
    photo = _decode(front_png, max_size=2560)
    meta = {a: dict(source='real_photo', role=recipe['viewRoles'].get(a, 'shape_texture')) for a in views}
    record_glaze_evidence(diagnosis, surface.glaze)
    pipeline._set_mouth_evidence(diagnosis, surface, views, meta,
                                 observed.get('mouthEvidenceView') if recipe['mouthExpected'] == 'open' else None)
    task = uuid4().hex
    storage.save_reconstruction(task, dict(taskId=task, status='processing', engine=engine, resolvedEngine=engine,
                                          mode='agentic', versions=[], toolTrace=[], enableMultiview=False,
                                          aiMultiview=False, progress=0, created=time.time()))
    refs = dict(engine=engine, recipe=recipe, viewMeta=meta, purifiedImageUrl=pipeline._write(task, 'v1.purified.png', front_png),
                multiviewUrls={a: pipeline._write(task, f'v1.{a}.png', data) for a, data in views.items()})
    scene = trimesh.load_scene(folder / mesh, process=False)
    started = time.monotonic()
    assessed = pipeline._critique(task, 'v1', scene, surface, diagnosis, engine, photo, False,
                                  use_vision=False, gray_mode=True)
    first = pipeline._publish_version(task, 'v1', None, 'initial', scene, assessed, refs, started)
    best, checked = pipeline._direct(task, scene, first, assessed, diagnosis, surface, photo, views, {},
                                     max_steps=2, bone_only=True)
    trace = storage.reconstruction(task)['toolTrace']
    result = dict(taskId=task, engine=engine, version=best['id'], trace=trace,
                  passed=bool(trace and trace[-1].get('stagePassed')), condition=recipe['condition'],
                  before=assessed[0]['measurements'], after=checked[0]['measurements'],
                  watertight=bool(checked[3].is_watertight))
    save(dest / 'review.json', result)
    (dest / 'retained.glb').write_bytes(pipeline._load_reference(task, best['modelUrl']))
    (dest / 'retained.png').write_bytes(pipeline._load_reference(task, best['renderUrl']))
    for item in trace:
        if item.get('tripletUrl') and item.get('status') == 'accepted':
            (dest / f"{item['version']}-comparison.png").write_bytes(pipeline._load_reference(task, item['tripletUrl']))
    print(folder.name, best['id'], [(t['tool'], t['status'], t.get('detail') or t.get('reason')) for t in trace], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders', type=Path, nargs='+', help='front.png, optional right/left/back/top.png, turbo.glb or mini.glb')
    parser.add_argument('--output', type=Path, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--live', action='store_true', help='send sample photos and renders to the configured VLM')
    source.add_argument('--local-probe', action='store_true', help='use saved decisions and regenerate on the local GPU')
    parser.add_argument('--seed', type=int, default=20261212)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--plan-only', action='store_true')
    mode.add_argument('--reuse-plan', action='store_true')
    mode.add_argument('--audit-retained', action='store_true')
    args = parser.parse_args()
    if args.local_probe:
        if args.plan_only or args.reuse_plan or args.audit_retained:
            parser.error('本地复测使用已保存的配方和工具记录，无需指定在线选项')
        os.environ.update(QJQN_OFFLINE_DEMO='1', HF_HUB_OFFLINE='1')
    elif not provider_status()['visionConfigured']:
        parser.error('需要配置视觉模型')
    args.output.mkdir(parents=True, exist_ok=True)
    config.OUTPUT_DIR = str(args.output.resolve() / 'artifacts')
    Path(config.OUTPUT_DIR).mkdir(exist_ok=True)
    storage.DB_PATH = str(args.output.resolve() / 'evaluation.sqlite3')
    storage.initialize()
    for folder in args.folders:
        if args.local_probe:
            local_probe(folder, args.output, seed=args.seed)
        elif args.audit_retained:
            audit_retained(args.output / folder.name)
        else:
            replay(folder, args.output, plan_only=args.plan_only, reuse_plan=args.reuse_plan)


if __name__ == '__main__':
    main()
