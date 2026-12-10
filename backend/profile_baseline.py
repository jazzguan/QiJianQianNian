"""Run a registered reconstruction engine against a fixed evaluation manifest."""

import argparse
import io
import json
import sys
import time
from pathlib import Path

from app import providers


def triposr_reconstruct():
    import numpy as np
    import torch
    from PIL import Image, ImageOps

    from app.foreground import remove_background

    root = Path(__file__).resolve().parent / 'cache' / 'profile-triposr'
    source, weights = root / 'TripoSR', root / 'weights'
    if not (source / 'tsr' / 'system.py').is_file() or not (weights / 'model.ckpt').is_file():
        raise SystemExit('The isolated official TripoSR source and weights are unavailable.')
    sys.path.insert(0, str(source))
    from tsr.system import TSR
    from tsr.utils import resize_foreground

    device = 'cuda:0' if torch.cuda.is_available() else 'cpu'
    model = TSR.from_pretrained(str(weights), config_name='config.yaml', weight_name='model.ckpt')
    model.renderer.set_chunk_size(8192)
    model.to(device).eval()

    def run(data, progress):
        with Image.open(io.BytesIO(data)) as original:
            oriented = ImageOps.exif_transpose(original).copy()
        rgba = oriented.convert('RGBA')
        if np.asarray(rgba.getchannel('A')).min() >= 128:
            rgba = remove_background(oriented)
        foreground = resize_foreground(rgba, .85)
        pixels = np.asarray(foreground, dtype=np.float32) / 255
        alpha = pixels[:, :, 3:4]
        composite = (pixels[:, :, :3] * alpha + (1 - alpha) * .5) * 255
        image = Image.fromarray(composite.astype(np.uint8))
        progress('TripoSR inference', 35)
        with torch.no_grad():
            codes = model([image], device=device)
            return model.extract_mesh(codes, has_vertex_color=False, resolution=256)[0]

    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifests', type=Path, nargs='+')
    parser.add_argument('--engine', choices=('hunyuan', 'triposr', 'hunyuan_cloud', 'tripo_cloud'), default='hunyuan')
    args = parser.parse_args()
    from app import hunyuan_cloud_engine, tripo_cloud_engine

    if args.engine == 'triposr':
        engine, name = None, 'TripoSR 本地'
        runner = triposr_reconstruct()
    elif args.engine == 'hunyuan':
        from app import hunyuan_engine as engine
        name = '混元 2mini 本地'
    elif args.engine == 'hunyuan_cloud':
        engine, name = hunyuan_cloud_engine, '混元 3D 云端'
    else:
        engine, name = tripo_cloud_engine, 'Tripo 3D 云端'
    if engine is not None:
        if not engine.is_available():
            raise SystemExit(f'Configured engine is unavailable: {args.engine}')
        runner = engine.reconstruct
    for manifest in args.manifests:
        run_manifest(manifest, args.engine, name, runner)


def run_manifest(path, engine, name, runner):
    from app.uncertainty import orient_engine_mesh

    manifest = json.loads(path.read_text(encoding='utf-8'))
    for index, case in enumerate(manifest['cases']):
        stem = f'{engine}-{index + 1}.glb'
        if name in case.get('baselines', {}) and (path.parent / stem).is_file():
            continue
        photo = (path.parent / case['image']).read_bytes()
        t0 = time.perf_counter()
        result = runner(photo, lambda stage, value: print(f'{value}% {stage}', flush=True))
        mesh = result.to_geometry() if hasattr(result, 'to_geometry') else result
        mesh = orient_engine_mesh(mesh, engine)
        mesh.export(str(path.parent / stem))
        case.setdefault('baselines', {})[name] = {'mesh': stem, 'up': 'y', 'elapsedMs': (time.perf_counter() - t0) * 1000}
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        temporary.replace(path)
        print(f"{name} · {case['id']} · {len(mesh.faces)} faces", flush=True)


if __name__ == '__main__':
    main()
