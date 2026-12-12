"""Servicio de análisis: integridad, persistencia, custodia y CLI (datos sintéticos)."""

import json
from pathlib import Path

import pytest
from tests.conftest import make_writable
from tests.fakes import SERIAL, FakeAdb, default_responses

from afa.acquisition.adb_acquisition import acquire_logical
from afa.analysis.config import AnalysisConfig
from afa.analysis.timeline import TimelineKind
from afa.core.analysis_service import (
    latest_analysis_id,
    load_analysis_summary,
    load_dataset,
    load_findings,
    load_timeline,
    run_analysis,
)
from afa.core.case_service import CaseSession
from afa.core.errors import AFAError, IntegrityError
from afa.core.models import CustodyAction
from afa.core.parse_service import parse_evidence
from afa.database import schema
from afa.tools.adb import AdbClient

ACTOR = "Investigador Demo"


def _preparar(sesion: CaseSession) -> str:
    res = acquire_logical(sesion, AdbClient(FakeAdb(responses=default_responses())), SERIAL, ACTOR)
    parse_evidence(sesion, res.evidence.evidence_id, ACTOR)
    return res.evidence.evidence_id


def test_esquema_v3() -> None:
    assert schema.SCHEMA_VERSION == 3


def test_dataset_con_fuentes(sesion: CaseSession) -> None:
    evidence_id = _preparar(sesion)
    ds, runs = load_dataset(sesion)
    assert list(runs) == [evidence_id]
    assert len(ds.calls) == 3 and len(ds.contacts) == 2 and len(ds.apps) == 5
    llamada = ds.calls[0]
    assert llamada.refs[0].path.endswith("raw/call_log.stdout")
    assert len(llamada.refs[0].sha256) == 64
    # Las apps consolidadas se respaldan con los archivos de sus fuentes
    assert all(a.refs for a in ds.apps)
    assert ds.system and ds.system[0].refs
    assert ds.timezone_name == "Europe/Madrid"
    assert ds.reference_time is not None


def test_analisis_completo(sesion: CaseSession) -> None:
    evidence_id = _preparar(sesion)
    res = run_analysis(sesion, ACTOR)
    assert res.analysis_id == latest_analysis_id(sesion)
    assert res.parse_runs and evidence_id in res.parse_runs

    hallazgos = load_findings(sesion)
    assert len(hallazgos) == len(res.result.findings) > 0
    assert {h.rule_id for h in hallazgos} >= {"depuracion_usb_activa"}
    for h in hallazgos:
        for sop in h.support:
            assert sop.evidence_id == evidence_id and len(sop.sha256) == 64

    eventos = load_timeline(sesion)
    assert len(eventos) == len(res.result.timeline)
    assert [e.timestamp_utc for e in eventos] == sorted(e.timestamp_utc for e in eventos)
    llamadas = load_timeline(sesion, kinds=[TimelineKind.CALL])
    assert len(llamadas) == 3

    resumen = load_analysis_summary(sesion)
    assert resumen["summary"]["findings"] == len(hallazgos)
    assert resumen["statistics"]["totals"]["calls"] == 3
    assert resumen["config"]["recent_days"] == 30

    acciones = [e.action for e in sesion.custody_events()]
    assert acciones[-2:] == [CustodyAction.ANALYSIS_RUN, CustodyAction.FINDING_CREATED]
    ultimo = sesion.custody_events()[-1]
    assert ultimo.details["count"] == len(hallazgos)
    assert len(ultimo.details["findings_sha256"]) == 64
    assert sesion.verify_custody(ACTOR).valid


def test_plan_adb_lee_depuracion_y_desarrollador(sesion: CaseSession) -> None:
    from afa.acquisition.adb_acquisition import PLAN

    pasos = {p.name: p.argv for p in PLAN}
    assert pasos["adb_enabled"] == ("settings", "get", "global", "adb_enabled")
    assert pasos["development_settings"][-1] == "development_settings_enabled"
    _preparar(sesion)
    ds, _ = load_dataset(sesion)
    assert ds.prop_value("settings_global", "adb_enabled") == "1"
    assert ds.prop_value("settings_global", "development_settings_enabled") == "1"
    res = run_analysis(sesion, ACTOR)
    por_regla = {h.rule_id: h for h in res.result.findings}
    usb = por_regla["depuracion_usb_activa"]
    assert usb.certainty.value == "fact"
    assert usb.support[0].source_path.endswith("adb_enabled.stdout")
    assert "opciones_desarrollador_activas" in por_regla


def test_configuracion_se_guarda(sesion: CaseSession) -> None:
    _preparar(sesion)
    run_analysis(sesion, ACTOR, AnalysisConfig(disabled_rules=("depuracion_usb_activa",)))
    assert "depuracion_usb_activa" not in {h.rule_id for h in load_findings(sesion)}
    assert load_analysis_summary(sesion)["config"]["disabled_rules"] == ["depuracion_usb_activa"]


def test_sin_parseo_no_hay_analisis(sesion: CaseSession) -> None:
    with pytest.raises(AFAError, match="parse"):
        run_analysis(sesion, ACTOR)
    with pytest.raises(AFAError, match="analyze"):
        load_findings(sesion)


def test_integridad_bloquea_el_analisis(sesion: CaseSession) -> None:
    evidence_id = _preparar(sesion)
    raw = sesion.evidence_root(sesion.get_evidence(evidence_id)) / "raw"
    make_writable(raw)
    (raw / "call_log.stdout").write_bytes(b"manipulado")
    with pytest.raises(IntegrityError, match="bloqueado"):
        run_analysis(sesion, ACTOR)
    assert latest_analysis_id(sesion) is None
    assert CustodyAction.FINDING_CREATED not in [e.action for e in sesion.custody_events()]


def test_cli_analyze(
    sesion: CaseSession, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    from afa import cli

    _preparar(sesion)
    carpeta = sesion.case_dir
    sesion.close()
    cfg = tmp_path / "umbrales.json"
    cfg.write_text(json.dumps({"long_call_seconds": 60}), encoding="utf-8")
    codigo = cli.main(
        ["--json", "analyze", str(carpeta), "--investigator", ACTOR, "--config", str(cfg)]
    )
    assert codigo == 0
    salida = json.loads(capsys.readouterr().out)
    assert set(salida["by_severity"]) == {"info", "bajo", "medio", "alto"}
    assert salida["findings"] == sum(salida["by_severity"].values())
    assert salida["totals"]["calls"] == 3
    # Sin carpeta de caso
    assert cli.main(["analyze", "--investigator", ACTOR]) == 1
