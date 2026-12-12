"""Adquisición lógica en vivo mediante ADB (modalidad A).

Cada comando se ejecuta por la lista blanca de :mod:`afa.tools.adb` y su salida cruda
se guarda en ``evidence/<id>/raw/`` antes de interpretarla:

    raw/<paso>.stdout     bytes exactos de stdout
    raw/<paso>.stderr     bytes exactos de stderr
    raw/<paso>.meta.json  comando, código de retorno, inicio/fin UTC, hashes
    raw/acquisition.json  resumen, identificación del dispositivo y limitaciones

Un paso fallido (p. ej. ``SecurityException`` en ``content query``) se documenta como
limitación y la adquisición continúa.
"""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import afa
from afa.acquisition.device import (
    IDENTIFY_COMMANDS,
    STEP_DATE,
    DeviceIdentification,
    build_identification,
)
from afa.core.case_service import CaseSession
from afa.core.config import iso_utc, utc_now
from afa.core.models import CustodyAction, Evidence, EvidenceType
from afa.integrity.hashing import hash_file
from afa.tools.adb import AdbClient, AdbResult

log = logging.getLogger(__name__)

ProgressCallback = Callable[[int, int, str], None]

CONTACTS_PROJECTION = "_id:contact_id:raw_contact_id:display_name:data1:data2:data3"
SMS_PROJECTION = "_id:thread_id:address:date:date_sent:read:type:body"
CALLS_PROJECTION = "_id:number:date:duration:type:name"


@dataclass(frozen=True)
class AcquisitionStep:
    name: str
    artifact: str
    argv: tuple[str, ...]
    timeout: float = 120.0


PLAN: tuple[AcquisitionStep, ...] = (
    *(AcquisitionStep(n, "device_info", a) for n, a in IDENTIFY_COMMANDS.items()),
    AcquisitionStep(
        "packages_detail",
        "apps",
        ("pm", "list", "packages", "-f", "-i", "-U", "--show-versioncode"),
    ),
    AcquisitionStep("dumpsys_package", "apps", ("dumpsys", "package"), timeout=300.0),
    AcquisitionStep("dumpsys_battery", "system", ("dumpsys", "battery")),
    AcquisitionStep("uptime", "system", ("uptime",)),
    AcquisitionStep("adb_enabled", "system", ("settings", "get", "global", "adb_enabled")),
    AcquisitionStep(
        "development_settings",
        "system",
        ("settings", "get", "global", "development_settings_enabled"),
    ),
    AcquisitionStep(
        "contacts",
        "contacts",
        (
            "content",
            "query",
            "--uri",
            "content://com.android.contacts/data/phones",
            "--projection",
            CONTACTS_PROJECTION,
        ),
        timeout=300.0,
    ),
    AcquisitionStep(
        "sms",
        "sms",
        ("content", "query", "--uri", "content://sms", "--projection", SMS_PROJECTION),
        timeout=300.0,
    ),
    AcquisitionStep(
        "call_log",
        "calls",
        ("content", "query", "--uri", "content://call_log/calls", "--projection", CALLS_PROJECTION),
        timeout=300.0,
    ),
)

STANDARD_LIMITATIONS: tuple[str, ...] = (
    "Adquisición lógica en vivo mediante ADB, no física: sin root no se accede a /data/data.",
    "Los datos eliminados no son recuperables por esta vía.",
    "El dispositivo permanece encendido: los estados volátiles cambian durante la adquisición.",
    "Los content providers devuelven lo que el sistema expone; el fabricante puede restringirlos.",
    "Desde Android 10 IMEI y número de serie de hardware están restringidos; se usa el serial ADB.",
)

_ERRORES_PROVEEDOR = ("SecurityException", "Permission Denial", "Error while accessing provider")


@dataclass(frozen=True)
class StepOutcome:
    step: AcquisitionStep
    returncode: int
    timed_out: bool
    rows: int | None
    limitation: str | None
    stdout_sha256: str
    stderr_sha256: str


@dataclass(frozen=True)
class AcquisitionResult:
    evidence: Evidence
    identification: DeviceIdentification
    steps: tuple[StepOutcome, ...]
    limitations: tuple[str, ...]


def count_rows(text: str) -> int | None:
    """Filas de ``content query``: ``Row: N ...``; ``No result found.`` → 0."""
    if "No result found" in text:
        return 0
    filas = sum(1 for linea in text.splitlines() if linea.startswith("Row: "))
    return filas if filas or not text.strip() else None


def detect_limitation(step: AcquisitionStep, res: AdbResult) -> str | None:
    """Motivo por el que un paso no produjo datos fiables, o ``None`` si fue correcto."""
    if res.timed_out:
        return f"{step.name}: tiempo agotado ({step.timeout:.0f} s)"
    salida = f"{res.text}\n{res.error_text}"
    for marca in _ERRORES_PROVEEDOR:
        if marca in salida:
            linea = next((ln.strip() for ln in salida.splitlines() if marca in ln), marca)
            return f"{step.name}: acceso denegado por el sistema ({linea[:200]})"
    if res.returncode != 0:
        return f"{step.name}: código de retorno {res.returncode} ({res.error_text.strip()[:200]})"
    return None


def _write(path: Path, data: bytes) -> str:
    with path.open("xb") as fh:
        fh.write(data)
    return hash_file(path).sha256


def acquire_logical(
    session: CaseSession,
    client: AdbClient,
    serial: str,
    actor: str,
    progress: ProgressCallback | None = None,
    plan: tuple[AcquisitionStep, ...] = PLAN,
    label: str | None = None,
) -> AcquisitionResult:
    """Ejecuta el plan de adquisición y sella el resultado como evidencia del caso."""
    disp = client.require_device(serial)
    inicio = utc_now()
    evidence_id, raiz = session.new_evidence_dir()
    raw = raiz / "raw"
    hashes: dict[str, str] = {}
    comandos: dict[str, str] = {}

    version = client.version()
    contexto = {
        "adb_version": version.text.strip().splitlines()[:2],
        "device_attributes": disp.attributes,
    }
    session.record(
        actor,
        CustodyAction.ACQUISITION_STARTED,
        evidence_id,
        {"method": "adb_logical", "serial": serial, "adb_version": contexto["adb_version"]},
    )

    resultados: list[StepOutcome] = []
    salidas: dict[str, str | None] = {}
    hora_host_date: datetime | None = None
    total = len(plan)
    for i, paso in enumerate(plan, start=1):
        if progress:
            progress(i - 1, total, paso.name)
        res = client.shell(serial, paso.argv, timeout=paso.timeout)
        if paso.name == STEP_DATE:
            hora_host_date = res.started_utc + (res.finished_utc - res.started_utc) / 2
        h_out = _write(raw / f"{paso.name}.stdout", res.stdout)
        h_err = _write(raw / f"{paso.name}.stderr", res.stderr)
        limitacion = detect_limitation(paso, res)
        filas = count_rows(res.text) if paso.argv[0] == "content" and not limitacion else None
        meta = {
            "step": paso.name,
            "artifact": paso.artifact,
            "command": ["adb", "-s", serial, "shell", *paso.argv],
            "returncode": res.returncode,
            "timed_out": res.timed_out,
            "started_utc": iso_utc(res.started_utc),
            "finished_utc": iso_utc(res.finished_utc),
            "stdout": {"file": f"{paso.name}.stdout", "size": len(res.stdout), "sha256": h_out},
            "stderr": {"file": f"{paso.name}.stderr", "size": len(res.stderr), "sha256": h_err},
            "rows": filas,
            "limitation": limitacion,
        }
        h_meta = _write(raw / f"{paso.name}.meta.json", _json(meta))
        cmd = " ".join(meta["command"])  # type: ignore[arg-type]
        for sufijo, h in ((".stdout", h_out), (".stderr", h_err), (".meta.json", h_meta)):
            hashes[f"raw/{paso.name}{sufijo}"] = h
            comandos[f"raw/{paso.name}{sufijo}"] = cmd
        salidas[paso.name] = None if limitacion else res.text
        resultados.append(
            StepOutcome(paso, res.returncode, res.timed_out, filas, limitacion, h_out, h_err)
        )
        if limitacion:
            log.warning("Limitación de adquisición: %s", limitacion)
            session.record(
                actor,
                CustodyAction.ACQUISITION_LIMITATION,
                evidence_id,
                {"step": paso.name, "reason": limitacion},
            )
    if progress:
        progress(total, total, "sellando evidencia")

    fin = utc_now()
    identificacion = build_identification(serial, salidas, inicio, hora_host_date)
    limitaciones = (*STANDARD_LIMITATIONS, *(r.limitation for r in resultados if r.limitation))
    resumen: dict[str, Any] = {
        "schema_version": "1.0",
        "tool": {"name": "AFA", "version": afa.__version__},
        "method": "adb_logical",
        "serial": serial,
        "started_utc": iso_utc(inicio),
        "finished_utc": iso_utc(fin),
        "context": contexto,
        "identification": identificacion.model_dump(mode="json"),
        "steps": [
            {
                "step": r.step.name,
                "artifact": r.step.artifact,
                "returncode": r.returncode,
                "rows": r.rows,
                "limitation": r.limitation,
            }
            for r in resultados
        ],
        "limitations": list(limitaciones),
    }
    hashes["raw/acquisition.json"] = _write(raw / "acquisition.json", _json(resumen))

    evidencia = session.seal_evidence_dir(
        evidence_id,
        label=label or f"Adquisición lógica ADB {serial} {inicio:%Y%m%dT%H%M%SZ}",
        evidence_type=EvidenceType.ANDROID_ADB_LOGICAL,
        actor=actor,
        original_path=f"adb://{serial}",
        acquired_utc=inicio,
        source_description=_describir(identificacion),
        source_commands=comandos,
        expected_hashes=hashes,
    )
    return AcquisitionResult(evidencia, identificacion, tuple(resultados), limitaciones)


def _json(datos: dict[str, Any]) -> bytes:
    return (json.dumps(datos, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")


def _describir(ident: DeviceIdentification) -> str:
    partes = [ident.manufacturer, ident.model]
    if ident.android_version:
        partes.append(f"Android {ident.android_version}")
    return " ".join(p for p in partes if p) or "Dispositivo Android"
