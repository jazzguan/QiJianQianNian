"""Build a local QJ-Profile collection from CC0 museum metadata and photos."""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import random
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
import requests
from PIL import Image
from scipy.ndimage import label

from app.foreground import remove_background
from app.profile_geometry import height_from_catalog, outline_from_image


ROOT = Path(__file__).resolve().parent
API = 'https://openaccess-api.clevelandart.org/api/artworks/'
MET_SEARCH = 'https://collectionapi.metmuseum.org/public/collection/v1.1/search'
MET_OBJECT = 'https://collectionapi.metmuseum.org/public/collection/v1/objects/'
DYNASTIES = dict(Tang='唐', Song='宋', Yuan='元', Ming='明', Qing='清')
CATEGORIES = [
    (r'\bmeiping\b', '梅瓶'), (r'\b(?:yuhuchun|pear-shaped vase)\b', '玉壶春瓶'),
    (r'\b(?:ewer|pitcher|teapot|pouring vessel)\b', '执壶'), (r'\b(?:bowl|basin)\b', '碗'),
    (r'\b(?:plate|dish|platter)\b', '盘'), (r'\b(?:jar|urn|pot|crock)\b', '罐'),
    (r'\b(?:vase|bottle|flask)\b', '瓶'), (r'\b(?:cup|beaker)\b', '杯'),
]
PHOTOGRAPHIC_FILTER = re.compile(r'\b(?:fragment|sherd|set of|pair of|model of|censer|incense burner|stand for|cover for)\b', re.I)


def candidates(records):
    groups = defaultdict(list)
    for item in records:
        title = item.get('title') or ''
        culture = ', '.join(item.get('culture') or [])
        date = item.get('creation_date') or ''
        dimensions = item.get('measurements') or ''
        image = ((item.get('images') or {}).get('web') or {}).get('url')
        all_dynasties = set(re.findall(r'\b(Tang|Song|Yuan|Ming|Qing) dynasty\b', culture + ' ' + date, re.I))
        category = next((name for pattern, name in CATEGORIES if re.search(pattern, title, re.I)), None)
        if not (item.get('type') == 'Ceramic' and culture.startswith('China') and len(all_dynasties) == 1 and
                category and not PHOTOGRAPHIC_FILTER.search(title) and height_from_catalog(dimensions) and
                image and urlsplit(image).hostname == 'openaccess-cdn.clevelandart.org'):
            continue
        dynasty = next(iter(all_dynasties)).title()
        kiln = re.search(r'([A-Z][A-Za-z’\- ]{1,35}) kilns?\b', culture)
        groups[category, dynasty].append({
            'id': f"cma-{item['id']}", 'name': title, 'category': category, 'dynasty': DYNASTIES[dynasty],
            'kiln': kiln[1].strip() if kiln else None, 'date': date, 'measurementsText': dimensions,
            'heightMm': height_from_catalog(dimensions), 'heightSource': 'museum_height_from_dimensions',
            'imageUrl': image, 'sourceUrl': item['url'], 'institution': '克利夫兰艺术博物馆', 'license': 'CC0',
        })
    for group in groups.values():
        group.sort(key=lambda row: row['id'])
    ordered = []
    for index in range(max(map(len, groups.values()), default=0)):
        ordered.extend(group[index] for group in groups.values() if index < len(group))
    return ordered


def met_candidates(ids):
    def read(object_id):
        try:
            response = requests.get(MET_OBJECT + str(object_id), timeout=(6, 15))
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError):
            return {}

    with ThreadPoolExecutor(max_workers=4) as pool:
        for item in pool.map(read, ids):
            title = item.get('title') or ''
            context = ' '.join(str(item.get(key) or '') for key in ('culture', 'country', 'period', 'dynasty', 'objectDate'))
            dimensions = item.get('dimensions') or ''
            photo = item.get('primaryImageSmall') or item.get('primaryImage')
            dynasty_names = {word.title() for word in re.findall(r'\b(Tang|Song|Yuan|Ming|Qing)\b', context, re.I)}
            category = next((name for pattern, name in CATEGORIES if re.search(pattern, title, re.I)), None)
            height = re.search(r'(?:^|\s)(?:H\.|Height|H\s*x\s*Diam\.)\s*[:.]?[^\n(]*\((\d+(?:\.\d+)?)\s*(?:[x×][^)]*?)?\s*cm\b', dimensions, re.I)
            if not (item.get('isPublicDomain') and re.search(r'\b(China|Chinese)\b', context, re.I) and len(dynasty_names) == 1
                    and category and height and not PHOTOGRAPHIC_FILTER.search(title) and photo and
                    urlsplit(photo).hostname == 'images.metmuseum.org'):
                continue
            yield {'id': f"met-{item['objectID']}", 'name': title, 'category': category,
                   'dynasty': DYNASTIES[next(iter(dynasty_names))], 'kiln': None, 'date': item.get('objectDate'),
                   'measurementsText': dimensions, 'heightMm': 10 * float(height[1]), 'heightSource': 'museum_height_from_dimensions',
                   'imageUrl': photo, 'sourceUrl': item['objectURL'], 'institution': '大都会艺术博物馆', 'license': 'CC0'}


def download(item, cache):
    path = cache / f"{item['id']}.jpg"
    if not path.exists():
        try:
            response = requests.get(item['imageUrl'], timeout=(8, 24))
            response.raise_for_status()
            if len(response.content) > 15_000_000:
                return None
            with Image.open(io.BytesIO(response.content)) as image:
                image.thumbnail((560, 560))
                image.convert('RGB').save(path, 'JPEG', quality=88)
        except (requests.RequestException, ValueError, OSError):
            return None
    return path


def catalogue_profile(item, path, edit=None):
    with Image.open(path) as original:
        image = original.copy()
    probabilities = np.asarray(remove_background(image).getchannel('A'))
    regions, count = label(probabilities >= 142)
    if count == 0:
        raise ValueError('empty mask')
    sizes = np.bincount(regions.ravel())
    sizes[0] = 0
    mask = regions == sizes.argmax()
    if mask.mean() < .06 or sizes.max() < .77 * sizes.sum() or max(mask[0].mean(), mask[-1].mean(),
                                                                  mask[:, 0].mean(), mask[:, -1].mean()) > .055:
        raise ValueError('unreliable framing or multiple objects')
    outline = outline_from_image(image, mask=mask, rim=(edit or {}).get('rim'), foot=(edit or {}).get('foot'))
    apparent_ratio = float(outline.radius.max()) * 2
    if item['category'] == '盘' and apparent_ratio < 2.15:
        raise ValueError('plate appears substantially top-down')
    if item['category'] != '执壶' and outline.asymmetry > .22:
        raise ValueError('asymmetric outline')
    if outline.pitch is not None and outline.pitch > 25:
        raise ValueError('view angle exceeds screening tolerance')
    diameter = re.search(r'(?:^|[;])\s*Diameter\s*:\s*([\d.]+)\s*cm\b', item['measurementsText'], re.I)
    if diameter:
        reported_ratio = 10 * float(diameter[1]) / item['heightMm']
        if not .65 < apparent_ratio / reported_ratio < 1.5:
            raise ValueError('outline dimensions diverge from catalogue dimensions')
    return [[round(float(outline.radius[index]), 5), round(index / 127, 5)] for index in [*range(0, 127, 2), 127]]


def review_sample(records):
    return random.Random(814).sample(sorted(records, key=lambda row: row['id']), math.ceil(len(records) * .1))


def import_audits(index_path, review_paths):
    payload = json.loads(index_path.read_text(encoding='utf-8'))
    assigned = {row['id']: row for row in review_sample(payload['entries'])}
    audits = []
    reviewers = set()
    for path in review_paths:
        decisions, people = {}, set()
        with path.open(encoding='utf-8-sig', newline='') as stream:
            for row in csv.DictReader(stream):
                item, reviewer = row.get('id', ''), row.get('reviewer', '').strip().casefold()
                decision = row.get('accepted', '').strip().casefold()
                if not decision:
                    continue
                if item not in assigned or item in decisions or not reviewer or decision not in {'yes', 'no'}:
                    raise ValueError(f'{path.name}: invalid review row for {item}. Use a reviewer code and yes/no.')
                marks = tuple(float(row[field]) if row.get(field, '').strip() else None for field in ('rim', 'foot'))
                rim, foot = marks
                if (rim is not None and not 0 <= rim <= .45) or (foot is not None and not .55 <= foot <= 1):
                    raise ValueError(f'{path.name}: out-of-range rim or foot fraction for {item}.')
                decisions[item] = decision, marks
                people.add(reviewer)
        if len(people) != 1 or people & reviewers:
            raise ValueError('Each file needs exactly one distinct reviewer code.')
        reviewers.update(people)
        audits.append(decisions)

    prior = payload.get('review') or {}
    for item, record in assigned.items():
        if not all(item in audit for audit in audits):
            continue
        first, second = (audit[item] for audit in audits)
        consistent_marks = all(left is None and right is None or (
            left is not None and right is not None and abs(left - right) <= .025
        ) for left, right in zip(first[1], second[1]))
        approved = first[0] == second[0] == 'yes' and consistent_marks
        record['qc'] = 'two_reviewers_accepted' if approved else 'review_needs_resolution'
    conflicts = [item for item, record in assigned.items() if record['qc'] == 'review_needs_resolution']
    completed = len(conflicts) + sum(record['qc'] == 'two_reviewers_accepted' for record in assigned.values())
    payload['review'] = {**prior, 'completed': completed, 'assigned': len(assigned), 'needsResolution': conflicts}
    save_index(index_path, payload)
    print(f'Double-reviewed {completed}/{len(assigned)}; {len(conflicts)} need resolution.')


def save_index(path, payload):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('metadata', nargs='*', type=Path, help='Cached Cleveland API search response JSON files')
    parser.add_argument('--limit', type=int, default=210)
    parser.add_argument('--overrides', type=Path, help='JSON object keyed by ID with rim and foot fractions')
    parser.add_argument('--met', type=int, default=0, help='Include up to this many Met Open Access samples')
    parser.add_argument('--additional', type=Path, help='Curated JSON records with a museum source, license and verified height')
    parser.add_argument('--extend', action='store_true', help='Append curated records to the existing index without refreshing other sources')
    parser.add_argument('--output', type=Path, default=ROOT / 'data' / 'qj_profiles.json')
    audits = parser.add_mutually_exclusive_group()
    audits.add_argument('--audit-list', type=Path, help='Export a deterministic 10% blind-review assignment from the current index')
    audits.add_argument('--import-audits', nargs=2, type=Path, metavar=('REVIEWER_A', 'REVIEWER_B'),
                       help='Record two independent audit CSVs without replacing outlines')
    args = parser.parse_args()
    if args.import_audits:
        import_audits(args.output, args.import_audits)
        return
    if args.audit_list:
        records = json.loads(args.output.read_text(encoding='utf-8'))['entries']
        assignments = review_sample(records)
        fields = ['id', 'name', 'sourceUrl', 'measurementsText', 'reviewer', 'rim', 'foot', 'accepted', 'note']
        with args.audit_list.open('w', encoding='utf-8-sig', newline='') as output:
            writer = csv.DictWriter(output, fieldnames=fields)
            writer.writeheader()
            for row in assignments:
                writer.writerow({name: row[name] for name in fields if name in row})
        print(f'Prepared {len(assignments)} assignments. Give an unfilled copy to each reviewer.')
        return
    memory = {}
    payloads = [json.loads(path.read_text(encoding='utf-8-sig')) for path in args.metadata]
    if not payloads and not args.extend:
        for query in ('porcelain', 'stoneware'):
            response = requests.get(API, params={'q': query, 'department': 'Chinese Art', 'cc0': 1,
                                                 'has_image': 1, 'limit': 1000}, timeout=60)
            response.raise_for_status()
            payloads.append(response.json())
    for payload in payloads:
        memory.update({row['id']: row for row in payload['data']})
    edits = json.loads(args.overrides.read_text(encoding='utf-8')) if args.overrides else {}
    cache = ROOT / 'cache' / 'qj-profile-photos'
    cache.mkdir(parents=True, exist_ok=True)
    items = candidates(memory.values())
    additional = json.loads(args.additional.read_text(encoding='utf-8-sig')) if args.additional else []
    if args.met:
        response = requests.get(MET_SEARCH, params={'q': 'porcelain', 'departmentId': 6, 'hasImages': 'true',
                                                    'isPublicDomain': 'true', 'limit': min(80, args.met * 4)}, timeout=60)
        response.raise_for_status()
        additional.extend(list(met_candidates(response.json().get('objectIDs') or []))[:args.met])
    items = [*additional, *items]
    print(f'Candidate records: {len(items)}', flush=True)
    previous = json.loads(args.output.read_text(encoding='utf-8-sig')) if args.extend and args.output.is_file() else {}
    accepted = previous.get('entries', [])
    prior_ids = {item['id'] for item in accepted}
    items = [item for item in items if item['id'] not in prior_ids]
    limit = max(args.limit, len(accepted) + len(items)) if args.extend else args.limit
    rejected = Counter()
    with ThreadPoolExecutor(max_workers=6) as pool:
        for start in range(0, len(items), 18):
            batch = items[start:start + 18]
            for item, path in zip(batch, pool.map(lambda row: download(row, cache), batch)):
                if path is None:
                    rejected['image download failed'] += 1
                    continue
                try:
                    item['profile'] = catalogue_profile(item, path, edits.get(item['id']))
                    item['qc'] = 'annotated' if item['id'] in edits else 'automatic_screening'
                except (ValueError, OSError) as exc:
                    rejected[str(exc)] += 1
                    continue
                accepted.append(item)
                local = ROOT / 'data' / 'images' / 'profiles' / path.name
                local.parent.mkdir(exist_ok=True, parents=True)
                with Image.open(path) as image:
                    image.thumbnail((350, 350))
                    image.convert('RGB').save(local, 'JPEG', quality=80, optimize=True)
                item['sourceImageUrl'] = item['imageUrl']
                item['imageUrl'] = f'/media/profiles/{path.name}'
                if len(accepted) >= limit:
                    break
            print(f'Accepted {len(accepted)} after checking up to {start + len(batch)}', flush=True)
            if len(accepted) >= limit:
                break
    if not accepted:
        raise SystemExit(f'No records passed screening: {rejected}')
    payload = {'schemaVersion': 1, 'sources': sorted({item['institution'] for item in accepted}), 'entries': accepted,
               'screening': {'candidates': len(items) + (previous.get('screening') or {}).get('candidates', 0),
                             'accepted': len(accepted), 'rejected': dict(Counter((previous.get('screening') or {}).get('rejected', {})) + rejected)},
               'review': previous.get('review') or {'protocol': 'two independent reviewers for a 10% sample', 'completed': 0}}
    save_index(args.output, payload)
    print(f'Saved {len(accepted)} records. Manual audit pending.', flush=True)


if __name__ == '__main__':
    main()
