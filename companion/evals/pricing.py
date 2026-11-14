"""Offline, independently recomputed attempt costs; never dispatches model calls."""

import hashlib
import json
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from pathlib import Path


PRICE_PATH = Path(__file__).with_name('pricing.yaml')
NANO = Decimal('0.000000001')


def _table_hash(table: dict) -> str:
    encoded = json.dumps(table, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def load_pricing(path: Path = PRICE_PATH) -> tuple[dict, str]:
    table = json.loads(Path(path).read_bytes())
    return table, _table_hash(table)


def price_call(model: str, provider: str, usage: dict | None, table: dict,
               price_hash: str, reported_cost=None, *, synthetic: bool = False) -> dict:
    """Return a nullable recomputed cost and its difference from recorded cost."""
    if price_hash != _table_hash(table):
        raise ValueError('pricing table hash does not match content')
    result = {'pricing_hash': price_hash, 'recomputed_cost_usd': None,
              'reported_difference_usd': None, 'unknown_reason': None}
    if table.get('synthetic') is not synthetic:
        result['unknown_reason'] = 'price_class_mismatch'
        return result
    rates = table.get('rates', {}).get(model) if provider == table.get('provider') else None
    if not rates:
        result['unknown_reason'] = 'unknown_price'
        return result
    fields = ('input_total', 'cached_input', 'cache_write', 'output_total', 'reasoning_output')
    if not isinstance(usage, dict) or any(type(usage.get(k)) is not int or usage[k] < 0 for k in fields):
        result['unknown_reason'] = 'missing_or_invalid_usage'
        return result
    inputs, cached, writes, output, reasoning = (usage[k] for k in fields)
    if (cached + writes > inputs or reasoning > output or inputs > table['max_input_tokens']
            or output > table['max_output_tokens']):
        result['unknown_reason'] = 'inconsistent_usage'
        return result
    pin, pcached, pout = (Decimal(rates[k]) for k in ('input', 'cached_input', 'output'))
    if inputs > table['long_context_threshold']:
        pin *= Decimal(table['long_context_input_multiplier'])
        pcached *= Decimal(table['long_context_input_multiplier'])
        pout *= Decimal(table['long_context_output_multiplier'])
    cost = ((inputs - cached - writes) * pin + cached * pcached
            + writes * pin * Decimal(table['cache_write_multiplier']) + output * pout) / Decimal(1_000_000)
    cost = cost.quantize(NANO, rounding=ROUND_CEILING)
    result['recomputed_cost_usd'] = cost
    if reported_cost is not None:
        try:
            reported = Decimal(str(reported_cost))
        except InvalidOperation:
            reported = Decimal('NaN')
        if reported.is_finite() and reported >= 0:
            result['reported_difference_usd'] = cost - reported
    return result


def summarize_calls(calls: list[dict], outcomes: dict[str, bool | None], *, complete: dict[str, bool]) -> dict:
    """Summarize all attempts with independently asserted agent/judge completeness."""
    if set(complete) != {'agent', 'judge'} or any(type(v) is not bool for v in complete.values()):
        raise ValueError('completeness must be specified separately for agent and judge')
    if any(call['role'] not in {'agent', 'judge'} for call in calls):
        raise ValueError('role must be agent or judge')
    ids = {call['investigation_id'] for call in calls} | outcomes.keys()
    success_known = all(type(outcomes.get(key)) is bool for key in ids)
    successes = sum(outcomes[key] is True for key in ids) if success_known else None
    by_role = {}
    for role in ('agent', 'judge'):
        rows = [call for call in calls if call['role'] == role]
        costs = [row.get('recomputed_cost_usd') for row in rows]
        known = sum((value for value in costs if value is not None), Decimal(0))
        total = known if complete[role] and all(value is not None for value in costs) else None
        failed = [row.get('recomputed_cost_usd') for row in rows if row.get('attempt_failed') is True]
        failed_known = all(type(row.get('attempt_failed')) is bool for row in rows)
        failed_cost = sum(failed, Decimal(0)) if failed_known and all(v is not None for v in failed) else None
        by_role[role] = {'calls': len(rows), 'priced_calls': sum(value is not None for value in costs),
                         'pricing_coverage': Decimal(sum(value is not None for value in costs)) / len(rows) if rows else None,
                         'known_cost_usd': known, 'total_usd': total,
                         'failed_attempt_cost_usd': failed_cost if complete[role] else None,
                         'cost_per_success_usd': total / successes if total is not None and successes else None}
    agent_total = by_role['agent']['total_usd']
    judge_total = by_role['judge']['total_usd']
    combined = agent_total + judge_total if agent_total is not None and judge_total is not None else None
    return {'investigations': len(ids), 'successes': successes, 'calls_complete': complete, 'roles': by_role,
            'combined_usd': combined,
            'combined_cost_per_success_usd': combined / successes if combined is not None and successes else None}


def reconcile_attribution(total: Decimal | None, *, model: Decimal | None,
                          prompt: Decimal | None, tools: dict[str, Decimal] | None) -> dict:
    """Label supplied tool estimates and retain the unassigned residual."""
    values = [v for v in (total, model, prompt) if v is not None] + list((tools or {}).values())
    if any(not isinstance(v, Decimal) or not v.is_finite() or v < 0 for v in values):
        raise ValueError('attribution amounts must be finite nonnegative Decimals')
    if total is None or model is None or prompt is None or tools is None:
        return {'tool_attribution': 'estimated', 'model_usd': model, 'prompt_usd': prompt,
                'tools_usd': tools, 'unknown_residual_usd': None}
    residual = total - model - prompt - sum(tools.values(), Decimal(0))
    if residual < 0:
        raise ValueError('attributed amounts exceed total')
    return {'tool_attribution': 'estimated', 'model_usd': model, 'prompt_usd': prompt,
            'tools_usd': dict(tools), 'unknown_residual_usd': residual}


def recompute_warehouse(connection, table: dict, reported_costs: dict | None = None) -> dict:
    """Persist versioned recomputations; caller supplies optional independently recorded costs."""
    price_hash = _table_hash(table)
    reported_costs = reported_costs or {}
    queries = {
        'agent': '''SELECT c.id, e.model, e.provider, c.usage, c.synthetic
                    FROM model_call c LEFT JOIN attempt a ON a.id = c.attempt_id
                    LEFT JOIN experiment e ON e.id = a.experiment_id''',
        'judge': '''SELECT c.id, c.model, e.provider, c.usage, c.synthetic
                    FROM judge_call c LEFT JOIN attempt a ON a.id = c.attempt_id
                    LEFT JOIN experiment e ON e.id = a.experiment_id''',
    }
    counts = {'agent': 0, 'judge': 0, 'priced_agent': 0, 'priced_judge': 0}
    connection.execute('BEGIN TRANSACTION')
    try:
        connection.execute('''CREATE TABLE IF NOT EXISTS eval_price_reconciliation (
            role VARCHAR NOT NULL, call_id VARCHAR NOT NULL, price_hash VARCHAR NOT NULL,
            usage_hash VARCHAR NOT NULL, recomputed_usd VARCHAR, reported_usd VARCHAR,
            difference_usd VARCHAR, unknown_reason VARCHAR,
            PRIMARY KEY (role, call_id, price_hash))''')
        for role, query in queries.items():
            for call_id, model, provider, raw_usage, synthetic in connection.execute(query).fetchall():
                usage = json.loads(raw_usage) if isinstance(raw_usage, str) else raw_usage
                reported = reported_costs.get((role, call_id))
                if reported is not None:
                    try:
                        reported = Decimal(str(reported))
                    except InvalidOperation as e:
                        raise ValueError('reported cost must be a finite nonnegative decimal') from e
                    if not reported.is_finite() or reported < 0:
                        raise ValueError('reported cost must be a finite nonnegative decimal')
                result = price_call(model, provider, usage, table, price_hash, reported, synthetic=synthetic)
                observed = json.dumps([model, provider, usage, synthetic], sort_keys=True, separators=(',', ':'))
                usage_hash = hashlib.sha256(observed.encode()).hexdigest()
                cost = result['recomputed_cost_usd']
                difference = result['reported_difference_usd']
                stored = (usage_hash, str(cost) if cost is not None else None,
                          str(reported) if reported is not None else None,
                          str(difference) if difference is not None else None, result['unknown_reason'])
                existing = connection.execute('''SELECT usage_hash, recomputed_usd, reported_usd,
                    difference_usd, unknown_reason FROM eval_price_reconciliation
                    WHERE role=? AND call_id=? AND price_hash=?''', [role, call_id, price_hash]).fetchone()
                if existing is not None and existing != stored:
                    raise ValueError('conflicting price calculation for existing call and price version')
                if existing is None:
                    connection.execute('INSERT INTO eval_price_reconciliation VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                                       [role, call_id, price_hash, *stored])
                counts[role] += 1
                counts[f'priced_{role}'] += cost is not None
        connection.execute('COMMIT')
    except BaseException:
        connection.execute('ROLLBACK')
        raise
    return {'pricing_hash': price_hash, **counts}
