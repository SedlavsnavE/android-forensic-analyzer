"""Servicio de parseo de evidencias (etapa 4 del enunciado, primera parte).

1. Verifica la integridad de la evidencia **antes** de leerla; si no es ``OK`` se bloquea.
2. Recorre sus archivos (``raw/`` y, en ZIP importados, ``work/<id>/extracted/``) y
   ejecuta cada parser que reconoce el formato.
3. Consolida: aplicaciones de varias fuentes, ``DeviceInfo`` y ``SystemInfo``.
4. Guarda fuentes y registros normalizados en la base de datos del caso y registra
   ``ANALYSIS_RUN`` en la cadena de custodia.
"""

import json
import logging
import sqlite3
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from afa.core.case_service import CaseSession
from afa.core.config import iso_utc, utc_now
from afa.core.errors import IntegrityError
from afa.core.models import CustodyAction
from afa.parsers.apps import merge_apps
from afa.parsers.base import ParseContext, ParseResult
from afa.parsers.models import (
    RECORD_TYPES,
    ArtifactRecord,
    BatteryStatus,
    CallRecord,
    Contact,
    DeviceClock,
    DeviceInfo,
    InstalledApp,
    Property,
    SmsMessage,
    StorageInfo,
    SystemInfo,
    Uptime,
)
from afa.parsers.registry import ALL_PARSERS, parsers_for

log = logging.getLogger(__name__)


@dataclass
class ParseRunSummary:
    run_id: int
    evidence_id: str
    counts: dict[str, int]
    files_parsed: int
    errors: int
    warnings: int
    sources: list[dict[str, Any]] = field(default_factory=list)
    contact_numbers: int = 0


def _ts(rec: ArtifactRecord) -> datetime | None:
    if isinstance(rec, (SmsMessage, CallRecord)):
        return rec.timestamp_utc
    if isinstance(rec, InstalledApp):
        return rec.first_install_utc
    return None


def _key(rec: ArtifactRecord) -> str | None:
    if isinstance(rec, SmsMessage):
        return rec.address_normalized
    if isinstance(rec, CallRecord):
        return rec.number_normalized
    if isinstance(rec, InstalledApp):
        return rec.package
    if isinstance(rec, Property):
        return f"{rec.namespace}:{rec.key}"
    return None


def evidence_files(session: CaseSession, evidence_id: str) -> list[Path]:
    ev = session.get_evidence(evidence_id)
    raices = [session.evidence_root(ev) / "raw"]
    extraido = session.case_dir / "work" / evidence_id / "extracted"
    if extraido.is_dir():
        raices.append(extraido)
    return sorted(p for r in raices for p in r.rglob("*") if p.is_file() and not p.is_symlink())


def _props(registros: Iterable[ArtifactRecord]) -> dict[str, str | None]:
    salida: dict[str, str | None] = {}
    for r in registros:
        if isinstance(r, Property):
            salida.setdefault(f"{r.namespace}:{r.key}", r.value)
    return salida


def _consolidar(
    serial: str | None, registros: list[ArtifactRecord], apps: list[InstalledApp]
) -> list[ArtifactRecord]:
    p = _props(registros)
    faltan: dict[str, str] = {}

    def g(clave: str, campo: str) -> str | None:
        v = p.get(f"getprop:{clave}")
        v = None if v in {None, "", "unknown"} else v
        if v is None:
            faltan[campo] = f"getprop {clave} no disponible"
        return v

    datos = [r for r in registros if isinstance(r, StorageInfo)]
    data = next(
        (s for s in datos if s.mount_point.startswith("/data")), datos[0] if datos else None
    )
    if data is None:
        faltan["storage"] = "sin salida de df"
    nombre = p.get("settings_global:device_name")
    if not nombre:
        faltan["device_name"] = "settings global device_name no disponible"
    sdk = g("ro.build.version.sdk", "sdk")
    dispositivo = DeviceInfo(
        manufacturer=g("ro.product.manufacturer", "manufacturer"),
        brand=g("ro.product.brand", "brand"),
        model=g("ro.product.model", "model"),
        device=g("ro.product.device", "device"),
        device_name=nombre,
        serial=serial or p.get("getprop:ro.serialno") or None,
        android_version=g("ro.build.version.release", "android_version"),
        sdk=int(sdk) if sdk and sdk.isdigit() else None,
        storage_total_bytes=data.total_bytes if data else None,
        storage_available_bytes=data.available_bytes if data else None,
        installed_apps=_contar_apps(apps),
        unavailable=dict(faltan),
        raw={"sources": "getprop, settings, df, apps"},
    )
    faltan_s: dict[str, str] = {}
    bateria = next((r for r in registros if isinstance(r, BatteryStatus)), None)
    uptime = next((r for r in registros if isinstance(r, Uptime)), None)
    reloj = next((r for r in registros if isinstance(r, DeviceClock)), None)
    for nombre_campo, valor in (("battery", bateria), ("uptime", uptime), ("device_time", reloj)):
        if valor is None:
            faltan_s[nombre_campo] = "no se adquirió"
    sistema = SystemInfo(
        build_fingerprint=p.get("getprop:ro.build.fingerprint"),
        build_id=p.get("getprop:ro.build.display.id") or p.get("getprop:ro.build.id"),
        security_patch=p.get("getprop:ro.build.version.security_patch"),
        timezone=p.get("getprop:persist.sys.timezone"),
        locale=p.get("getprop:persist.sys.locale") or p.get("getprop:ro.product.locale"),
        kernel_selinux=p.get("selinux:mode"),
        bootloader=p.get("getprop:ro.bootloader") or p.get("getprop:ro.boot.bootloader"),
        battery_level_percent=bateria.level if bateria else None,
        uptime_seconds=uptime.uptime_seconds if uptime else None,
        device_time_utc=reloj.device_time_utc if reloj else None,
        unavailable=faltan_s,
    )
    return [dispositivo, sistema]


def _contar_apps(apps: list[InstalledApp]) -> int | None:
    """Apps instaladas según `pm list packages` (si existe), si no según todas las fuentes."""
    if not apps:
        return None
    pm = [a for a in apps if any(s in {"adb_pm_list", "adb_pm_list_detail"} for s in a.sources)]
    return len(pm) if pm else len(apps)


def parse_evidence(session: CaseSession, evidence_id: str, actor: str) -> ParseRunSummary:
    """Parsea una evidencia del caso tras verificar su integridad."""
    reporte = session.verify_evidence(evidence_id, actor)
    if not reporte.ok:
        raise IntegrityError(
            f"Análisis bloqueado: la evidencia {evidence_id} no supera la verificación"
        )
    inicio = utc_now()
    archivos = evidence_files(session, evidence_id)
    ev = session.get_evidence(evidence_id)
    serial = ev.original_path.split("://", 1)[1] if "://" in ev.original_path else None

    # Primera pasada: getprop para conocer la zona horaria del dispositivo.
    ctx = ParseContext()
    resultados: list[ParseResult] = []
    pendientes: list[tuple[Path, Any]] = []
    for archivo in archivos:
        for parser in parsers_for(archivo, ALL_PARSERS):
            if parser.name == "getprop":
                r = parser.parse(archivo, session.case_dir, ctx)
                resultados.append(r)
                tz = _props(r.records).get("getprop:persist.sys.timezone")
                if tz and ctx.device_timezone is None:
                    ctx = ParseContext(device_timezone=tz)
            else:
                pendientes.append((archivo, parser))
    for archivo, parser in pendientes:
        resultados.append(parser.parse(archivo, session.case_dir, ctx))

    todos = [rec for r in resultados for rec in r.records]
    apps = merge_apps(rec for rec in todos if isinstance(rec, InstalledApp))
    consolidados = _consolidar(serial, todos, apps)

    conn: sqlite3.Connection = session.db
    with conn:
        cur = conn.execute(
            "INSERT INTO parse_runs (evidence_id, started_utc, finished_utc, actor, summary) "
            "VALUES (?, ?, ?, ?, '{}')",
            (evidence_id, iso_utc(inicio), iso_utc(inicio), actor),
        )
        run_id = int(cur.lastrowid or 0)
        conteo: Counter[str] = Counter()
        fuentes_resumen: list[dict[str, Any]] = []
        for r in resultados:
            cur = conn.execute(
                "INSERT INTO parsed_sources (run_id, evidence_id, path, sha256, size, parser, "
                "parser_version, format, records, errors, warnings) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    evidence_id,
                    r.source.path,
                    r.source.sha256,
                    r.source.size,
                    r.source.parser,
                    r.source.parser_version,
                    r.source.format,
                    len(r.records),
                    json.dumps([e.model_dump() for e in r.errors], ensure_ascii=False),
                    json.dumps([w.model_dump() for w in r.warnings], ensure_ascii=False),
                ),
            )
            source_id = cur.lastrowid
            fuentes_resumen.append(
                {
                    "path": r.source.path,
                    "parser": r.source.parser,
                    "format": r.source.format,
                    "records": len(r.records),
                    "errors": len(r.errors),
                    "warnings": len(r.warnings),
                }
            )
            no_apps = [rec for rec in r.records if not isinstance(rec, InstalledApp)]
            _insertar(conn, run_id, evidence_id, source_id, no_apps, conteo)
        _insertar(conn, run_id, evidence_id, None, [*apps, *consolidados], conteo)
        errores = sum(len(r.errors) for r in resultados)
        avisos = sum(len(r.warnings) for r in resultados)
        numeros = sum(len(c.numbers) for c in todos if isinstance(c, Contact))
        resumen = {
            "counts": dict(conteo),
            "contact_numbers": numeros,
            "files_scanned": len(archivos),
            "files_parsed": len(resultados),
            "errors": errores,
            "warnings": avisos,
            "device_timezone": ctx.device_timezone,
        }
        conn.execute(
            "UPDATE parse_runs SET finished_utc = ?, summary = ? WHERE run_id = ?",
            (iso_utc(utc_now()), json.dumps(resumen, ensure_ascii=False), run_id),
        )
    session.record(
        actor,
        CustodyAction.ANALYSIS_RUN,
        evidence_id,
        {"stage": "parse", "run_id": run_id, **resumen},
    )
    return ParseRunSummary(
        run_id,
        evidence_id,
        dict(conteo),
        len(resultados),
        errores,
        avisos,
        fuentes_resumen,
        numeros,
    )


def _insertar(
    conn: sqlite3.Connection,
    run_id: int,
    evidence_id: str,
    source_id: int | None,
    registros: Iterable[ArtifactRecord],
    conteo: Counter[str],
) -> None:
    filas = []
    for rec in registros:
        conteo[rec.kind] += 1
        ts = _ts(rec)
        filas.append(
            (
                run_id,
                evidence_id,
                source_id,
                rec.kind,
                rec.certainty.value,
                iso_utc(ts) if ts else None,
                _key(rec),
                rec.model_dump_json(),
            )
        )
    conn.executemany(
        "INSERT INTO artifact_records (run_id, evidence_id, source_id, kind, certainty, ts_utc, "
        "lookup_key, data) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        filas,
    )


def load_records(
    session: CaseSession, kind: str, evidence_id: str | None = None
) -> list[ArtifactRecord]:
    """Registros de la última ejecución de parseo de cada evidencia (o de una)."""
    conn: sqlite3.Connection = session.db
    consulta = (
        "SELECT data FROM artifact_records WHERE kind = ? AND run_id IN ("
        "SELECT MAX(run_id) FROM parse_runs GROUP BY evidence_id)"
    )
    params: list[Any] = [kind]
    if evidence_id:
        consulta += " AND evidence_id = ?"
        params.append(evidence_id)
    modelo = RECORD_TYPES[kind]
    return [modelo.model_validate_json(f[0]) for f in conn.execute(consulta, params)]


def latest_run_summary(session: CaseSession, evidence_id: str) -> dict[str, Any] | None:
    conn: sqlite3.Connection = session.db
    fila = conn.execute(
        "SELECT summary FROM parse_runs WHERE evidence_id = ? ORDER BY run_id DESC LIMIT 1",
        (evidence_id,),
    ).fetchone()
    return json.loads(fila[0]) if fila else None
