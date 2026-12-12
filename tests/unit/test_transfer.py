"""Traslado verificado de un caso a otra carpeta de casos."""

import shutil
from pathlib import Path

import pytest
from tests.conftest import make_writable
from tests.unit.test_reporting import _generador

from afa.cli import main
from afa.core.case_service import CaseService
from afa.core.errors import CaseError
from afa.core.models import CustodyAction
from afa.core.transfer import remove_source, transfer_case, tree_digest, tree_hashes
from afa.integrity.readonly import is_read_only

ACTOR = "Perito Demo"


@pytest.fixture
def caso(tmp_path: Path) -> Path:
    return Path(_generador().generar_caso(tmp_path / "origen", tmp_path / "datos"))


def test_traslado_verificado_y_borrado(caso: Path, tmp_path: Path) -> None:
    antes = tree_hashes(caso)
    solo_lectura = sorted(r for r in antes if is_read_only(caso / r))
    assert solo_lectura  # raw/ y manifiestos

    res = transfer_case(caso, tmp_path / "destino", ACTOR)
    assert res.ok and res.files == len(antes)
    assert res.tree_sha256 == tree_digest(antes)
    assert res.destination == (tmp_path / "destino" / caso.name).resolve()
    # La copia conserva el solo lectura y los archivos de evidencia intactos.
    assert all(is_read_only(res.destination / r) for r in solo_lectura)
    assert tree_hashes(caso) == antes  # el origen no se tocó

    with CaseService(res.destination.parent).open_case(
        res.destination, ACTOR, record_open=False
    ) as s:
        eventos = [e for e in s.custody_events() if e.action is CustodyAction.CASE_TRANSFERRED]
        assert len(eventos) == 1
        assert eventos[0].details["tree_sha256"] == res.tree_sha256
        assert s.verify_custody(ACTOR).valid

    remove_source(res)
    assert not caso.exists()


def test_no_sobrescribe_ni_borra_si_no_coincide(caso: Path, tmp_path: Path) -> None:
    res = transfer_case(caso, tmp_path / "destino", ACTOR)
    with pytest.raises(CaseError, match="Ya existe"):
        transfer_case(caso, tmp_path / "destino", ACTOR)

    # Si el origen cambia tras copiar, no se borra.
    make_writable(caso)
    (caso / "nota.txt").write_text("cambio", encoding="utf-8")
    with pytest.raises(CaseError, match="cambió"):
        remove_source(res)
    assert caso.exists()

    with pytest.raises(CaseError, match="No es una carpeta de caso"):
        transfer_case(tmp_path, tmp_path / "otro", ACTOR)


def test_traslado_con_evidencia_manipulada(caso: Path, tmp_path: Path) -> None:
    make_writable(caso)
    sms = next(caso.glob("evidence/*/raw/sms.stdout"))
    sms.write_bytes(sms.read_bytes() + b"x")
    res = transfer_case(caso, tmp_path / "destino", ACTOR)
    assert not res.evidence_ok and not res.ok
    with pytest.raises(CaseError, match="no está verificado"):
        remove_source(res)
    assert caso.exists()


def test_cli_transfer(caso: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    destino = tmp_path / "destino"
    rc = main(
        [
            "--json",
            "transfer",
            str(caso),
            "--dest",
            str(destino),
            "--investigator",
            ACTOR,
            "--remove-source",
        ]
    )
    assert rc == 0
    salida = capsys.readouterr().out
    assert '"source_removed": true' in salida
    assert not caso.exists() and (destino / caso.name / "case.db").is_file()
    shutil.rmtree(destino, ignore_errors=True)
