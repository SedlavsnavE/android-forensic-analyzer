"""Esquema SQLite por caso, versionado con ``PRAGMA user_version``.

Las tablas ``custody_events`` e ``integrity_checks`` son *append-only*: los triggers
impiden ``UPDATE`` y ``DELETE``. Esto evita errores y manipulaciones casuales; la
detección de manipulaciones deliberadas la aporta el encadenamiento por hash.
"""

import sqlite3
from pathlib import Path

from afa.core.errors import DatabaseError

SCHEMA_VERSION = 3

_DDL_V1 = """
CREATE TABLE cases (
    case_id        TEXT PRIMARY KEY,
    case_number    TEXT NOT NULL UNIQUE,
    name           TEXT NOT NULL,
    investigator   TEXT NOT NULL,
    analysis_date  TEXT NOT NULL,
    evidence_type  TEXT NOT NULL,
    description    TEXT NOT NULL DEFAULT '',
    observations   TEXT NOT NULL DEFAULT '',
    created_utc    TEXT NOT NULL
);

CREATE TABLE evidence (
    evidence_id        TEXT PRIMARY KEY,
    case_id            TEXT NOT NULL REFERENCES cases(case_id),
    label              TEXT NOT NULL,
    evidence_type      TEXT NOT NULL,
    original_path      TEXT NOT NULL,
    stored_path        TEXT NOT NULL UNIQUE,
    is_directory       INTEGER NOT NULL CHECK (is_directory IN (0, 1)),
    file_count         INTEGER NOT NULL,
    total_size         INTEGER NOT NULL,
    sha256             TEXT NOT NULL,
    manifest_sha256    TEXT NOT NULL,
    md5                TEXT,
    sha1               TEXT,
    acquired_utc       TEXT NOT NULL,
    hashed_utc         TEXT NOT NULL,
    source_description TEXT NOT NULL DEFAULT ''
);

CREATE TABLE custody_events (
    seq           INTEGER PRIMARY KEY,
    event_id      TEXT NOT NULL UNIQUE,
    timestamp_utc TEXT NOT NULL,
    case_id       TEXT NOT NULL,
    actor         TEXT NOT NULL,
    action        TEXT NOT NULL,
    evidence_id   TEXT,
    details       TEXT NOT NULL,
    prev_hash     TEXT NOT NULL,
    entry_hash    TEXT NOT NULL UNIQUE
);

CREATE TABLE integrity_checks (
    check_id        INTEGER PRIMARY KEY,
    evidence_id     TEXT NOT NULL REFERENCES evidence(evidence_id),
    verified_utc    TEXT NOT NULL,
    actor           TEXT NOT NULL,
    result          TEXT NOT NULL CHECK (result IN ('OK', 'FAILED')),
    manifest_intact INTEGER NOT NULL,
    summary         TEXT NOT NULL
);

CREATE TRIGGER custody_events_no_update BEFORE UPDATE ON custody_events
BEGIN SELECT RAISE(ABORT, 'custody_events es append-only'); END;

CREATE TRIGGER custody_events_no_delete BEFORE DELETE ON custody_events
BEGIN SELECT RAISE(ABORT, 'custody_events es append-only'); END;

CREATE TRIGGER integrity_checks_no_update BEFORE UPDATE ON integrity_checks
BEGIN SELECT RAISE(ABORT, 'integrity_checks es append-only'); END;

CREATE TRIGGER integrity_checks_no_delete BEFORE DELETE ON integrity_checks
BEGIN SELECT RAISE(ABORT, 'integrity_checks es append-only'); END;

CREATE TRIGGER evidence_no_delete BEFORE DELETE ON evidence
BEGIN SELECT RAISE(ABORT, 'las evidencias no se borran'); END;

CREATE TRIGGER evidence_hash_immutable
BEFORE UPDATE OF sha256, manifest_sha256, md5, sha1, stored_path ON evidence
BEGIN SELECT RAISE(ABORT, 'el hash de una evidencia es inmutable'); END;
"""

# v2 (Fase 7): resultados de parseo con referencia a evidencia y archivo fuente.
_DDL_V2 = """
CREATE TABLE parse_runs (
    run_id        INTEGER PRIMARY KEY,
    evidence_id   TEXT NOT NULL REFERENCES evidence(evidence_id),
    started_utc   TEXT NOT NULL,
    finished_utc  TEXT NOT NULL,
    actor         TEXT NOT NULL,
    summary       TEXT NOT NULL
);

CREATE TABLE parsed_sources (
    source_id      INTEGER PRIMARY KEY,
    run_id         INTEGER NOT NULL REFERENCES parse_runs(run_id),
    evidence_id    TEXT NOT NULL REFERENCES evidence(evidence_id),
    path           TEXT NOT NULL,
    sha256         TEXT NOT NULL,
    size           INTEGER NOT NULL,
    parser         TEXT NOT NULL,
    parser_version TEXT NOT NULL,
    format         TEXT NOT NULL,
    records        INTEGER NOT NULL,
    errors         TEXT NOT NULL,
    warnings       TEXT NOT NULL
);

CREATE TABLE artifact_records (
    record_id   INTEGER PRIMARY KEY,
    run_id      INTEGER NOT NULL REFERENCES parse_runs(run_id),
    evidence_id TEXT NOT NULL REFERENCES evidence(evidence_id),
    source_id   INTEGER REFERENCES parsed_sources(source_id),
    kind        TEXT NOT NULL,
    certainty   TEXT NOT NULL,
    ts_utc      TEXT,
    lookup_key  TEXT,
    data        TEXT NOT NULL
);

CREATE INDEX artifact_records_kind ON artifact_records(run_id, kind);
CREATE INDEX artifact_records_key ON artifact_records(lookup_key);
"""

# v3 (Fase 8): ejecuciones de análisis, hallazgos y línea temporal.
_DDL_V3 = """
CREATE TABLE analysis_runs (
    analysis_id   INTEGER PRIMARY KEY,
    started_utc   TEXT NOT NULL,
    finished_utc  TEXT NOT NULL,
    actor         TEXT NOT NULL,
    parse_runs    TEXT NOT NULL,
    config        TEXT NOT NULL,
    statistics    TEXT NOT NULL,
    summary       TEXT NOT NULL
);

CREATE TABLE findings (
    analysis_id  INTEGER NOT NULL REFERENCES analysis_runs(analysis_id),
    finding_id   TEXT NOT NULL,
    rule_id      TEXT NOT NULL,
    severity     TEXT NOT NULL CHECK (severity IN ('info', 'bajo', 'medio', 'alto')),
    certainty    TEXT NOT NULL CHECK (certainty IN ('fact', 'inference', 'suspicion')),
    title        TEXT NOT NULL,
    subject      TEXT,
    data         TEXT NOT NULL,
    PRIMARY KEY (analysis_id, finding_id)
);

CREATE TABLE timeline_events (
    event_id      INTEGER PRIMARY KEY,
    analysis_id   INTEGER NOT NULL REFERENCES analysis_runs(analysis_id),
    ts_utc        TEXT NOT NULL,
    kind          TEXT NOT NULL,
    certainty     TEXT NOT NULL,
    evidence_id   TEXT,
    data          TEXT NOT NULL
);

CREATE INDEX findings_rule ON findings(analysis_id, rule_id);
CREATE INDEX timeline_ts ON timeline_events(analysis_id, ts_utc);
CREATE INDEX timeline_kind ON timeline_events(analysis_id, kind);
"""

# Migraciones: versión destino -> DDL que lleva desde la anterior.
_MIGRATIONS: dict[int, str] = {1: _DDL_V1, 2: _DDL_V2, 3: _DDL_V3}


def connect(db_path: Path, *, create: bool = False) -> sqlite3.Connection:
    """Abre (y si ``create`` crea o migra) la base de datos de un caso."""
    if not create and not db_path.is_file():
        raise DatabaseError(f"No existe la base de datos del caso: {db_path}")
    try:
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = DELETE")
        _migrate(conn)
    except sqlite3.DatabaseError as exc:
        raise DatabaseError(f"Base de datos del caso inválida {db_path}: {exc}") from exc
    return conn


def schema_version(conn: sqlite3.Connection) -> int:
    """Versión del esquema almacenada en la base de datos."""
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _migrate(conn: sqlite3.Connection) -> None:
    actual = schema_version(conn)
    if actual > SCHEMA_VERSION:
        conn.close()
        raise DatabaseError(f"Esquema v{actual} más reciente que el soportado (v{SCHEMA_VERSION})")
    for version in range(actual + 1, SCHEMA_VERSION + 1):
        script = f"BEGIN;\n{_MIGRATIONS[version]}\nPRAGMA user_version = {version};\nCOMMIT;"
        conn.executescript(script)
