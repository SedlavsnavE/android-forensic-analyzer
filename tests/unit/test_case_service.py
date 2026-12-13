"""Servicio de casos: crear, registrar evidencia, verificar e inspeccionar la custodia."""

import json
import sqlite3
from pathlib import Path

import pytest
from tests.conftest import make_writable

from afa.core.case_service import DB_NAME, CaseService, CaseSession, safe_name
from afa.core.errors import EvidenceError, IntegrityError
from afa.core.models import CustodyAction, EvidenceType, VerificationStatus
from afa.integrity.hashing import hash_file
from afa.integrity.manifest import MANIFEST_NAME
from afa.integrity.readonly import is_read_only

ACTOR = "Investigador Demo"


def _acciones(sesion: CaseSession) -> list[CustodyAction]:
    return [e.action for e in sesion.custody_events()]


def test_crear_caso(sesion: CaseSession, servicio: CaseService) -> None:
    carpeta = sesion.case_dir
    assert carpeta.parent == servicio.cases_root
    assert carpeta.name.startswith("AFA-2026-001_")
    for sub in ("logs", "evidence", "reports", "work"):
        assert (carpeta / sub).is_dir()
    assert (carpeta / DB_NAME).is_file()
    assert sesion.case.investigator == ACTOR
    assert _acciones(sesion) == [CustodyAction.CASE_CREATED]
    assert servicio.list_cases() == [carpeta]


def test_safe_name() -> None:
    assert safe_name('AFA:2026/001 "x"') == "AFA_2026_001_x"
    assert safe_name("...") == "caso"


def test_registrar_archivo_preserva_original(sesion: CaseSession, archivo_sintetico: Path) -> None:
    antes = hash_file(archivo_sintetico)
    mtime = archivo_sintetico.stat().st_mtime_ns

    ev = sesion.register_evidence(
        archivo_sintetico, label="vCard demo", evidence_type=EvidenceType.OTHER, actor=ACTOR
    )

    # El original no cambia
    assert hash_file(archivo_sintetico) == antes
    assert archivo_sintetico.stat().st_mtime_ns == mtime
    assert not is_read_only(archivo_sintetico)
    # La evidencia registra los tres hashes del archivo
    assert (ev.sha256, ev.md5, ev.sha1) == (antes.sha256, antes.md5, antes.sha1)
    assert not ev.is_directory
    assert ev.file_count == 1
    assert ev.stored_path == f"evidence/{ev.evidence_id}"
    # Copia y manifiesto en solo lectura
    raiz = sesion.evidence_root(ev)
    copia = raiz / "raw" / archivo_sintetico.name
    assert hash_file(copia).sha256 == antes.sha256
    assert is_read_only(copia)
    assert is_read_only(raiz / MANIFEST_NAME)
    # Persistencia y custodia
    assert sesion.get_evidence(ev.evidence_id) == ev
    assert _acciones(sesion) == [
        CustodyAction.CASE_CREATED,
        CustodyAction.HASH_COMPUTED,
        CustodyAction.EVIDENCE_IMPORTED,
        CustodyAction.HASH_COMPUTED,
    ]


def test_registrar_carpeta(sesion: CaseSession, extraccion_sintetica: Path) -> None:
    ev = sesion.register_evidence(
        extraccion_sintetica,
        label="Extracción demo",
        evidence_type=EvidenceType.ANDROIDQF_EXTRACTION,
        actor=ACTOR,
        source_commands={"raw/extraccion_demo/raw/getprop.txt": "adb shell getprop"},
    )
    assert ev.is_directory
    assert ev.file_count == 3
    assert ev.sha256 == ev.manifest_sha256
    assert ev.md5 is None
    manifiesto = json.loads((sesion.evidence_root(ev) / MANIFEST_NAME).read_text(encoding="utf-8"))
    rutas = {f["path"]: f for f in manifiesto["files"]}
    assert set(rutas) == {
        "raw/extraccion_demo/info.json",
        "raw/extraccion_demo/raw/getprop.txt",
        "raw/extraccion_demo/raw/packages.txt",
    }
    assert rutas["raw/extraccion_demo/raw/getprop.txt"]["source_command"] == "adb shell getprop"


def test_verificacion_ok(sesion: CaseSession, extraccion_sintetica: Path) -> None:
    ev = sesion.register_evidence(
        extraccion_sintetica, label="e", evidence_type=EvidenceType.OTHER, actor=ACTOR
    )
    reporte = sesion.verify_evidence(ev.evidence_id, ACTOR)
    assert reporte.ok
    assert reporte.count(VerificationStatus.OK) == 3
    assert _acciones(sesion)[-1] is CustodyAction.INTEGRITY_VERIFIED
    historial = sesion.integrity_history(ev.evidence_id)
    assert historial[-1]["result"] == "OK"


def test_detecta_manipulacion_de_archivo(sesion: CaseSession, extraccion_sintetica: Path) -> None:
    ev = sesion.register_evidence(
        extraccion_sintetica, label="e", evidence_type=EvidenceType.OTHER, actor=ACTOR
    )
    raw = sesion.evidence_root(ev) / "raw"
    objetivo = raw / "extraccion_demo" / "raw" / "getprop.txt"
    make_writable(raw)
    objetivo.write_text("[ro.product.model]: [Manipulado]\n", encoding="utf-8")
    (raw / "extraccion_demo" / "plantado.txt").write_text("x", encoding="utf-8")

    reporte = sesion.verify_evidence(ev.evidence_id, ACTOR)
    assert not reporte.ok
    estados = {f.path: f.status for f in reporte.files}
    assert estados["raw/extraccion_demo/raw/getprop.txt"] is VerificationStatus.MODIFIED
    assert estados["raw/extraccion_demo/plantado.txt"] is VerificationStatus.UNEXPECTED
    ultimo = sesion.custody_events()[-1]
    assert ultimo.action is CustodyAction.INTEGRITY_FAILED
    assert ultimo.details["result"] == "FAILED"
    assert sesion.integrity_history(ev.evidence_id)[-1]["result"] == "FAILED"
    # El original sigue intacto
    original = extraccion_sintetica / "raw" / "getprop.txt"
    assert "DemoBrand" in original.read_text(encoding="utf-8")


def test_detecta_archivo_borrado(sesion: CaseSession, archivo_sintetico: Path) -> None:
    ev = sesion.register_evidence(
        archivo_sintetico, label="a", evidence_type=EvidenceType.OTHER, actor=ACTOR
    )
    copia = sesion.evidence_root(ev) / "raw" / archivo_sintetico.name
    make_writable(copia.parent)  # en Linux borrar exige escritura en raw/
    copia.unlink()
    reporte = sesion.verify_evidence(ev.evidence_id, ACTOR)
    assert [f.status for f in reporte.files] == [VerificationStatus.MISSING]


def test_manifiesto_borrado(sesion: CaseSession, archivo_sintetico: Path) -> None:
    ev = sesion.register_evidence(
        archivo_sintetico, label="a", evidence_type=EvidenceType.OTHER, actor=ACTOR
    )
    manifiesto = sesion.evidence_root(ev) / MANIFEST_NAME
    make_writable(manifiesto)
    manifiesto.unlink()
    with pytest.raises(IntegrityError):
        sesion.verify_evidence(ev.evidence_id, ACTOR)
    assert _acciones(sesion)[-1] is CustodyAction.INTEGRITY_FAILED


def test_evidencia_inexistente_o_dentro_del_caso(sesion: CaseSession, tmp_path: Path) -> None:
    with pytest.raises(EvidenceError):
        sesion.register_evidence(
            tmp_path / "no_existe", label="x", evidence_type=EvidenceType.OTHER, actor=ACTOR
        )
    with pytest.raises(EvidenceError):
        sesion.register_evidence(
            sesion.case_dir / "logs", label="x", evidence_type=EvidenceType.OTHER, actor=ACTOR
        )


def test_hash_de_evidencia_inmutable_en_bd(sesion: CaseSession, archivo_sintetico: Path) -> None:
    ev = sesion.register_evidence(
        archivo_sintetico, label="a", evidence_type=EvidenceType.OTHER, actor=ACTOR
    )
    conn = sqlite3.connect(sesion.case_dir / DB_NAME)
    try:
        with pytest.raises(sqlite3.DatabaseError, match="inmutable"):
            conn.execute(
                "UPDATE evidence SET sha256 = ? WHERE evidence_id = ?", ("0" * 64, ev.evidence_id)
            )
        with pytest.raises(sqlite3.DatabaseError, match="no se borran"):
            conn.execute("DELETE FROM evidence")
    finally:
        conn.close()


def test_cadena_de_custodia_valida_y_manipulada(
    sesion: CaseSession, archivo_sintetico: Path
) -> None:
    sesion.register_evidence(
        archivo_sintetico, label="a", evidence_type=EvidenceType.OTHER, actor=ACTOR
    )
    assert sesion.verify_custody(ACTOR).valid
    assert _acciones(sesion)[-1] is CustodyAction.CUSTODY_VERIFIED

    conn = sqlite3.connect(sesion.case_dir / DB_NAME)
    try:
        conn.execute("DROP TRIGGER custody_events_no_update")
        conn.execute("UPDATE custody_events SET actor = 'Impostor' WHERE seq = 2")
        conn.commit()
    finally:
        conn.close()

    total = len(sesion.custody_events())
    resultado = sesion.verify_custody(ACTOR)
    assert not resultado.valid
    assert resultado.first_invalid_seq == 2
    assert len(sesion.custody_events()) == total  # no se encadena sobre una cadena rota


def test_reabrir_caso_y_log(servicio: CaseService, archivo_sintetico: Path) -> None:
    with servicio.create_case(
        case_number="AFA-2",
        name="Reapertura",
        investigator=ACTOR,
        evidence_type=EvidenceType.OTHER,
    ) as s:
        carpeta = s.case_dir
        ev = s.register_evidence(
            archivo_sintetico, label="a", evidence_type=EvidenceType.OTHER, actor=ACTOR
        )

    with servicio.open_case(carpeta, ACTOR) as s2:
        assert s2.case.case_number == "AFA-2"
        assert [e.evidence_id for e in s2.list_evidence()] == [ev.evidence_id]
        assert _acciones(s2)[-1] is CustodyAction.CASE_OPENED
        assert all(r.ok for r in s2.verify_all_evidence(ACTOR))
        assert s2.verify_custody(ACTOR).valid

    log = (carpeta / "logs" / "afa.log").read_text(encoding="utf-8")
    assert "CASE_CREATED" in log
    assert "EVIDENCE_IMPORTED" in log
    assert "INTEGRITY_VERIFIED" in log


def test_copia_distinta_del_original_aborta(
    sesion: CaseSession, archivo_sintetico: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Si el hash de la copia no coincide con el del original, no se registra la evidencia."""
    from afa.core import case_service
    from afa.core.models import HashSet

    real = case_service.hash_file

    def hash_alterado(path: Path) -> HashSet:
        h = real(path)
        return h.model_copy(update={"sha256": "f" * 64})

    monkeypatch.setattr(case_service, "hash_file", hash_alterado)
    with pytest.raises(IntegrityError, match="no coincide"):
        sesion.register_evidence(
            archivo_sintetico, label="a", evidence_type=EvidenceType.OTHER, actor=ACTOR
        )
    assert sesion.list_evidence() == []
    ultimo = sesion.custody_events()[-1]
    assert ultimo.action is CustodyAction.INTEGRITY_FAILED
    assert ultimo.details["stage"] == "copy"


def test_peek_y_apertura_sin_registro(sesion: CaseSession) -> None:
    from afa.core.case_service import CaseService
    from afa.core.errors import CaseError

    caso = CaseService.peek_case(sesion.case_dir)
    assert caso.case_number == "AFA-2026-001"
    antes = len(sesion.custody_events())
    servicio = CaseService(sesion.case_dir.parent)
    with servicio.open_case(sesion.case_dir, "Tarea", record_open=False) as otra:
        otra.log.info("desde la tarea")
        assert len(otra.custody_events()) == antes
    sesion.log.info("desde la interfaz")  # el handler compartido sigue vivo
    lineas = (sesion.case_dir / "logs" / "afa.log").read_text(encoding="utf-8").splitlines()
    assert sum("desde la tarea" in ln for ln in lineas) == 1  # sin duplicados
    assert any("desde la interfaz" in ln for ln in lineas)
    with pytest.raises(CaseError):
        CaseService.peek_case(sesion.case_dir / "logs")
