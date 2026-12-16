"""QJ-Profile catalogue, form-space projection and sample summaries."""
from __future__ import annotations

import json
from functools import lru_cache

import numpy as np
from scipy.stats import t

from . import fingerprint, storage
from .profile_geometry import height_from_catalog, normalize_pairs, profile_record


CATALOG = storage.DATA_DIR / 'qj_profiles.json'
DYNASTIES = ('唐', '宋', '元', '明', '清')
STATISTICS = ('heightBellyRatio', 'mouthBellyRatio', 'footBellyRatio', 'bellyPosition')


def _seed_rows():
    for item in storage.artifacts():
        shape = item.get('shape')
        if not shape:
            continue
        dimensions = item.get('measurementsText') or ''
        yield {
            'id': item['id'], 'name': item['name'], 'category': item['category'], 'dynasty': item.get('dynastyName'),
            'date': item.get('period'), 'institution': item.get('institution'), 'sourceUrl': item.get('sourceUrl'),
            'license': item.get('license'), 'imageUrl': item.get('imageUrl'), 'modelUrl': item.get('modelUrl'),
            'measurementsText': dimensions, 'heightMm': height_from_catalog(dimensions),
            'heightSource': 'museum_height_from_dimensions', 'profile': shape, 'qc': 'existing_catalogue_outline',
        }


class Catalogue:
    def __init__(self, dataset):
        seeded = {item['id']: item for item in _seed_rows()}
        rows = {**seeded}
        for incoming in dataset.get('entries', []):
            original = seeded.get(incoming['id'], {})
            row = {**incoming, **{key: original[key] for key in ('name', 'modelUrl') if key in original}}
            rows[row['id']] = row
        self.metadata = {key: dataset.get(key) for key in ('sources', 'screening', 'review')}
        self.records = {}
        index_rows = []
        for item in rows.values():
            radius = normalize_pairs(item['profile'])
            profile = profile_record(radius, height_mm=item.get('heightMm'),
                                     scale_source=item['heightSource'] if item.get('heightMm') else None,
                                     artifact_id=item['id'], observed_source='catalogue_outline')
            profile['sourceImage'] = item.get('imageUrl')
            self.records[item['id']] = (item, profile)
            index_rows.append({'id': item['id'], 'name': item['name'], 'category': item['category'],
                               'dynasty': item.get('dynasty'), 'fingerprint': profile['fingerprint']})

        self.index = fingerprint.FingerprintIndex(index_rows)
        matrix = self.index.matrix
        self.center = matrix.mean(axis=0)
        self.deviation = self.index.scale
        standardized = (matrix - self.center) / self.deviation
        _, singular, basis = np.linalg.svd(standardized, full_matrices=False)
        self.basis = basis[:2]
        fraction = singular**2
        self.variance = (fraction[:2] / max(float(fraction.sum()), 1e-8)).tolist()
        self.positions = {row['id']: self.position(row['fingerprint']['vector']) for row in index_rows}

    def position(self, vector):
        return np.round(((np.asarray(vector) - self.center) / self.deviation) @ self.basis.T, 6).tolist()

    def summary(self, key):
        item, profile = self.records[key]
        return {**{name: value for name, value in item.items() if name != 'profile'},
                'position': self.positions[key],
                'metrics': {metric: profile['measurements'][metric]['value'] for metric in STATISTICS}}

    def search(self, profile, top=5):
        vector = profile['fingerprint']['vector']
        return {'position': self.position(vector), 'matches': [
            {**self.summary(row['id']), 'similarity': row['similarity']}
            for row in self.index.search(vector, top=top, exclude=profile.get('artifactId'))]}

    def evolution(self):
        result = []
        for category in sorted({item['category'] for item, _ in self.records.values()}):
            series = []
            for dynasty in DYNASTIES:
                group = [p['measurements'] for item, p in self.records.values()
                         if item.get('category') == category and item.get('dynasty') == dynasty]
                n = len(group)
                metrics = {}
                for key in STATISTICS:
                    if not n:
                        continue
                    values = np.array([g[key]['value'] for g in group])
                    center = float(values.mean())
                    sd = float(values.std(ddof=1)) if n > 1 else None
                    half = float(t.ppf(.975, n - 1) * sd / np.sqrt(n)) if n > 1 else None
                    metrics[key] = {'mean': center, 'sd': sd, 'interval': [center - half, center + half] if half is not None else None}
                series.append({'dynasty': dynasty, 'n': n, 'metrics': metrics})
            if sum(bool(point['n']) for point in series) > 1:
                result.append({'category': category, 'series': series})
        return result


@lru_cache(maxsize=2)
def _load(dataset_stamp, seed_stamp):
    return Catalogue(json.loads(CATALOG.read_text(encoding='utf-8')) if CATALOG.exists() else {})


def catalogue():
    seed = storage.DATA_DIR / 'artifacts.json'
    return _load(CATALOG.stat().st_mtime_ns if CATALOG.exists() else 0, seed.stat().st_mtime_ns)
