import json
from pathlib import Path

import duckdb
import pytest

from companion.evals.dashboard import (FILTERS, PAGES, UNKNOWN, cohort_summary, compare_cohort,
    configuration_color, local_database, read_warehouse, safe_text, select_cohort, warehouse_revision)
from companion.evals.ingest import store
from companion.evals.migrations import migrate
from companion.evals.schema import Attempt, Experiment, Outcome


def warehouse(path):
    with duckdb.connect(str(path)) as connection:
        migrate(connection)
        for config in ('base', 'candidate'):
            store(connection, 'experiment', Experiment(id=config, config_hash=config, synthetic=True,
                split='dev', model='fictitious-model-0', provider='fictitious', system='agent'))
            for index in range(6):
                identity = f'{config}-{index}'
                store(connection, 'attempt', Attempt(id=identity, experiment_id=config, task_id=f't{index}',
                    repetition_id='1', attempt_number=1, status='completed', synthetic=True))
                store(connection, 'outcome', Outcome(id=identity, attempt_id=identity,
                    task_success=config == 'base', provenance='synthetic', synthetic=True))


def test_shared_filters_and_statistics(tmp_path):
    path = tmp_path / 'evaluation.duckdb'
    warehouse(path)
    before = path.read_bytes()
    snapshot = read_warehouse(path)
    assert path.read_bytes() == before  # reader does not migrate/reprice/write
    assert len(PAGES) == 6
    rows = snapshot['rows']
    assert len(rows) == 12
    assert cohort_summary(rows)['scored_attempts'] == 12
    for dimension in FILTERS:
        selected = select_cohort(rows, {dimension: [rows[0][dimension]]})
        assert all(row[dimension] == rows[0][dimension] for row in selected)
    selected = select_cohort(rows, {'config': ['base'], 'split': ['dev'], 'synthetic': [True]})
    assert cohort_summary(selected)['success_fraction_scored'] == 1
    assert len(selected) == 6
    assert select_cohort(rows, {'split': ['holdout']}) == []
    assert cohort_summary([])['insufficient_data']
    result = compare_cohort(rows, 'base', 'candidate', resamples=100)
    assert result['difference'] == -1
    assert result['task_count'] == 6
    assert result['role'] == 'exploratory'
    assert rows[0]['repository'] == rows[0]['category'] == UNKNOWN
    assert cohort_summary(rows)['spend']['combined_usd'] is None
    with pytest.raises(ValueError):
        select_cohort(rows, {'unsafe_sql': ['x']})


def test_revision_handles_in_place_update_and_wal(tmp_path):
    path = tmp_path / 'evaluation.duckdb'
    warehouse(path)
    first = warehouse_revision(path)
    with duckdb.connect(str(path)) as connection:
        connection.execute("UPDATE experiment SET split='test' WHERE id='base'")
        assert warehouse_revision(path) != first
    rows = read_warehouse(path)['rows']
    assert len(select_cohort(rows, {'split': ['test']})) == 6


def test_paths_and_text_boundaries(tmp_path):
    inside = tmp_path / 'root'
    inside.mkdir()
    path = inside / 'ok.duckdb'
    path.touch()
    outside = tmp_path / 'private.duckdb'
    outside.touch()
    assert local_database(inside, 'ok.duckdb') == path
    with pytest.raises(ValueError):
        local_database(inside, '../private.duckdb')
    (inside / 'link.duckdb').symlink_to(outside)
    with pytest.raises(ValueError):
        local_database(inside, 'link.duckdb')
    assert '<script>' not in safe_text('<script>alert(1)</script>')
    assert configuration_color('base') == configuration_color('base')
    assert configuration_color('base') != configuration_color('candidate')


def test_failed_latest_judge_cannot_reuse_positive_outcome(tmp_path):
    path = tmp_path / 'evaluation.duckdb'
    warehouse(path)
    with duckdb.connect(str(path)) as connection:
        connection.execute('INSERT INTO judgment_attempt VALUES (?, ?, ?, ?, ?)',
            ['failed', 'base-0', 2, 'failed', json.dumps({'error': 'redacted'})])
    rows = read_warehouse(path)['rows']
    row = next(row for row in rows if row['attempt']['id'] == 'base-0')
    assert row['outcome'] is None
    assert cohort_summary(rows)['unknown_outcomes'] == 1
    assert compare_cohort(rows, 'base', 'candidate', resamples=100)['incomplete_slots'] == 1


def test_all_pages_and_filter_switching(tmp_path, monkeypatch):
    pytest.importorskip('streamlit')
    pytest.importorskip('plotly')
    from streamlit.testing.v1 import AppTest
    from companion.evals import dashboard
    warehouse(tmp_path / 'evaluation.duckdb')
    monkeypatch.setenv('COMPANION_DASHBOARD_ROOT', str(tmp_path))
    app = AppTest.from_file(str(Path(dashboard.__file__)), default_timeout=20).run()
    assert not app.exception
    assert '12 selected attempts' in app.caption[1].value
    for page in PAGES:
        app.sidebar.radio[0].set_value(page).run()
        assert not app.exception, page
    # Config is the fourth of the eleven common filters.
    app.sidebar.multiselect[3].set_value(['base']).run()
    assert not app.exception
    assert '6 selected attempts' in app.caption[1].value
    app.sidebar.radio[0].set_value('Comparisons').run()
    assert not app.exception
    assert any('Insufficient data' in item.value for item in app.info)


def test_retained_payload_and_context_free_text_never_rendered(tmp_path):
    path = tmp_path / 'evaluation.duckdb'
    warehouse(path)
    from companion.evals.schema import NativeEvent
    event = NativeEvent(attempt_id='base-0', event_id='evt', seq=1, event='controller', synthetic=True,
        metadata={'diagnostics': {'action': 'context_compacted', 'context_tokens': 23,
                                 'source': 'PRIVATE_SOURCE_SENTINEL'}},
        redacted_payload={'answer': 'PRIVATE_ANSWER_SENTINEL'})
    data = event.model_dump()
    with duckdb.connect(str(path)) as connection:
        values = [json.dumps(v) if isinstance(v, (dict, list)) else v for v in data.values()]
        connection.execute('INSERT INTO native_event VALUES (' + ','.join('?' for _ in values) + ')', values)
    rows = read_warehouse(path)['rows']
    row = next(row for row in rows if row['attempt']['id'] == 'base-0')
    assert row['diagnostics']['context_events'] == [{'action': 'context_compacted', 'context_tokens': 23}]
    assert 'PRIVATE_' not in json.dumps(rows, default=str)
