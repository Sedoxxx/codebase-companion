import json
import sqlite3
import subprocess

import pytest

from companion.index import exact_hits, update_index
from companion.tools import Snapshot


def git(root, *args):
    return subprocess.run(['git', '-C', str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repository(tmp_path):
    git(tmp_path, 'init', '-b', 'main')
    git(tmp_path, 'config', 'user.name', 'Fixture')
    git(tmp_path, 'config', 'user.email', 'fixture@example.invalid')
    (tmp_path / 'a.py').write_text('def alpha():\n    return 1\n')
    (tmp_path / 'b.py').write_text('def beta():\n    return 2\n')
    git(tmp_path, 'add', '.')
    git(tmp_path, 'commit', '-m', 'fixture')
    return tmp_path


def test_incremental_rename_delete_dirty_and_branch_switch(repository):
    db = sqlite3.connect(':memory:')
    calls = []
    def embed(text):
        calls.append(text)
        return [text.count('alpha'), text.count('beta')]
    first = update_index(db, Snapshot.from_path(repository), embed, model_revision='fixture-v1')
    assert first['embedded_chunks'] == 2
    assert json.loads(db.execute("SELECT symbols FROM chunk WHERE path = 'a.py'").fetchone()[0]) == ['alpha']
    assert update_index(db, Snapshot.from_path(repository), embed, model_revision='fixture-v1')['reused_files'] == 2
    git(repository, 'switch', '-c', 'candidate')
    git(repository, 'mv', 'a.py', 'renamed.py')
    (repository / 'b.py').unlink()
    git(repository, 'add', '-u')
    git(repository, 'commit', '-m', 'rename and delete')
    renamed = update_index(db, Snapshot.from_path(repository), embed, model_revision='fixture-v1')
    assert renamed['cached_chunks'] == 1 and renamed['embedded_chunks'] == 0
    assert db.execute('SELECT path FROM chunk').fetchall() == [('renamed.py',)]
    (repository / 'renamed.py').write_text('\n\ndef alpha():\n    return 1\n')
    dirty = update_index(db, Snapshot.from_path(repository), embed, model_revision='fixture-v1')
    assert dirty['snapshot_id'] != renamed['snapshot_id']
    assert db.execute('SELECT start, end FROM chunk').fetchall() == [(1, 4)]
    assert json.loads(db.execute('SELECT symbols FROM chunk').fetchone()[0]) == ['alpha']
    git(repository, 'restore', 'renamed.py')
    git(repository, 'switch', 'main')
    restored = update_index(db, Snapshot.from_path(repository), embed, model_revision='fixture-v1')
    assert restored['snapshot_id'] == first['snapshot_id']
    hits = exact_hits(db, [1, 0], model_revision='fixture-v1')
    assert [(hit.path, hit.start, hit.end) for hit in hits] == [('a.py', 1, 2), ('b.py', 1, 2)]
    assert all(hit.snapshot == first['snapshot_id'] for hit in hits)


def test_revisions_text_cache_and_shifted_citation_ranges(repository):
    db = sqlite3.connect(':memory:')
    calls = []
    def embed(text):
        calls.append(text)
        return [1, len(text)]
    update_index(db, Snapshot.from_path(repository), embed, model_revision='fixture-v1', chunk_lines=2)
    (repository / 'a.py').write_text('\n\ndef alpha():\n    return 1\n')
    result = update_index(db, Snapshot.from_path(repository), embed, model_revision='fixture-v1', chunk_lines=2)
    assert result['cached_chunks'] == 1 and result['embedded_chunks'] == 0
    assert db.execute("SELECT start, end FROM chunk WHERE path = 'a.py'").fetchall() == [(3, 4)]
    assert len(calls) == 2
    changed = update_index(db, Snapshot.from_path(repository), embed, model_revision='fixture-v2', chunk_lines=2)
    assert changed['embedded_chunks'] == 2
    rechunked = update_index(db, Snapshot.from_path(repository), embed, model_revision='fixture-v2', chunk_lines=1)
    assert rechunked['changed_files'] == 2
    assert {row[0] for row in db.execute('SELECT chunker_revision FROM chunk')} == {'lines-v1:1'}
    with pytest.raises(ValueError, match='model revision'):
        exact_hits(db, [1, 0], model_revision='fixture-v1')


def test_failed_embedding_rolls_back_publication_and_cache(repository):
    db = sqlite3.connect(':memory:')
    update_index(db, Snapshot.from_path(repository), lambda _: [1, 0], model_revision='fixture')
    before = {table: db.execute(f'SELECT * FROM {table}').fetchall()
              for table in ('index_metadata', 'indexed_file', 'chunk', 'embedding')}
    (repository / 'a.py').write_text('changed = 1\n')
    (repository / 'b.py').write_text('changed = 2\n')
    count = 0
    def interrupted(_):
        nonlocal count
        count += 1
        if count == 2:
            raise RuntimeError('interrupted')
        return [0, 1]
    with pytest.raises(RuntimeError):
        update_index(db, Snapshot.from_path(repository), interrupted, model_revision='fixture')
    assert all(db.execute(f'SELECT * FROM {table}').fetchall() == rows for table, rows in before.items())
    assert exact_hits(db, [1, 0], model_revision='fixture')[0].path == 'a.py'


def test_privacy_and_vector_validation(repository):
    (repository / 'private.py').write_text('api_key = "sk-syntheticCanary012345678901234"\n')
    (repository / '.env').write_text('OPENAI_API_KEY=private-source')
    git(repository, 'add', 'private.py', '.env')
    db = sqlite3.connect(':memory:')
    texts = []
    def embed(text):
        texts.append(text)
        return [1, 0]
    update_index(db, Snapshot.from_path(repository), embed, model_revision='fixture')
    assert 'syntheticCanary' not in str(texts)
    assert '.env' not in str(db.execute('SELECT * FROM indexed_file').fetchall())
    assert 'syntheticCanary' not in '\n'.join(db.iterdump())
    for vector in ([float('nan')], [float('inf')], [], ['1']):
        with pytest.raises(ValueError):
            exact_hits(db, vector, model_revision='fixture')
    with pytest.raises(ValueError, match='dimensions'):
        exact_hits(db, [1], model_revision='fixture')
    (repository / 'a.py').write_text('new = 3')
    with pytest.raises(ValueError, match='dimensions'):
        update_index(db, Snapshot.from_path(repository), lambda _: [1], model_revision='fixture')


def test_persistent_index_reader_sees_only_published_snapshot(repository, tmp_path):
    path = tmp_path / 'index.sqlite3'
    writer = sqlite3.connect(path)
    first = update_index(writer, Snapshot.from_path(repository), lambda _: [1, 0], model_revision='fixture')
    reader = sqlite3.connect(path)
    (repository / 'a.py').write_text('new = 1\n')
    def embed(_):
        assert exact_hits(reader, [1, 0], model_revision='fixture')[0].snapshot == first['snapshot_id']
        return [0, 1]
    second = update_index(writer, Snapshot.from_path(repository), embed, model_revision='fixture')
    writer.close()
    reader.close()
    with sqlite3.connect(path) as reopened:
        assert {hit.snapshot for hit in exact_hits(reopened, [0, 1], model_revision='fixture')} == {second['snapshot_id']}


def test_query_keeps_validated_model_during_concurrent_publication(repository, tmp_path):
    path = tmp_path / 'concurrent.sqlite3'
    writer = sqlite3.connect(path)
    update_index(writer, Snapshot.from_path(repository), lambda _: [1, 0], model_revision='old')
    published = False

    class PublishingCursor(sqlite3.Cursor):
        def fetchall(self):
            nonlocal published
            rows = super().fetchall()
            if not published:
                published = True
                update_index(writer, Snapshot.from_path(repository), lambda _: [0, 1], model_revision='new')
            return rows

    class PublishingReader(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            return self.cursor(factory=PublishingCursor).execute(sql, parameters)

    with sqlite3.connect(path, factory=PublishingReader) as reader:
        hits = exact_hits(reader, [1, 0], model_revision='old')
        assert published and all(hit.score == 1 for hit in hits)
        with pytest.raises(ValueError, match='model revision'):
            exact_hits(reader, [1, 0], model_revision='old')
    writer.close()
