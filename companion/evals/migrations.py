"""Transactional DuckDB bootstrap. Ingestion and conflict handling belong to #27."""
import hashlib

from .schema import (Attempt, Evidence, Experiment, IngestionReject, JudgeCall,
                     ModelCall, NativeEvent, Outcome, ToolCall)

TABLES = {
    'experiment': Experiment, 'attempt': Attempt, 'model_call': ModelCall,
    'tool_call': ToolCall, 'evidence': Evidence, 'outcome': Outcome,
    'judge_call': JudgeCall, 'ingestion_reject': IngestionReject,
    'native_event': NativeEvent,
}


def _sql_type(prop):
    if 'anyOf' in prop:
        prop = next(p for p in prop['anyOf'] if p.get('type') != 'null')
    return {'string': 'VARCHAR', 'integer': 'BIGINT', 'number': 'DOUBLE',
            'boolean': 'BOOLEAN'}.get(prop.get('type'), 'JSON')


def ddl() -> str:
    statements = []
    for table, model in TABLES.items():
        schema = model.model_json_schema()
        required = set(schema.get('required', []))
        columns = []
        for name, prop in schema['properties'].items():
            constraint = ' NOT NULL' if name in required else ''
            if name == 'id' or table == 'native_event' and name == 'event_id':
                constraint += ' PRIMARY KEY'
            columns.append(f'"{name}" {_sql_type(prop)}{constraint}')
        statements.append(f'CREATE TABLE "{table}" ({", ".join(columns)});')
    return '\n'.join(statements)


DDL_V1 = ddl()
CHECKSUM_V1 = hashlib.sha256(DDL_V1.encode()).hexdigest()
DDL_V2 = ("CREATE TABLE evidence_origin (evidence_id VARCHAR PRIMARY KEY, native_event_id VARCHAR NOT NULL, path_hash VARCHAR);"
          "CREATE TABLE trace_artifact (attempt_id VARCHAR PRIMARY KEY, size_bytes BIGINT NOT NULL, content_hash VARCHAR NOT NULL);")
CHECKSUM_V2 = hashlib.sha256(DDL_V2.encode()).hexdigest()
DDL_V3 = ("CREATE TABLE experiment_config (experiment_id VARCHAR PRIMARY KEY, metadata JSON NOT NULL);"
          "CREATE TABLE judgment_attempt (id VARCHAR PRIMARY KEY, attempt_id VARCHAR NOT NULL, "
          "source_line BIGINT NOT NULL, status VARCHAR NOT NULL, metadata JSON NOT NULL);"
          "CREATE VIEW latest_judgment AS SELECT * FROM judgment_attempt QUALIFY row_number() OVER "
          "(PARTITION BY attempt_id ORDER BY source_line DESC) = 1;")
CHECKSUM_V3 = hashlib.sha256(DDL_V3.encode()).hexdigest()


def migrate(connection) -> None:
    """Require caller's DuckDB connection; reject unknown/drifted versions."""
    connection.execute('BEGIN TRANSACTION')
    try:
        connection.execute('CREATE TABLE IF NOT EXISTS eval_schema_migration '
                           '(version INTEGER PRIMARY KEY, checksum VARCHAR NOT NULL)')
        versions = connection.execute('SELECT version, checksum FROM eval_schema_migration ORDER BY version').fetchall()
        expected = [(1, CHECKSUM_V1), (2, CHECKSUM_V2), (3, CHECKSUM_V3)]
        if versions != expected[:len(versions)]:
            raise ValueError('unsupported or modified evaluation schema')
        if not versions:
            connection.execute(DDL_V1)
            connection.execute('INSERT INTO eval_schema_migration VALUES (1, ?)', [CHECKSUM_V1])
        if len(versions) < 2:
            connection.execute(DDL_V2)
            connection.execute('INSERT INTO eval_schema_migration VALUES (2, ?)', [CHECKSUM_V2])
        if len(versions) < 3:
            connection.execute(DDL_V3)
            connection.execute('INSERT INTO eval_schema_migration VALUES (3, ?)', [CHECKSUM_V3])
        connection.execute('COMMIT')
    except BaseException:
        connection.execute('ROLLBACK')
        raise
