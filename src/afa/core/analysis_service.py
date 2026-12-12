"""Servicio de análisis (etapa 4 del enunciado, segunda parte).

1. Verifica de nuevo la integridad de todas las evidencias y la cadena de custodia; si
   algo falla, el análisis se bloquea.
2. Carga los registros de la última ejecución de parseo de cada evidencia, con la ruta
   y el SHA-256 del archivo fuente de cada uno.
3. Ejecuta estadísticas, cruces, reglas de hallazgos y línea temporal (``afa.analysis``).
4. Guarda todo en la base de datos del caso y registra ``ANALYSIS_RUN`` y
   ``FINDING_CREATED`` en la cadena de custodia.
"""

import hashlib
import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from afa.analysis.config import AnalysisConfig
from afa.analysis.dataset import AcquisitionEvent, CaseDataset, CustodyEntry, Sourced, SourceRef
from afa.analysis.engine import AnalysisResult, analyze
from afa.analysis.findings import SEVERITY_ORDER, Finding
from afa.analysis.timeline import TimelineEvent, TimelineKind, filter_timeline
from afa.core.case_service import CaseSession
from afa.core.config import iso_utc, parse_iso_utc, utc_now
from afa.core.errors import AFAError, IntegrityError
from afa.core.models import CustodyAction
from afa.integrity.canonical import canonical_json
from afa.parsers.models import (
    RECORD_TYPES,
    CallRecord,
    Contact,
    InstalledApp,
    Property,
    SmsMessage,
    SystemInfo,
)

_KINDS = ("contact", "sms", "call", "app", "property", "system_info")
_FORMATOS_SISTEMA = ("getprop", "settings", "battery", "uptime", "date", "selinux", "df")


@dataclass(frozen=True)
class AnalysisRunSummary:
    analysis_id: int
    result: AnalysisResult
    parse_runs: dict[str, int]


def latest_parse_runs(conn: sqlite3.Connection) -> dict[str, int]:
    filas = conn.execute(
        "SELECT evidence_id, MAX(run_id) FROM parse_runs GROUP BY evidence_id ORDER BY evidence_id"
    )
    return {str(f[0]): int(f[1]) for f in filas}


def load_dataset(session: CaseSession) -> tuple[CaseDataset, dict[str, int]]:
    """Construye el :class:`CaseDataset` desde la base de datos del caso."""
    conn = session.db
    runs = latest_parse_runs(conn)
    if not runs:
        raise AFAError("El caso no tiene resultados de parseo: ejecute primero 'afa-cli parse'")
    marcas = ",".join("?" * len(runs))
    ids = list(runs.values())

    por_id: dict[int, SourceRef] = {}
    por_formato: dict[int, dict[str, list[SourceRef]]] = defaultdict(lambda: defaultdict(list))
    for f in conn.execute(
        # Solo se interpolan marcadores "?"; los valores van como parámetros.
        f"SELECT source_id, run_id, evidence_id, path, sha256, format FROM parsed_sources "  # noqa: S608
        f"WHERE run_id IN ({marcas})",
        ids,
    ):
        ref = SourceRef(str(f[2]), str(f[3]), str(f[4]))
        por_id[int(f[0])] = ref
        por_formato[int(f[1])][str(f[5])].append(ref)

    def refs_por_formato(run_id: int, prefijos: Iterable[str]) -> tuple[SourceRef, ...]:
        pref = tuple(prefijos)
        return tuple(
            r
            for fmt, lista in sorted(por_formato[run_id].items())
            if any(p in fmt for p in pref)
            for r in lista
        )

    datos: dict[str, list[Sourced[Any]]] = defaultdict(list)
    marcas_k = ",".join("?" * len(_KINDS))
    for f in conn.execute(
        f"SELECT kind, data, evidence_id, source_id, run_id FROM artifact_records "  # noqa: S608
        f"WHERE run_id IN ({marcas}) AND kind IN ({marcas_k}) ORDER BY record_id",
        [*ids, *_KINDS],
    ):
        kind, run_id = str(f[0]), int(f[4])
        rec = RECORD_TYPES[kind].model_validate_json(f[1])
        if f[3] is not None:
            refs: tuple[SourceRef, ...] = (por_id[int(f[3])],)
        elif isinstance(rec, InstalledApp):
            refs = refs_por_formato(run_id, rec.sources)
        else:
            refs = refs_por_formato(run_id, _FORMATOS_SISTEMA)
        datos[kind].append(Sourced(rec, str(f[2]), refs))

    evidencias = session.list_evidence()
    custodia = [
        CustodyEntry(
            e.seq, parse_iso_utc(e.timestamp_utc), e.action.value, e.evidence_id, e.entry_hash
        )
        for e in session.custody_events()
    ]
    dataset = CaseDataset(
        contacts=[s for s in datos["contact"] if isinstance(s.record, Contact)],
        sms=[s for s in datos["sms"] if isinstance(s.record, SmsMessage)],
        calls=[s for s in datos["call"] if isinstance(s.record, CallRecord)],
        apps=[s for s in datos["app"] if isinstance(s.record, InstalledApp)],
        properties=[s for s in datos["property"] if isinstance(s.record, Property)],
        system=[s for s in datos["system_info"] if isinstance(s.record, SystemInfo)],
        acquisitions=[
            AcquisitionEvent(
                e.evidence_id, e.label, e.evidence_type.value, e.acquired_utc, e.sha256
            )
            for e in evidencias
            if e.evidence_id in runs
        ],
        custody=custodia,
        evidence_types={e.evidence_id: e.evidence_type.value for e in evidencias},
    )
    return dataset, runs


def _digest(hallazgos: list[Finding]) -> str:
    datos = [h.model_dump(mode="json") for h in hallazgos]
    return hashlib.sha256(canonical_json(datos)).hexdigest()


def run_analysis(
    session: CaseSession, actor: str, config: AnalysisConfig | None = None
) -> AnalysisRunSummary:
    """Verifica integridad, analiza el caso y persiste resultados y custodia."""
    fallidas = [r.evidence_id for r in session.verify_all_evidence(actor) if not r.ok]
    if fallidas:
        raise IntegrityError(
            f"Análisis bloqueado: evidencias que no superan la verificación: {fallidas}"
        )
    cadena = session.verify_custody(actor)
    if not cadena.valid:
        raise IntegrityError(f"Análisis bloqueado: cadena de custodia rota ({cadena.reason})")

    inicio = utc_now()
    dataset, runs = load_dataset(session)
    resultado = analyze(dataset, config)
    conn = session.db
    resumen = {
        "findings": len(resultado.findings),
        "by_severity": resultado.by_severity(),
        "by_rule": resultado.by_rule(),
        "timeline_events": len(resultado.timeline),
        "totals": resultado.statistics.totals,
        "crossref": resultado.statistics.crossref,
        "timezone": resultado.statistics.timezone,
        "timezone_assumed": resultado.statistics.timezone_assumed,
        "reference_time_utc": iso_utc(dataset.reference_time) if dataset.reference_time else None,
        "findings_sha256": _digest(resultado.findings),
    }
    with conn:
        cur = conn.execute(
            "INSERT INTO analysis_runs (started_utc, finished_utc, actor, parse_runs, config, "
            "statistics, summary) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                iso_utc(inicio),
                iso_utc(utc_now()),
                actor,
                json.dumps(runs),
                resultado.config.model_dump_json(),
                resultado.statistics.model_dump_json(),
                json.dumps(resumen, ensure_ascii=False),
            ),
        )
        analysis_id = int(cur.lastrowid or 0)
        conn.executemany(
            "INSERT INTO findings (analysis_id, finding_id, rule_id, severity, certainty, title, "
            "subject, data) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    analysis_id,
                    h.finding_id,
                    h.rule_id,
                    h.severity.value,
                    h.certainty.value,
                    h.title,
                    h.subject,
                    h.model_dump_json(),
                )
                for h in resultado.findings
            ],
        )
        conn.executemany(
            "INSERT INTO timeline_events (analysis_id, ts_utc, kind, certainty, evidence_id, data) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    analysis_id,
                    iso_utc(e.timestamp_utc),
                    e.kind.value,
                    e.certainty.value,
                    e.evidence_id,
                    e.model_dump_json(),
                )
                for e in resultado.timeline
            ],
        )
    session.record(
        actor,
        CustodyAction.ANALYSIS_RUN,
        None,
        {"stage": "analyze", "analysis_id": analysis_id, "parse_runs": runs, **resumen},
    )
    session.record(
        actor,
        CustodyAction.FINDING_CREATED,
        None,
        {
            "analysis_id": analysis_id,
            "count": len(resultado.findings),
            "findings_sha256": resumen["findings_sha256"],
            "findings": [
                {
                    "id": h.finding_id,
                    "rule": h.rule_id,
                    "severity": h.severity.value,
                    "certainty": h.certainty.value,
                }
                for h in resultado.findings
            ],
        },
    )
    return AnalysisRunSummary(analysis_id, resultado, runs)


# --- consultas para la interfaz y los informes ------------------------------------------
def latest_analysis_id(session: CaseSession) -> int | None:
    fila = session.db.execute("SELECT MAX(analysis_id) FROM analysis_runs").fetchone()
    return int(fila[0]) if fila and fila[0] is not None else None


def _id(session: CaseSession, analysis_id: int | None) -> int:
    valor = analysis_id if analysis_id is not None else latest_analysis_id(session)
    if valor is None:
        raise AFAError("El caso no tiene análisis: ejecute 'afa-cli analyze'")
    return valor


def load_findings(session: CaseSession, analysis_id: int | None = None) -> list[Finding]:
    filas = session.db.execute(
        "SELECT data FROM findings WHERE analysis_id = ?", (_id(session, analysis_id),)
    )
    hallazgos = [Finding.model_validate_json(f[0]) for f in filas]
    hallazgos.sort(key=lambda h: (-SEVERITY_ORDER[h.severity], h.rule_id, h.subject or ""))
    return hallazgos


def load_timeline(
    session: CaseSession,
    kinds: Iterable[TimelineKind | str] | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    analysis_id: int | None = None,
) -> list[TimelineEvent]:
    filas = session.db.execute(
        "SELECT data FROM timeline_events WHERE analysis_id = ? ORDER BY ts_utc, event_id",
        (_id(session, analysis_id),),
    )
    eventos = [TimelineEvent.model_validate_json(f[0]) for f in filas]
    return filter_timeline(eventos, kinds, start, end)


def load_analysis_summary(session: CaseSession, analysis_id: int | None = None) -> dict[str, Any]:
    fila = session.db.execute(
        "SELECT summary, statistics, config FROM analysis_runs WHERE analysis_id = ?",
        (_id(session, analysis_id),),
    ).fetchone()
    return {
        "summary": json.loads(fila[0]),
        "statistics": json.loads(fila[1]),
        "config": json.loads(fila[2]),
    }
