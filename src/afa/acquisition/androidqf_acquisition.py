"""Adquisición con AndroidQF (modalidad A2) sellada como evidencia del caso.

AndroidQF escribe directamente en ``evidence/<id>/raw/androidqf/``. Sus salidas por
consola se guardan en ``raw/afa_tool_logs/``. Antes de sellar se verifica cada
``hashes.csv`` y los hashes válidos se exigen al sellar (detecta cambios intermedios).
"""

import json
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from afa.core.case_service import CaseSession
from afa.core.config import iso_utc, utc_now
from afa.core.models import CustodyAction, Evidence, EvidenceType
from afa.integrity.hashing import hash_file
from afa.tools.adb import AdbClient
from afa.tools.androidqf import (
    DEFAULT_MODULES,
    AndroidQF,
    HashesCheck,
    encrypted_outputs,
    module_errors,
    verify_hashes_csv,
)

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class AndroidQFAcquisitionResult:
    evidence: Evidence
    version: str | None
    modules: dict[str, str]  # módulo → "ok" | motivo del fallo
    hash_checks: dict[str, HashesCheck]
    limitations: tuple[str, ...]
    encrypted: tuple[str, ...]


def acquire_androidqf(
    session: CaseSession,
    androidqf: AndroidQF,
    serial: str,
    actor: str,
    adb: AdbClient | None = None,
    modules: Sequence[str] = DEFAULT_MODULES,
    sms_backup: bool = False,
    progress: Callable[[int, int, str], None] | None = None,
) -> AndroidQFAcquisitionResult:
    if adb is not None:
        adb.require_device(serial)
    inicio = utc_now()
    evidence_id, raiz = session.new_evidence_dir()
    raw = raiz / "raw"
    salida = raw / "androidqf"
    logs = raw / "afa_tool_logs"
    logs.mkdir()
    session.record(
        actor,
        CustodyAction.ACQUISITION_STARTED,
        evidence_id,
        {
            "method": "androidqf",
            "serial": serial,
            "binary": str(androidqf.binary),
            "modules": list(modules),
            "sms_backup": sms_backup,
        },
    )
    caps, ejecuciones = androidqf.run(serial, salida, modules, sms_backup, progress)

    hashes: dict[str, str] = {}
    estado: dict[str, str] = {}
    checks: dict[str, HashesCheck] = {}
    limitaciones: list[str] = [
        "AndroidQF realiza una adquisición lógica sin root: no accede a /data/data.",
        "El dispositivo permanece encendido durante la adquisición.",
    ]
    for ej in ejecuciones:
        nombre = ej.module or "completo"
        for sufijo, datos in ((".stdout", ej.stdout), (".stderr", ej.stderr)):
            destino = logs / f"androidqf_{nombre}{sufijo}"
            destino.write_bytes(datos)
            hashes[f"raw/afa_tool_logs/{destino.name}"] = hash_file(destino).sha256
        check = verify_hashes_csv(ej.output_dir)
        checks[nombre] = check
        rel_dir = ej.output_dir.relative_to(raiz).as_posix()
        for rel in check.ok:
            hashes[f"{rel_dir}/{rel}"] = hash_file(ej.output_dir / rel).sha256
        if ej.timed_out:
            motivo = "tiempo agotado"
        elif ej.returncode != 0:
            motivo = f"código de retorno {ej.returncode}"
        elif errores := module_errors(ej.stdout, ej.stderr):
            motivo = f"AndroidQF informó un error: {errores[0][:200]}"
        elif not check.total:
            motivo = "no generó hashes.csv"
        elif not check.valid:
            motivo = f"hashes.csv no coincide: {check.mismatched + check.missing}"
        else:
            motivo = "ok"
        estado[nombre] = motivo
        session.record(
            actor,
            CustodyAction.TOOL_EXECUTED,
            evidence_id,
            {
                "tool": "androidqf",
                "version": caps.version,
                "module": ej.module,
                "argv": list(ej.argv),
                "returncode": ej.returncode,
                "timed_out": ej.timed_out,
                "hashes_csv": {
                    "total": check.total,
                    "ok": len(check.ok),
                    "mismatched": check.mismatched,
                    "missing": check.missing,
                    "expected_exceptions": check.expected_exceptions,
                },
            },
        )
        if motivo != "ok":
            texto = f"AndroidQF módulo {nombre}: {motivo}"
            limitaciones.append(texto)
            session.record(
                actor,
                CustodyAction.ACQUISITION_LIMITATION,
                evidence_id,
                {"step": f"androidqf:{nombre}", "reason": texto},
            )

    cifrados = tuple(p.relative_to(raiz).as_posix() for p in encrypted_outputs(salida))
    if cifrados:
        limitaciones.append(
            "AndroidQF generó salidas cifradas con age (.age); AFA no las descifra sin la clave."
        )

    resumen = {
        "schema_version": "1.0",
        "method": "androidqf",
        "androidqf_version": caps.version,
        "unattended_flags": caps.unattended_flags,
        "serial": serial,
        "started_utc": iso_utc(inicio),
        "finished_utc": iso_utc(utc_now()),
        "modules": estado,
        "encrypted_outputs": list(cifrados),
        "limitations": limitaciones,
    }
    resumen_path = raw / "afa_androidqf_summary.json"
    resumen_path.write_text(
        json.dumps(resumen, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
    )
    hashes["raw/afa_androidqf_summary.json"] = hash_file(resumen_path).sha256

    evidencia = session.seal_evidence_dir(
        evidence_id,
        label=f"Adquisición AndroidQF {serial} {inicio:%Y%m%dT%H%M%SZ}",
        evidence_type=EvidenceType.ANDROIDQF_EXTRACTION,
        actor=actor,
        original_path=f"androidqf://{serial}",
        acquired_utc=inicio,
        source_description=f"AndroidQF {caps.version or 'versión desconocida'}",
        expected_hashes=hashes,
    )
    return AndroidQFAcquisitionResult(
        evidencia, caps.version, estado, checks, tuple(limitaciones), cifrados
    )
