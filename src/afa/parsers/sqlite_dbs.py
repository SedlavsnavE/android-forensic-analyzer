"""Parsers de bases de datos SQLite de Android (extracciones completas o con root).

* ``mmssms.db`` → tabla ``sms``.
* ``calllog.db`` (Android 7+) o ``contacts2.db`` antiguo → tabla ``calls``.
* ``contacts2.db`` → ``raw_contacts`` + ``data`` + ``mimetypes`` (números ``phone_v2``).

Se abren en modo ``ro`` + ``immutable`` (nunca se escribe ni se crea ``-wal``), se valida la
cabecera y se comprueban tablas y columnas antes de consultar, porque los esquemas
cambian según versión y fabricante. Las columnas ausentes se leen como ``NULL``.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from afa.parsers.base import BaseParser, ParseContext, ParseIssue
from afa.parsers.content_query import call_from_row, contacts_from_rows, sms_from_row
from afa.parsers.models import ArtifactRecord, RawValues

Result = tuple[list[ArtifactRecord], list[ParseIssue], list[ParseIssue]]
SQLITE_HEADER = b"SQLite format 3\x00"
PHONE_MIMETYPE = "vnd.android.cursor.item/phone_v2"


def is_sqlite(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return fh.read(16) == SQLITE_HEADER
    except OSError:
        return False


@contextmanager
def open_readonly(path: Path) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro&immutable=1", uri=True)
    try:
        yield conn
    finally:
        conn.close()


def tables(conn: sqlite3.Connection) -> set[str]:
    return {
        r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")
    }


def columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')}


def _select(
    conn: sqlite3.Connection, table: str, wanted: list[str], issues: list[ParseIssue]
) -> list[RawValues]:
    presentes = columns(conn, table)
    faltan = [c for c in wanted if c not in presentes]
    if faltan:
        issues.append(ParseIssue(location=table, message=f"columnas ausentes: {', '.join(faltan)}"))
    expr = ", ".join(f'"{c}"' if c in presentes else f'NULL AS "{c}"' for c in wanted)
    filas = conn.execute(f'SELECT {expr} FROM "{table}"')  # noqa: S608
    return [
        {c: None if v is None else str(v) for c, v in zip(wanted, f, strict=True)} for f in filas
    ]


def _wal_aviso(path: Path) -> list[ParseIssue]:
    extras = [s for s in ("-wal", "-journal") if path.with_name(path.name + s).exists()]
    if not extras:
        return []
    return [
        ParseIssue(
            message=f"existe {', '.join(extras)}: en modo inmutable no se aplican sus cambios "
            "pendientes; analícelo por separado"
        )
    ]


class SmsDbParser(BaseParser):
    name = "sqlite_mmssms"

    def detect_format(self, path: Path) -> str | None:
        if not is_sqlite(path):
            return None
        with open_readonly(path) as conn:
            return "sqlite_mmssms" if "sms" in tables(conn) and "threads" in tables(conn) else None

    def _parse(self, path: Path, fmt: str, ctx: ParseContext) -> Result:
        avisos = _wal_aviso(path)
        cols = ["_id", "thread_id", "address", "date", "date_sent", "read", "type", "body"]
        with open_readonly(path) as conn:
            filas = _select(conn, "sms", cols, avisos)
        registros: list[ArtifactRecord] = []
        for raw in filas:
            sms, aviso = sms_from_row(raw)
            registros.append(sms)
            if aviso:
                avisos.append(ParseIssue(location=f"sms _id={raw.get('_id')}", message=aviso))
        return registros, [], avisos


class CallLogDbParser(BaseParser):
    name = "sqlite_calllog"

    def detect_format(self, path: Path) -> str | None:
        if not is_sqlite(path):
            return None
        with open_readonly(path) as conn:
            return "sqlite_calls" if "calls" in tables(conn) else None

    def _parse(self, path: Path, fmt: str, ctx: ParseContext) -> Result:
        avisos = _wal_aviso(path)
        cols = ["_id", "number", "date", "duration", "type", "name"]
        with open_readonly(path) as conn:
            filas = _select(conn, "calls", cols, avisos)
        registros: list[ArtifactRecord] = []
        for raw in filas:
            llamada, aviso = call_from_row(raw)
            registros.append(llamada)
            if aviso:
                avisos.append(ParseIssue(location=f"calls _id={raw.get('_id')}", message=aviso))
        return registros, [], avisos


class ContactsDbParser(BaseParser):
    name = "sqlite_contacts2"

    def detect_format(self, path: Path) -> str | None:
        if not is_sqlite(path):
            return None
        with open_readonly(path) as conn:
            return (
                "sqlite_contacts2"
                if {"raw_contacts", "data", "mimetypes"} <= tables(conn)
                else None
            )

    def _parse(self, path: Path, fmt: str, ctx: ParseContext) -> Result:
        avisos = _wal_aviso(path)
        errores: list[ParseIssue] = []
        with open_readonly(path) as conn:
            necesarias = {
                "data": {"raw_contact_id", "mimetype_id", "data1"},
                "raw_contacts": {"_id", "contact_id"},
                "mimetypes": {"_id", "mimetype"},
            }
            for tabla, cols in necesarias.items():
                faltan = cols - columns(conn, tabla)
                if faltan:
                    errores.append(
                        ParseIssue(location=tabla, message=f"columnas ausentes: {sorted(faltan)}")
                    )
            if errores:
                return [], errores, avisos
            nombre = (
                "rc.display_name" if "display_name" in columns(conn, "raw_contacts") else "NULL"
            )
            d_cols = columns(conn, "data")
            d2 = "d.data2" if "data2" in d_cols else "NULL"
            d3 = "d.data3" if "data3" in d_cols else "NULL"
            consulta = (
                f"SELECT d._id, rc.contact_id, d.raw_contact_id, {nombre}, d.data1, {d2}, {d3} "  # noqa: S608
                "FROM data d JOIN mimetypes m ON d.mimetype_id = m._id "
                "JOIN raw_contacts rc ON d.raw_contact_id = rc._id "
                "WHERE m.mimetype = ? ORDER BY rc.contact_id, d._id"
            )
            claves = [
                "_id",
                "contact_id",
                "raw_contact_id",
                "display_name",
                "data1",
                "data2",
                "data3",
            ]
            filas = [
                (i, {k: None if v is None else str(v) for k, v in zip(claves, f, strict=True)})
                for i, f in enumerate(conn.execute(consulta, (PHONE_MIMETYPE,)))
            ]
        return list(contacts_from_rows(filas)), [], avisos
