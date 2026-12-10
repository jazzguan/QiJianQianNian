"""Export anonymized E3 results from the configured project database."""

import argparse
import csv
import json
from pathlib import Path
from statistics import mean

from app import storage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv', type=Path)
    args = parser.parse_args()
    storage.initialize()
    with storage.connect() as db:
        rows = [dict(row) for row in db.execute("SELECT cohort, pre, post, sus FROM profile_study WHERE stage='completed' ORDER BY created")]
    for row in rows:
        row['gain'] = row['post'] - row['pre']
    if args.csv:
        with args.csv.open('w', encoding='utf-8-sig', newline='') as output:
            writer = csv.DictWriter(output, fieldnames=['cohort', 'pre', 'post', 'gain', 'sus'])
            writer.writeheader()
            writer.writerows(rows)
    results = []
    for cohort in ('A', 'B'):
        group = [row for row in rows if row['cohort'] == cohort]
        sus = [row['sus'] for row in group if row['sus'] is not None]
        results.append({'cohort': cohort, 'completed': len(group), 'meanGain': mean(row['gain'] for row in group) if group else None,
                        'meanSUS': mean(sus) if sus else None})
    print(json.dumps(results, ensure_ascii=False))


if __name__ == '__main__':
    main()
