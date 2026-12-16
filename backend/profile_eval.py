"""Run independent geometry and cross-validated QJ-Profile catalogue evaluations."""
from __future__ import annotations

import argparse
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np
import trimesh
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree

from app import fingerprint, storage
from app.profile_catalog import catalogue
from app.profile_geometry import LEVELS, geometry_from_profile, image_from_bytes, normalize_pairs, profile_record, reconstruct_profile


VARIANTS = {
    '完整剖面法': {}, '去掉俯仰校正': {'pitch': False}, '去掉轴线扶正': {'axis': False},
    '关闭轮廓平滑': {'smooth': False}, '简单轮廓旋转': {'axis': False, 'pitch': False, 'smooth': False},
}


def render_outline(radius, pitch, tilt, side_radius=None, opening=False, yaw=0):
    """Project the reference surface directly into an orthographic test image."""
    spin = np.linspace(0, 2 * np.pi, 160, endpoint=False)[None, :]
    radial = np.asarray(radius)[:, None]
    side = np.asarray(side_radius)[:, None] if side_radius is not None else radial
    pitch, yaw = np.radians((pitch, yaw))
    x = radial * np.sin(spin)
    z = side * np.cos(spin)
    horiz = x * np.cos(yaw) + z * np.sin(yaw)
    depth = z * np.cos(yaw) - x * np.sin(yaw)
    vert = LEVELS[:, None] * np.cos(pitch) + depth * np.sin(pitch)
    scale = min(223 / max(.25, float(np.ptp(horiz))), 226 / float(np.ptp(vert)))
    xpixel = 160 + scale * horiz
    ypixel = 269 - scale * (vert - vert.min())
    height = 320
    alpha = np.zeros((height, height), dtype=np.uint8)
    xpixel = np.rint(xpixel).astype(int)
    ypixel = np.rint(ypixel).astype(int)
    for row in range(1, len(radius)):
        for j in range(0, spin.shape[1], 4):
            next_j = (j + 4) % spin.shape[1]
            indices = [(row - 1, j), (row, j), (row, next_j), (row - 1, next_j)]
            polygon = np.asarray([(xpixel[p], ypixel[p]) for p in indices], dtype=np.int32)
            cv2.fillConvexPoly(alpha, polygon, 255)
    image = Image.new('RGBA', (height, height), (174, 196, 185, 255))
    rgb = ImageDraw.Draw(image)
    if opening and pitch > 0:
        center_y = 269 - scale * (np.cos(pitch) - vert.min())
        a = max(1, (xpixel[-1].max() - xpixel[-1].min()) * .44)
        b = max(.5, (ypixel[-1].max() - ypixel[-1].min()) * .44)
        rgb.ellipse((160 - a, center_y - b, 160 + a, center_y + b), fill=(51, 65, 56, 255))
    image.putalpha(Image.fromarray(alpha))
    return image.rotate(tilt, resample=Image.Resampling.BICUBIC, fillcolor=(0, 0, 0, 0))


def external_mesh(path, up='y'):
    from app.morphology import normalize_mesh

    loaded = trimesh.load(path, force='scene')
    mesh = loaded.to_geometry()
    if not isinstance(mesh, trimesh.Trimesh) or not len(mesh.faces):
        raise ValueError(f'No mesh in {path}')
    normalized = normalize_mesh(mesh, up_axis=up)
    normalized.apply_scale(1 / 30)
    return normalized


def mesh_profile(mesh):
    results = []
    deviations = []
    directions = np.linspace(0, np.pi, 8, endpoint=False)
    axes = np.column_stack((np.cos(directions), np.sin(directions)))
    for y in np.linspace(.012, .988, 128):
        segments = trimesh.intersections.mesh_plane(mesh, [0, 1, 0], [0, y, 0])
        if len(segments):
            contour = segments.reshape(-1, 3)[:, [0, 2]]
            radii = np.ptp(contour @ axes.T, axis=0) / 2
            results.append([float(radii[0]), y])
            deviations.append(float(radii.std()))
    return normalize_pairs(results), float(np.mean(deviations) * 100) if deviations else None


def primary_metrics(predicted, reference, predicted_radius, true_radius, *, allow_icp=False, symmetry=0.0):
    # Pre-aligned synthetic poses remain fixed; arbitrary external baselines use rigid-only ICP.
    pred_points = trimesh.sample.sample_surface(predicted, 5000, seed=743)[0]
    ref_points = trimesh.sample.sample_surface(reference, 5000, seed=139)[0]
    if allow_icp:
        transform, _, _ = trimesh.registration.icp(pred_points, ref_points, max_iterations=30, scale=False, reflection=False)
        pred_points = trimesh.transform_points(pred_points, transform)
    pred_to_ref = cKDTree(ref_points).query(pred_points)[0]
    ref_to_pred = cKDTree(pred_points).query(ref_points)[0]
    def fscore(threshold):
        precision = (pred_to_ref <= threshold).mean()
        recall = (ref_to_pred <= threshold).mean()
        return float(2 * precision * recall / max(precision + recall, 1e-10))

    predicted_belly = float(predicted_radius.max())
    true_belly = float(true_radius.max())
    belly_ratio_error = abs(1 / (2 * predicted_belly) - 1 / (2 * true_belly))
    true_rim = float(np.max(true_radius[-3:]))
    pred_rim = float(np.max(predicted_radius[-3:]))
    true_rim_ratio = true_rim / true_belly
    rim_error = abs(pred_rim / predicted_belly - true_rim_ratio)
    return {'radialMaePct': float(np.abs(predicted_radius - true_radius).mean() * 100),
            'bellyRatioMae': belly_ratio_error,
            'bellyRatioRelativePct': 100 * belly_ratio_error * 2 * true_belly,
            'rimRatioRelativePct': 100 * rim_error / true_rim_ratio if true_rim_ratio > .04 else None,
            'bellyHeightErrorPp': float(abs(LEVELS[predicted_radius.argmax()] - LEVELS[true_radius.argmax()]) * 100),
            'symmetryPct': symmetry,
            'chamferL1': float((pred_to_ref.mean() + ref_to_pred.mean()) / 2),
            'fscore1': fscore(.01),
            'fscore2': fscore(.02)}


def trace(name, radius):
    return {'name': name, 'points': [{'r': float(r), 'y': float(y), 'evidence': 'evaluation'} for r, y in zip(radius, LEVELS)]}


def run_geometry(items, count, cache):
    seed = [item for item, _ in items.values() if item['category'] in {'瓶', '梅瓶', '玉壶春瓶', '罐', '碗'}]
    generator = np.random.default_rng(711)
    chosen = generator.choice(len(seed), min(count, len(seed)), replace=False)
    results = defaultdict(list)
    example = None
    cache.mkdir(parents=True, exist_ok=True)
    for number in chosen:
        item = seed[number]
        reference = normalize_pairs(item['profile'])
        truth_profile = profile_record(reference)
        opening = bool(.045 < reference[-1] < 1.60)
        truth_geometry = geometry_from_profile(truth_profile, mouth='open' if opening else 'covered')[0]
        for pitch, roll in ((0, 0), (10, 8), (20, -7), (30, 3)):
            image = render_outline(reference, pitch, roll, opening=opening)
            image.save(cache / f"{item['id']}-{pitch}.png")
            for name, flags in VARIANTS.items():
                started = time.perf_counter()
                output, _, _, _ = reconstruct_profile(image, include_mesh=False, mouth='open' if opening else 'covered', **flags)
                geometry, _ = geometry_from_profile(output, mouth='open' if opening else 'covered')
                elapsed = (time.perf_counter() - started) * 1000
                radius = normalize_pairs([[row['r'], row['y']] for row in output['outerProfile']])
                scores = primary_metrics(geometry, truth_geometry, radius, reference)
                results[name].append({**scores, 'elapsedMs': elapsed, 'id': item['id'], 'pitch': pitch, 'roll': roll})
                if example is None and pitch == 10 and name == '完整剖面法':
                    example = {'label': f"合成独立参照 · {item['id']} · 俯仰 {pitch}°", 'traces': [trace('参考网格剖面', reference), trace('照片提取', radius)]}
    return results, example


def manifest_geometry(path):
    result = defaultdict(list)
    example = None
    manifest = json.loads(path.read_text(encoding='utf-8'))
    for case in manifest['cases']:
        image_bytes = (path.parent / case['image']).read_bytes()
        image = image_from_bytes(image_bytes)
        truth = external_mesh(path.parent / case['reference'], case.get('up', 'y'))
        truth_radius, _ = mesh_profile(truth)
        clock = time.perf_counter()
        predicted, _, _, _ = reconstruct_profile(image, include_mesh=False, mouth=case.get('mouth', 'auto'))
        mesh, _ = geometry_from_profile(predicted, mouth='open' if predicted['mouth'] == 'open_estimate' else 'covered')
        elapsed_ms = (time.perf_counter() - clock) * 1000
        output_points = normalize_pairs([[point['r'], point['y']] for point in predicted['outerProfile']])
        input_kind = case.get('inputKind')
        method_label = '馆方实拍' if input_kind == 'independent_photo' else '扫描渲染图' if input_kind == 'scan_render' else '清单输入'
        result[f'完整剖面法（{method_label}）'].append({**primary_metrics(mesh, truth, output_points, truth_radius),
                                                     'elapsedMs': elapsed_ms, 'id': case['id']})
        traces = [trace('独立参照剖面', truth_radius), trace('自研剖面', output_points)]
        baselines = [(name, external_mesh(path.parent / info['mesh'], info.get('up', 'y')), info.get('elapsedMs'))
                     for name, info in case.get('baselines', {}).items()]
        for label, model, elapsed in baselines:
            radius, symmetry = mesh_profile(model)
            result[f'{label}（{method_label}）'].append({**primary_metrics(model, truth, radius, truth_radius, allow_icp=True, symmetry=symmetry),
                                                        'elapsedMs': elapsed, 'id': case['id']})
            traces.append(trace(label, radius))
        if example is None:
            example = {'label': f"独立参考 · {method_label} · {case['id']}", 'traces': traces}
    return result, example


def evaluate_classes(catalog):
    try:
        from sklearn.dummy import DummyClassifier
        from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
        from sklearn.model_selection import StratifiedGroupKFold, cross_val_predict
        from sklearn.neighbors import KNeighborsClassifier
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        from sklearn.svm import SVC
        has_sklearn = True
    except ModuleNotFoundError:
        has_sklearn = False

    scores = []
    for field, task in (('category', '器类分类'), ('dynasty', '朝代分类')):
        groups = []
        for item, profile in catalog.records.values():
            if item.get(field):
                groups.append((item[field], item['name'], profile['fingerprint']['vector']))
        frequencies = Counter(row[0] for row in groups)
        accepted = [row for row in groups if frequencies[row[0]] >= 5]
        if len({row[0] for row in accepted}) < 2:
            continue
        y = np.array([row[0] for row in accepted])
        group_ids = np.array([row[1].lower() for row in accepted])
        matrix = np.array([row[2] for row in accepted])
        labels = sorted(set(y))
        prop_end = len(fingerprint.PROPORTION_KEYS)
        if has_sklearn:
            splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=51)
            variants = [('多数类基线', slice(None), DummyClassifier(strategy='most_frequent'))]
            for name, columns in (('比例组', slice(0, prop_end)),
                                  ('轮廓频谱组', slice(prop_end, None)), ('14 维', slice(None))):
                variants.extend((
                    (f'{name} · kNN', columns, KNeighborsClassifier(n_neighbors=3)),
                    (f'{name} · SVM', columns, SVC(C=2, class_weight='balanced')),
                ))
            for name, columns, classifier in variants:
                estimator = make_pipeline(StandardScaler(), classifier)
                guesses = cross_val_predict(estimator, matrix[:, columns], y, groups=group_ids, cv=splitter)
                scores.append({'task': task, 'method': name, 'samples': len(y),
                               'accuracy': float(accuracy_score(y, guesses)),
                               'macroF1': float(f1_score(y, guesses, average='macro')),
                               'labels': labels, 'matrix': confusion_matrix(y, guesses, labels=labels).tolist()})
        else:
            # 纯 NumPy 兜底按器名分组 5 折交叉验证
            unique_groups = defaultdict(list)
            for idx, gid in enumerate(group_ids):
                unique_groups[gid].append(idx)
            rng = np.random.default_rng(51)
            g_keys = list(unique_groups.keys())
            rng.shuffle(g_keys)
            folds = [[] for _ in range(5)]
            for k_idx, gk in enumerate(g_keys):
                folds[k_idx % 5].extend(unique_groups[gk])

            def _eval_np(name, cols, kind):
                preds = np.empty_like(y)
                for f in range(5):
                    test_idx = np.array(folds[f], dtype=int)
                    train_idx = np.array([i for j in range(5) if j != f for i in folds[j]], dtype=int)
                    Xtr, ytr = matrix[train_idx][:, cols], y[train_idx]
                    Xte = matrix[test_idx][:, cols]
                    mu = Xtr.mean(axis=0)
                    sd = np.where(Xtr.std(axis=0) > 1e-8, Xtr.std(axis=0), 1.0)
                    Xtr = (Xtr - mu) / sd
                    Xte = (Xte - mu) / sd
                    if kind == 'dummy':
                        top = Counter(ytr).most_common(1)[0][0]
                        preds[test_idx] = top
                    elif kind == 'knn':
                        d = np.linalg.norm(Xte[:, None, :] - Xtr[None, :, :], axis=2)
                        nn = np.argsort(d, axis=1)[:, :3]
                        preds[test_idx] = [Counter(ytr[row]).most_common(1)[0][0] for row in nn]
                    else:
                        centroids = np.vstack([Xtr[ytr == lb].mean(axis=0) for lb in labels])
                        d = np.linalg.norm(Xte[:, None, :] - centroids[None, :, :], axis=2)
                        preds[test_idx] = [labels[i] for i in d.argmin(axis=1)]
                cm = [[int(((y == true_l) & (preds == pred_l)).sum()) for pred_l in labels] for true_l in labels]
                f1s = []
                for idx_l in range(len(labels)):
                    tp = cm[idx_l][idx_l]
                    fp = sum(cm[r][idx_l] for r in range(len(labels))) - tp
                    fn = sum(cm[idx_l]) - tp
                    f1s.append((2 * tp / (2 * tp + fp + fn)) if (2 * tp + fp + fn) > 0 else 0.0)
                scores.append({'task': task, 'method': name, 'samples': len(y),
                               'accuracy': float((preds == y).mean()), 'macroF1': float(np.mean(f1s)),
                               'labels': labels, 'matrix': cm})

            _eval_np('多数类基线', slice(None), 'dummy')
            for name, cols in (('比例组', slice(0, prop_end)), ('轮廓频谱组', slice(prop_end, None)), ('14 维', slice(None))):
                _eval_np(f'{name} · kNN', cols, 'knn')
                _eval_np(f'{name} · 最近质心', cols, 'centroid')
    return scores


def summarize(rows):
    means = []
    for name, tests in rows.items():
        metrics = {}
        for key in ('radialMaePct', 'bellyRatioMae', 'bellyRatioRelativePct', 'rimRatioRelativePct',
                    'bellyHeightErrorPp', 'symmetryPct', 'chamferL1', 'fscore1', 'fscore2', 'elapsedMs'):
            values = [row[key] for row in tests if row[key] is not None]
            metrics[key] = float(np.mean(values)) if values else None
        means.append({'method': name, 'samples': len(tests), **metrics})
    return means


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=int, default=20, help='Number of catalogue-derived synthetic shapes')
    parser.add_argument('--manifest', type=Path, action='append', default=[],
                        help='Optional repeatable manifest with photos, independent scans and generated meshes')
    parser.add_argument('--output', type=Path, default=storage.DATA_DIR / 'profile_experiments.json')
    parser.add_argument('--e1-only', action='store_true')
    args = parser.parse_args()
    catalog = catalogue()
    cache = storage.DATA_DIR.parent / 'cache' / 'qj-profile-benchmark'
    results, sample = run_geometry(catalog.records, args.samples, cache)
    real_rows = defaultdict(list)
    independent_samples = []
    for manifest in args.manifest:
        dataset, real_sample = manifest_geometry(manifest)
        for name, rows in dataset.items():
            real_rows[name].extend(rows)
        if real_sample:
            independent_samples.append(real_sample)
    if independent_samples:
        sample = independent_samples[-1]
    (cache / 'per-case.json').write_text(json.dumps({'synthetic': results, 'independent': real_rows}, ensure_ascii=False, indent=2), encoding='utf-8')
    stage_note = '待录入配对实拍照片和独立扫描或卡尺数据。'
    if real_rows:
        methods = list(dict.fromkeys(name.split('（', 1)[0] for name in real_rows))
        stage_note = f"已以馆方扫描和相应输入图评分。已测试{'、'.join(methods)}。卡尺实测及未登记的在线基线待采集。"
    by_pitch = []
    for angle in (0, 10, 20, 30):
        rows = [row for row in results['完整剖面法'] if row['pitch'] == angle]
        if rows:
            by_pitch.append({'pitch': angle, 'samples': len(rows), 'radialMaePct': float(np.mean([row['radialMaePct'] for row in rows]))})
    existing_cls = []
    if args.output.is_file():
        try:
            existing_cls = json.loads(args.output.read_text(encoding='utf-8')).get('classification', [])
        except Exception:
            existing_cls = []
    if args.e1_only:
        cls_rows = existing_cls
    else:
        try:
            cls_rows = evaluate_classes(catalog)
        except ModuleNotFoundError:
            cls_rows = existing_cls
    report = {'geometry': summarize(results), 'byPitch': by_pitch, 'independentGeometry': summarize(real_rows),
              'sample': sample, 'independentSamples': independent_samples,
              'classification': cls_rows,
              'status': [{'label': 'E1 · 合成消融', 'note': '由馆藏剖面构造参考体，以 0°、10°、20°、30° 受控投影测试。'},
                         {'label': 'E1 · 独立扫描、实物与在线基线', 'note': stage_note},
                         {'label': 'E2 · 馆藏样本交叉验证', 'note': '按器名分组并分层五折，比例标准化仅在训练折拟合。'},
                         {'label': 'E3 · 教学实验', 'note': '待收集真实参与者的前后测和 SUS 问卷。'}]}
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'geometry': summarize(results), 'independent': summarize(real_rows), 'classification': len(report['classification'])}, ensure_ascii=False))


if __name__ == '__main__':
    main()
