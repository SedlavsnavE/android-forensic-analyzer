"""Cadena de custodia encadenada por hash y tablas append-only."""

import itertools
import sqlite3
from pathlib import Path

import pytest

from afa.core.models import CustodyAction
from afa.database import schema
from afa.database.repositories import CustodyRepository
from afa.integrity.custody import GENESIS_HASH, verify_chain


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    c = schema.connect(tmp_path / "case.db", create=True)
    yield c  # type: ignore[misc]
    c.close()


def _poblar(conn: sqlite3.Connection, n: int = 4) -> CustodyRepository:
    repo = CustodyRepository(conn, "caso-1")
    for i in range(n):
        repo.append("Investigador Demo", CustodyAction.NOTE, None, {"i": i, "texto": "ñandú"})
    return repo


def test_encadenamiento(conn: sqlite3.Connection) -> None:
    repo = _poblar(conn)
    eventos = repo.list_all()
    assert [e.seq for e in eventos] == [1, 2, 3, 4]
    assert eventos[0].prev_hash == GENESIS_HASH
    for anterior, actual in itertools.pairwise(eventos):
        assert actual.prev_hash == anterior.entry_hash
    resultado = verify_chain(eventos)
    assert resultado.valid
    assert resultado.event_count == 4


def test_cadena_vacia_es_valida() -> None:
    assert verify_chain([]).valid


def test_update_y_delete_bloqueados(conn: sqlite3.Connection) -> None:
    _poblar(conn)
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        conn.execute("UPDATE custody_events SET actor = 'otro' WHERE seq = 2")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        conn.execute("DELETE FROM custody_events WHERE seq = 2")


def _sin_triggers(conn: sqlite3.Connection) -> None:
    """Simula a un atacante con acceso directo al archivo SQLite."""
    conn.execute("DROP TRIGGER custody_events_no_update")
    conn.execute("DROP TRIGGER custody_events_no_delete")


def test_detecta_evento_modificado(conn: sqlite3.Connection) -> None:
    repo = _poblar(conn)
    _sin_triggers(conn)
    conn.execute("""UPDATE custody_events SET details = '{"i":99}' WHERE seq = 2""")
    resultado = verify_chain(repo.list_all())
    assert not resultado.valid
    assert resultado.first_invalid_seq == 2
    assert "modificado" in (resultado.reason or "")


def test_detecta_evento_borrado(conn: sqlite3.Connection) -> None:
    repo = _poblar(conn)
    _sin_triggers(conn)
    conn.execute("DELETE FROM custody_events WHERE seq = 3")
    resultado = verify_chain(repo.list_all())
    assert not resultado.valid
    assert resultado.first_invalid_seq == 4


def test_detecta_hash_recalculado_sin_reencadenar(conn: sqlite3.Connection) -> None:
    """Alterar un evento y su entry_hash rompe el enlace con el siguiente."""
    repo = _poblar(conn)
    _sin_triggers(conn)
    conn.execute("UPDATE custody_events SET entry_hash = ? WHERE seq = 2", ("f" * 64,))
    resultado = verify_chain(repo.list_all())
    assert not resultado.valid
    assert resultado.first_invalid_seq == 2


def test_actor_obligatorio(conn: sqlite3.Connection) -> None:
    from afa.core.errors import CustodyError

    with pytest.raises(CustodyError):
        CustodyRepository(conn, "caso-1").append("  ", CustodyAction.NOTE)
