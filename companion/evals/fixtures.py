"""Deterministic synthetic native traces; no model calls or current price claims."""
import argparse
import json
import os
import random
from pathlib import Path

from .adapter import adapt_line
from .schema import Attempt, Experiment, Outcome


def synthetic_attempts(count: int = 5000, seed: int = 26):
    if count < 1:
        raise ValueError('count must be positive')
    rng = random.Random(seed)
    for i in range(count):
        config = i % 3
        task = (i // 3) % 100
        retry = i >= 300 and i % 17 == 0
        kind = ('answerable', 'ambiguous', 'unanswerable')[task % 3]
        planted = config == 2 and task % 5 == 0
        attempt = Attempt(id=f'a{i:05}', experiment_id=f'config-{config}', task_id=f't{task:03}',
            repetition_id=f'rep-{(i - 300 if retry else i) // 300}', attempt_number=2 if retry else 1,
            retry_of=f'a{i - 300:05}' if retry else None, started_at=float(i * 10),
            ended_at=float(i * 10 + 4), status='partial' if retry else 'completed', synthetic=True)
        usage = None if i % 11 == 0 else {'input_tokens': 100 + rng.randrange(100),
            'cached_tokens': 20, 'output_tokens': 30, 'reasoning_tokens': 10}
        events = [dict(event='run_start', task_id=attempt.task_id, system='agent',
            model=f'fictitious-model-{config % 2}', experiment_id=attempt.experiment_id,
            repetition_id=attempt.repetition_id, attempt_number=attempt.attempt_number,
            retry_of=attempt.retry_of, ticket=f'Synthetic {kind} ticket'),
            dict(event='model_call', model_call=1, usage=usage, latency_s=0.25)]
        for j in range(6 if i % 13 == 0 else 1):
            events.extend([dict(event='tool_call', tool='read_lines', args={'path': 'example.py', 'start': 1, 'end': 8}),
                dict(event='tool_result', tool='read_lines', ok=True, chars=80, new_lines=0 if j else 4,
                     evidence=[{'path': 'example.py', 'start': 1, 'end': 8,
                                'fully_observed': False, 'truncated': True}])])
        # A missing final is deliberately represented by some retry attempts.
        if not retry:
            events.append(dict(event='final', status='partial' if kind == 'unanswerable' else 'answered',
                               answer='Synthetic recommendation omitted' if planted else 'Synthetic answer'))
        events.append(dict(event='run_end', stop_reason='api_error' if retry else 'finish'))
        native = [dict(e, run_id=attempt.id, seq=n + 1, ts=attempt.started_at + n / 100,
                       synthetic=True) for n, e in enumerate(events)]
        outcome = Outcome(id=f'o{i:05}', attempt_id=attempt.id, synthetic=True,
            answer_status=kind, recommendation_completeness=0.0 if planted else 1.0,
            semantic_claim_support=0.8, clarification='asked' if kind == 'ambiguous' else None,
            abstention=kind == 'unanswerable', provenance='synthetic_planted',
            task_success=None if retry else not planted)
        yield attempt, native, outcome


def write_fixtures(destination: Path, *, count: int = 5000, seed: int = 26) -> None:
    # Refuse any pre-existing directory rather than overwriting prior evidence.
    destination.mkdir(parents=True, exist_ok=False)
    def open_private(name):
        return os.fdopen(os.open(destination / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w')
    with open_private('experiments.jsonl') as f:
        for c in range(3):
            f.write(Experiment(id=f'config-{c}', synthetic=True, model=f'fictitious-model-{c % 2}',
                provider='synthetic', config_hash=f'synthetic-config-{c}', split='synthetic',
                pricing_version='synthetic-v1', seed=seed).model_dump_json() + '\n')
    with open_private('attempts.jsonl') as af, open_private('events.jsonl') as ef, open_private('outcomes.jsonl') as of:
        duplicate = None
        for attempt, events, outcome in synthetic_attempts(count, seed):
            af.write(attempt.model_dump_json() + '\n')
            of.write(outcome.model_dump_json() + '\n')
            for native in events:
                adapted = adapt_line(json.dumps(native), line_number=1)
                line = adapted.model_dump_json()
                ef.write(line + '\n')
                if duplicate is None:
                    duplicate = line
        # Exact duplicate for later idempotent-ingestion tests, not another attempt.
        ef.write(duplicate + '\n')
    with open_private('malformed-native.jsonl') as f:
        f.write('{invalid json\n')
        f.write(json.dumps({'event': 'unrecognized', 'run_id': 'invalid', 'seq': 1}) + '\n')
        f.write(json.dumps({'schema_version': 999}) + '\n')
    with open_private('manifest.json') as f:
        json.dump({'schema_version': 1, 'synthetic': True, 'seed': seed, 'attempts': count,
            'configurations': 3, 'models': 2, 'duplicate_events': 1,
            'planted_regression': 'config-2; task index divisible by 5; recommendation completeness 0 vs 1',
            'null_control': 'semantic claim support 0.8 for every configuration',
            'prices': {'fictitious-model-0': {'input_per_million_usd': '1', 'output_per_million_usd': '2'},
                       'fictitious-model-1': {'input_per_million_usd': '2', 'output_per_million_usd': '4'}},
            'price_warning': 'Fictitious synthetic prices, not provider rates or live-agent evidence'}, f, sort_keys=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--count', type=int, default=5000)
    parser.add_argument('--seed', type=int, default=26)
    args = parser.parse_args()
    if args.count < 1:
        parser.error('--count must be positive')
    write_fixtures(args.destination, count=args.count, seed=args.seed)


if __name__ == '__main__':
    main()
