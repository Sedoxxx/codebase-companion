"""Offline reproduction of M2 deterministic metrics; originals remain unchanged.

Run after installing the project: python scripts/reproduce_m2.py --out results/m2-rescored
"""

import argparse
import csv
import json
import statistics
from pathlib import Path

from companion.config import ROOT
from companion.evaluate import rescore
from companion.report import merged_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True, help='new destination directory')
    args = parser.parse_args()
    source = ROOT / 'results' / 'm2-eval'
    rescore(source, args.out)
    old = {(r['system'], r['task_id'], r['run']): r for r in merged_rows(source)}
    new = {(r['system'], r['task_id'], r['run']): r for r in merged_rows(args.out)}
    with (args.out / 'citation-comparison.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['system', 'task_id', 'run', 'old_grounded_citation_rate',
                         'strict_grounded_citation_rate', 'old_pass', 'rescored_pass'])
        for key, row in sorted(new.items()):
            writer.writerow([*key, old[key]['grounded_citation_rate'], row['grounded_citation_rate'],
                             old[key]['pass'], row['pass']])
    print('system | original grounded citations | strict grounded citations | changed runs | passes')
    for system in ('agent', 'retrieval', 'closed_book'):
        keys = [key for key in new if key[0] == system]
        previous = statistics.mean(old[k]['grounded_citation_rate'] for k in keys)
        current = statistics.mean(new[k]['grounded_citation_rate'] for k in keys)
        changed = sum(old[k]['grounded_citation_rate'] != new[k]['grounded_citation_rate'] for k in keys)
        passes = sum(new[k]['pass'] is True for k in keys)
        print(f'{system} | {previous:.6%} | {current:.6%} | {changed}/{len(keys)} | {passes}/{len(keys)}')
    saved = old['agent', 'R05', 2]
    (args.out / 'R05-saved-answer.md').write_text(saved['answer'] + '\n', encoding='utf-8')
    print(f'\nSaved-answer inspection: {args.out / "R05-saved-answer.md"}')
    print('No model calls were made. Original model answers and judgments were reused.')


if __name__ == '__main__':
    main()
