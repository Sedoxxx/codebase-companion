"""Read-only local evaluation dashboard. No provider or target-repository execution."""
import argparse
import hashlib
import html
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from companion.privacy import DEFAULT_POLICY
from companion.evals.metrics import stored_judgment_outcome, trace_diagnostics
from companion.evals.pricing import load_pricing, price_call, summarize_calls
from companion.evals.schema import Attempt, NativeEvent, Outcome
from companion.evals.statistics import outcome_rows, paired_comparison

PAGES = ('Overview', 'Spend', 'Quality-cost', 'Diagnostics / trace', 'Comparisons', 'Privacy / completeness')
FILTERS = ('synthetic', 'date', 'commit', 'config', 'system', 'model', 'repository', 'split', 'category', 'rubric', 'pricing', 'experiment')
UNKNOWN = '(unknown)'


def local_database(root, value):
    root = Path(root).resolve(strict=True)
    path = (root / value).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file() or path.suffix != '.duckdb':
        raise ValueError('warehouse must be a .duckdb file inside the configured data root')
    return path


def warehouse_revision(path):
    """Hash bytes, including pending WAL: same-size in-place updates invalidate state."""
    digest = hashlib.sha256()
    for item in (Path(path), Path(str(path) + '.wal')):
        digest.update(item.name.encode())
        if item.exists():
            with item.open('rb') as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(block)
    return digest.hexdigest()


def safe_text(value):
    return html.escape(DEFAULT_POLICY.sanitize_text(str(value)))


def configuration_color(config):
    return '#' + hashlib.sha256(str(config).encode()).hexdigest()[:6]


def select_cohort(rows, filters):
    if set(filters) - set(FILTERS):
        raise ValueError('unknown cohort filter')
    return [row for row in rows if all(not values or row[key] in values for key, values in filters.items())]


def _json_rows(connection, table):
    return [json.loads(row[0]) for row in connection.execute(f'SELECT to_json("{table}") FROM "{table}"').fetchall()]


def read_warehouse(path):
    """Return one transaction's metadata; never deserialize retained text payloads."""
    import duckdb
    rows = []
    table, pricing_hash = load_pricing()
    with duckdb.connect(str(path), read_only=True) as connection:
        connection.execute('BEGIN TRANSACTION')
        experiments = {row['id']: row for row in _json_rows(connection, 'experiment')}
        for attempt in _json_rows(connection, 'attempt'):
            exp = experiments.get(attempt['experiment_id'], {})
            stored, legacy = stored_judgment_outcome(connection, attempt['id'])
            events = [NativeEvent.model_validate_json(row[0]) for row in connection.execute(
                'SELECT to_json(native_event) FROM native_event WHERE attempt_id=? ORDER BY seq', [attempt['id']]).fetchall()]
            diagnostics = trace_diagnostics(events)
            # Context diagnostics can evolve to include free text. Keep only the
            # action and numeric token count at this display boundary.
            diagnostics['context_events'] = [
                {'action': item.get('action') if item.get('action') in
                    {'context_overflow', 'context_compacted', 'context_reused', 'memory_updated'} else UNKNOWN,
                 'context_tokens': item.get('context_tokens') if type(item.get('context_tokens')) is int else None}
                for item in diagnostics['context_events']]
            calls = []
            for role, name in (('agent', 'model_call'), ('judge', 'judge_call')):
                records = connection.execute(f'SELECT to_json("{name}") FROM "{name}" WHERE attempt_id=?', [attempt['id']]).fetchall()
                for raw, in records:
                    call = json.loads(raw)
                    # Judge identity is independent of the investigation model. The
                    # current judge schema has no provider: unknown stays unknown.
                    model = exp.get('model') if role == 'agent' else call.get('model')
                    provider = exp.get('provider') if role == 'agent' else None
                    if call.get('synthetic') != exp.get('synthetic') or attempt['synthetic'] != exp.get('synthetic'):
                        priced = {'recomputed_cost_usd': None, 'reported_difference_usd': None,
                                  'pricing_hash': pricing_hash, 'unknown_reason': 'synthetic_provenance_mismatch'}
                    else:
                        priced = price_call(model, provider, call.get('usage'), table, pricing_hash,
                                            synthetic=call['synthetic'])
                    calls.append({'role': role, 'investigation_id': attempt['id'],
                                  'attempt_failed': attempt['status'] in {'failed', 'error'}, **priced})
            timestamp = attempt.get('started_at')
            # Repository/category are deliberately unknown: the current warehouse schema
            # does not retain task metadata. Never infer these from ticket text or IDs.
            dimensions = dict(experiment=attempt['experiment_id'], synthetic=attempt['synthetic'],
                date=datetime.fromtimestamp(timestamp, timezone.utc).date().isoformat() if timestamp is not None else UNKNOWN,
                commit=exp.get('code_sha') or UNKNOWN, config=exp.get('config_hash') or exp.get('id') or UNKNOWN,
                system=exp.get('system') or (attempt.get('repetition_id') or '').partition(':')[0] or UNKNOWN,
                model=exp.get('model') or UNKNOWN, repository=UNKNOWN, split=exp.get('split') or UNKNOWN,
                category=UNKNOWN, rubric=exp.get('rubric_version') or UNKNOWN, pricing=exp.get('pricing_version') or UNKNOWN)
            rows.append({**dimensions, 'attempt': attempt, 'outcome': stored, 'legacy': legacy,
                         'diagnostics': diagnostics, 'calls': calls,
                         'events': [{'seq': e.seq, 'event': e.event, 'timestamp_s': e.ts,
                                     'basis': 'observed metadata' if not e.synthetic else 'synthetic metadata'} for e in events]})
        connection.execute('COMMIT')
    return {'revision': warehouse_revision(path), 'pricing_hash': pricing_hash, 'rows': rows}


def cohort_summary(rows):
    outcomes = {row['attempt']['id']: (row['outcome'] or {}).get('task_success') for row in rows}
    scored = [value for value in outcomes.values() if type(value) is bool]
    calls = [call for row in rows for call in row['calls']]
    # Existing telemetry cannot certify that every failed or interrupted request was
    # persisted. Known observed-call cost is useful; a complete total stays unknown.
    spend = summarize_calls(calls, outcomes, complete={'agent': False, 'judge': False})
    return {'attempts': len(rows), 'scored_attempts': len(scored),
            'success_fraction_scored': sum(scored) / len(scored) if scored else None,
            'success_basis': 'judged/synthetic labels; not an observed correctness guarantee',
            'unknown_outcomes': len(rows) - len(scored), 'spend': spend,
            'insufficient_data': len({r['attempt'].get('task_id') for r in rows}) < 5 or not scored,
            'complete_traces': sum(row['diagnostics']['trace_complete'] for row in rows)}


def compare_cohort(rows, baseline, candidate, *, resamples=10000, dimension="config"):
    if len({row['synthetic'] for row in rows}) > 1:
        raise ValueError('select real or synthetic data, never both')
    if dimension not in {'config', 'system'}:
        raise ValueError('unknown comparison dimension')
    selected = [row for row in rows if row[dimension] in {baseline, candidate}]
    experiments = {row['attempt']['experiment_id'] for row in selected}
    if dimension == 'system' and len(experiments) != 1:
        raise ValueError('system comparisons require one experiment')
    for config in {row['config'] for row in selected}:
        group = [row for row in selected if row['config'] == config]
        if dimension == 'config' and (len({row['attempt']['experiment_id'] for row in group}) > 1
                                     or len({row['system'] for row in group}) > 1):
            raise ValueError('configuration comparisons require one experiment and system per configuration')
    attempts, outcomes = [], []
    for row in selected:
        attempt = dict(row['attempt'])
        if dimension == 'config':
            attempt['experiment_id'] = row['config']
            # Native imports encode system in repetition; normalize via the
            # shared native adapter before selecting the experiment as config.
            repetition = attempt.get('repetition_id') or ''
            if repetition.startswith(row['system'] + ':'):
                attempt['repetition_id'] = repetition.partition(':')[2]
        attempts.append(Attempt.model_validate(attempt))
        if row['outcome'] is not None:
            outcomes.append(Outcome.model_validate(row['outcome']))
    values = outcome_rows(attempts, outcomes, metric='task_success',
                          cohort=next(iter(experiments)) if dimension == 'system' else 'filtered-dashboard',
                          config_source='native_system' if dimension == 'system' else 'experiment')
    cohort = next(iter(experiments)) if dimension == 'system' else 'filtered-dashboard'
    return paired_comparison(values, baseline, candidate, metric='task_success', cohort=cohort,
                             role='exploratory', resamples=resamples)


def _display_rows(rows):
    return [{**{key: safe_text(row[key]) for key in FILTERS},
             'attempt': safe_text(row['attempt']['id']), 'status': safe_text(row['attempt'].get('status')),
             'task_success': (row['outcome'] or {}).get('task_success'),
             'outcome_provenance': safe_text((row['outcome'] or {}).get('provenance') or UNKNOWN)} for row in rows]


def app():
    import streamlit as st
    import plotly.graph_objects as go
    st.set_page_config(page_title='Codebase Companion evaluation', layout='wide')
    st.title('Investigation evidence')
    root = Path(os.environ.get('COMPANION_DASHBOARD_ROOT', '.')).resolve()
    value = st.sidebar.text_input('Warehouse within data root', 'evaluation.duckdb')
    try:
        path = local_database(root, value)
        snapshot = read_warehouse(path)
    except Exception as error:
        st.error('Warehouse unavailable or incompatible. Select a local ingested evaluation warehouse.')
        st.caption(safe_text(type(error).__name__))
        return
    # No cross-rerun cache: reread one read-only transaction each rerun. This avoids
    # stale cohorts even when writer metadata/counts are unchanged.
    st.caption('Warehouse revision: ' + snapshot['revision'][:16])
    filters = {}
    for key in FILTERS:
        options = sorted({row[key] for row in snapshot['rows']}, key=str)
        default = [False] if key == 'synthetic' and False in options else options if key == 'synthetic' else []
        filters[key] = st.sidebar.multiselect(key.title(), options, default=default, format_func=safe_text)
    rows = select_cohort(snapshot['rows'], filters)
    page = st.sidebar.radio('Page', PAGES)
    summary = cohort_summary(rows)
    st.caption(f"{summary['attempts']} selected attempts; filters apply to every page. Null means unknown. Amounts in USD.")
    if summary['insufficient_data']:
        st.warning('Insufficient data: fewer than five tasks or no scored outcomes. No reliable quality conclusion.')
    if len({row['synthetic'] for row in rows}) > 1:
        st.warning('Mixed real/synthetic cohort: select one source before interpreting results.')
    st.caption('Observed metadata, judged labels and estimated attribution are distinct. Missing safety telemetry is not zero incidents.')
    if page == 'Overview':
        st.json({key: value for key, value in summary.items() if key != 'spend'})
        st.dataframe(_display_rows(rows), hide_index=True)
    elif page == 'Spend':
        st.caption('Recomputed observed-call amounts use the versioned pricing table. Complete totals and cost per success remain unknown when request completeness is unverified. Reservations require the shared ledger.')
        st.json(summary['spend'])
        st.caption('Pricing content hash: ' + snapshot['pricing_hash'])
    elif page == 'Quality-cost':
        figure = go.Figure()
        for config in sorted({row['config'] for row in rows}):
            group = [row for row in rows if row['config'] == config]
            result = cohort_summary(group)
            # Known subtotal is explicitly not the complete cost; show only it.
            known = result['spend']['roles']['agent']['known_cost_usd']
            quality = result['success_fraction_scored']
            if quality is not None:
                figure.add_trace(go.Scatter(x=[float(known)], y=[quality], mode='markers', name=safe_text(config),
                    marker={'color': configuration_color(config), 'size': 12}, hovertemplate='Observed-call subtotal USD=%{x}<br>Scored success fraction=%{y}<extra></extra>'))
        figure.update_layout(xaxis_title='Known observed agent-call subtotal (USD; incomplete)', yaxis_title='Judged success / scored attempts')
        st.plotly_chart(figure)
        st.caption('Exploratory view, affected by cohort size and missing prices/labels; not a cost frontier or promotion decision.')
    elif page == 'Diagnostics / trace':
        if rows:
            index = st.selectbox('Selected attempt', range(len(rows)), format_func=lambda i: safe_text(rows[i]['attempt']['id']))
            st.json(rows[index]['diagnostics'])
            st.dataframe(rows[index]['events'], hide_index=True)
            st.caption('Metadata timeline only: no source, answer, tool argument or retained payload is rendered. Intervals without telemetry remain unknown.')
    elif page == 'Comparisons':
        dimension = st.selectbox('Compare by', ['config', 'system'],
                                 index=1 if len({row['system'] for row in rows}) > 1 else 0)
        configs = sorted({row[dimension] for row in rows})
        if len(configs) < 2:
            st.info('Insufficient data: select two configurations in the same source/provenance cohort.')
        else:
            baseline = st.selectbox('Baseline', configs, format_func=safe_text)
            candidate = st.selectbox('Candidate', [c for c in configs if c != baseline], format_func=safe_text)
            try:
                st.json(compare_cohort(rows, baseline, candidate, dimension=dimension))
            except ValueError:
                st.warning('Incompatible comparison cohort: source, experiment, system, outcome provenance or independent-repeat identity differs. Narrow the filters.')
            st.caption('Shared task-cluster bootstrap; 10,000 resamples; retries excluded; every interactive comparison is exploratory.')
    else:
        st.json({'unknown_outcomes': summary['unknown_outcomes'], 'complete_traces': summary['complete_traces'],
                 'attempts': summary['attempts'], 'repository_metadata': 'not retained; unknown',
                 'category_metadata': 'not retained; unknown', 'safety_incidents': None,
                 'text_retention': 'dashboard never renders retained source/prompt/answer payloads',
                 'cost_completeness': 'unknown; observed requests are not certified complete'})
        st.caption('Read-only queries; paths confined to the configured data root; no network model calls.')


def main():
    parser = argparse.ArgumentParser(description='Serve a read-only localhost evaluation dashboard')
    parser.add_argument('--root', type=Path, required=True, help='allowed local warehouse directory')
    parser.add_argument('--port', type=int, default=8501)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('port must be 1024..65535')
    root = args.root.resolve(strict=True)
    if not root.is_dir():
        parser.error('root must be a directory')
    os.environ['COMPANION_DASHBOARD_ROOT'] = str(root)
    import sys
    from streamlit.web import cli
    sys.argv = ['streamlit', 'run', str(Path(__file__).resolve()), '--server.address=127.0.0.1',
                f'--server.port={args.port}', '--server.headless=true', '--browser.gatherUsageStats=false']
    cli.main()


# Streamlit executes the module as a script; absolute imports are needed there.
if __name__ == '__main__':
    if os.environ.get('COMPANION_DASHBOARD_ROOT') and '--root' not in __import__('sys').argv:
        app()
    else:
        main()
