"""Compare current calculate_horse_features output against a saved snapshot.

Usage:
    python tests/compare_feature_snapshot.py [snapshot.json]
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from feature_engineering import calculate_horse_features, parse_date

SNAPSHOT_PATH = Path(__file__).resolve().parent / 'feature_snapshot.json'


def normalize(value):
    if isinstance(value, float) and value != value:  # NaN
        return 'NaN'
    return value


def main():
    snapshot_path = Path(sys.argv[1]) if len(sys.argv) > 1 else SNAPSHOT_PATH
    snapshots = json.loads(snapshot_path.read_text(encoding='utf-8'))

    mismatches = 0
    checked = 0
    for item in snapshots:
        entry = item['input']
        expected = item['features']
        history = entry.pop('_history', None)
        # history isn't stored in snapshot; reload is not possible here,
        # so snapshots must embed the race history used at capture time.
        if history is None:
            print('Snapshot lacks embedded history; regenerate with '
                  'snapshot_features.py --embed-history')
            return 1
        features = calculate_horse_features(
            entry['horse_id'],
            history,
            parse_date(entry['race_date']),
            entry['distance'],
            entry['surface'],
            entry['course'],
            int(entry['race_class']),
            target_gate=entry['gate'],
            target_field_size=entry['field_size'],
        )
        checked += 1
        keys = set(expected) | set(features)
        diffs = []
        for key in sorted(keys):
            e = normalize(expected.get(key, '<missing>'))
            a = normalize(features.get(key, '<missing>'))
            if e != a:
                diffs.append((key, e, a))
        if diffs:
            mismatches += 1
            print(f"MISMATCH {entry['horse_id']} race={entry['race_id']}: "
                  f"{len(diffs)} keys differ")
            for key, e, a in diffs[:10]:
                print(f'  {key}: expected={e!r} actual={a!r}')

    print(f'\n{checked} samples checked, {mismatches} mismatched')
    return 1 if mismatches else 0


if __name__ == '__main__':
    sys.exit(main())
