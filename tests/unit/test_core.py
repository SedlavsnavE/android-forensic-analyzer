"""Configuración, modelos y esquema de base de datos."""

import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from afa.core.config import ENV_CASES_DIR, cases_dir, iso_utc, parse_iso_utc
from afa.core.errors import ConfigError, DatabaseError
from afa.core.models import Case, Certainty, EvidenceType, HashSet
from afa.database import schema


def test_cases_dir_por_variable_de_entorno(tmp_path: Path) -> None:
    assert cases_dir({ENV_CASES_DIR: str(tmp_path)}) == tmp_path


def test_cases_dir_por_defecto_fuera_del_repo() -> None:
    ruta = cases_dir({})
    assert ruta.name == "cases"
    assert ruta.parent.name == "AFA"
    raiz_repo = Path(__file__).resolve().parents[2]
    assert not ruta.is_relative_to(raiz_repo)


def test_cases_dir_relativo_rechazado() -> None:
    with pytest.raises(ConfigError):
        cases_dir({ENV_CASES_DIR: "relativa/casos"})


def test_iso_utc_ida_y_vuelta() -> None:
    momento = datetime(2026, 12, 12, 5, 30, 0, 123456, tzinfo=UTC)
    texto = iso_utc(momento)
    assert texto == "2026-12-12T05:30:00.123456Z"
    assert parse_iso_utc(texto) == momento
    with pytest.raises(ValueError):
        iso_utc(datetime(2026, 1, 1))


def test_case_valida_campos() -> None:
    caso = Case(
        case_number=" AFA-1 ",
        name="Nombre",
        investigator="Inv",
        analysis_date=date(2026, 12, 12),
        evidence_type=EvidenceType.OTHER,
    )
    assert caso.case_number == "AFA-1"
    assert len(caso.case_id) == 32
    with pytest.raises(ValidationError):
        Case(
            case_number="",
            name="x",
            investigator="y",
            analysis_date=date(2026, 12, 12),
            evidence_type=EvidenceType.OTHER,
        )


def test_hashset_rechaza_sha256_invalido() -> None:
    with pytest.raises(ValidationError):
        HashSet(sha256="xyz", md5="a", sha1="b", size=0)


def test_certainty() -> None:
    assert {c.value for c in Certainty} == {"fact", "inference", "suspicion"}


def test_esquema_versionado(tmp_path: Path) -> None:
    db = tmp_path / "case.db"
    conn = schema.connect(db, create=True)
    assert schema.schema_version(conn) == schema.SCHEMA_VERSION
    tablas = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"cases", "evidence", "custody_events", "integrity_checks"} <= tablas
    conn.close()
    # Reabrir no vuelve a migrar
    conn = schema.connect(db)
    assert schema.schema_version(conn) == schema.SCHEMA_VERSION
    conn.close()


def test_esquema_futuro_rechazado(tmp_path: Path) -> None:
    db = tmp_path / "case.db"
    c = sqlite3.connect(db)
    c.execute(f"PRAGMA user_version = {schema.SCHEMA_VERSION + 1}")
    c.close()
    with pytest.raises(DatabaseError):
        schema.connect(db)


def test_bd_inexistente(tmp_path: Path) -> None:
    with pytest.raises(DatabaseError):
        schema.connect(tmp_path / "no.db")
