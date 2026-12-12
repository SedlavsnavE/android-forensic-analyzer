"""Servicio de parseo: integridad primero, BD del caso y custodia."""

import json

import pytest
from tests.conftest import make_writable
from tests.fakes import SERIAL, FakeAdb, default_responses

from afa.acquisition.adb_acquisition import acquire_logical
from afa.core.case_service import CaseSession
from afa.core.errors import IntegrityError
from afa.core.models import CustodyAction
from afa.core.parse_service import latest_run_summary, load_records, parse_evidence
from afa.parsers.models import DeviceInfo, InstalledApp, SystemInfo
from afa.tools.adb import AdbClient

ACTOR = "Investigador Demo"


def _adquirir(sesion: CaseSession) -> str:
    res = acquire_logical(sesion, AdbClient(FakeAdb(responses=default_responses())), SERIAL, ACTOR)
    return res.evidence.evidence_id


def test_parseo_completo(sesion: CaseSession) -> None:
    evidence_id = _adquirir(sesion)
    res = parse_evidence(sesion, evidence_id, ACTOR)

    assert res.counts["contact"] == 2
    assert res.contact_numbers == 2
    assert res.counts["call"] == 3
    assert "sms" not in res.counts  # SMS denegado en la adquisición: no se inventan registros
    assert res.counts["app"] == 5
    assert res.counts["device_info"] == 1

    apps = {a.package: a for a in load_records(sesion, "app") if isinstance(a, InstalledApp)}
    assert apps["com.example.demo"].is_system is False
    assert apps["com.example.demo"].installer == "com.android.vending"
    assert apps["com.android.settings"].is_system is True

    (info,) = load_records(sesion, "device_info")
    assert isinstance(info, DeviceInfo)
    assert info.model == "DemoPhone 1"
    assert info.serial == SERIAL
    assert info.installed_apps == 5
    assert info.storage_total_bytes == 115000000 * 1024
    (sistema,) = load_records(sesion, "system_info")
    assert isinstance(sistema, SystemInfo)
    assert sistema.timezone == "Europe/Madrid"
    assert sistema.battery_level_percent == 80

    ultimo = sesion.custody_events()[-1]
    assert ultimo.action is CustodyAction.ANALYSIS_RUN
    assert ultimo.details["counts"]["call"] == 3
    resumen = latest_run_summary(sesion, evidence_id)
    assert resumen is not None and resumen["device_timezone"] == "Europe/Madrid"

    # Cada registro guarda la fuente: ruta relativa al caso y hash del archivo
    fila = sesion.db.execute(
        "SELECT s.path, s.sha256, s.parser FROM artifact_records r "
        "JOIN parsed_sources s ON r.source_id = s.source_id WHERE r.kind = 'call' LIMIT 1"
    ).fetchone()
    assert fila[0] == f"evidence/{evidence_id}/raw/call_log.stdout"
    assert len(fila[1]) == 64 and fila[2] == "adb_content_query"


def test_reparseo_usa_ultima_ejecucion(sesion: CaseSession) -> None:
    evidence_id = _adquirir(sesion)
    parse_evidence(sesion, evidence_id, ACTOR)
    parse_evidence(sesion, evidence_id, ACTOR)
    assert len(load_records(sesion, "call")) == 3


def test_integridad_bloquea_el_analisis(sesion: CaseSession) -> None:
    evidence_id = _adquirir(sesion)
    raw = sesion.evidence_root(sesion.get_evidence(evidence_id)) / "raw"
    make_writable(raw)
    (raw / "call_log.stdout").write_bytes(b"Row: 0 _id=1, number=manipulado\n")
    with pytest.raises(IntegrityError, match="bloqueado"):
        parse_evidence(sesion, evidence_id, ACTOR)
    assert load_records(sesion, "call") == []
    acciones = [e.action for e in sesion.custody_events()]
    assert CustodyAction.INTEGRITY_FAILED in acciones
    assert CustodyAction.ANALYSIS_RUN not in acciones


def test_cli_parse(sesion: CaseSession, capsys: pytest.CaptureFixture[str]) -> None:
    from afa import cli

    evidence_id = _adquirir(sesion)
    carpeta = sesion.case_dir
    sesion.close()
    codigo = cli.main(["--json", "parse", "--case-dir", str(carpeta), "--investigator", ACTOR])
    assert codigo == 0
    salida = json.loads(capsys.readouterr().out)
    assert salida[evidence_id]["counts"]["call"] == 3
