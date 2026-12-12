"""Importación de extracciones existentes (modalidad B).

Tipos reconocidos: carpeta de AndroidQF (``acquisition.json`` + ``hashes.csv``), salida
de AFA (``afa_manifest.json``), ZIP, ZIP cifrado con age y TAR. El original nunca se
modifica: se copia al caso con verificación de hash (``CaseSession.register_evidence``).
Si la fuente traía sus propios hashes (``hashes.csv`` o ``afa_manifest.json``) se
verifican sobre la copia y el resultado queda en la cadena de custodia.

Los ZIP se registran como archivo (la evidencia es el ZIP) y se extraen, con protección
contra rutas peligrosas, en ``work/<evidence_id>/extracted/`` para su análisis.
"""

import json
import logging
import tarfile
import zipfile
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path, PurePosixPath

from afa.core.case_service import CaseSession
from afa.core.errors import EvidenceError
from afa.core.models import CustodyAction, Evidence, EvidenceType
from afa.integrity.manifest import MANIFEST_NAME, read_manifest, verify_tree
from afa.tools.androidqf import HashesCheck, verify_hashes_csv

log = logging.getLogger(__name__)

MAX_EXTRACT_BYTES = 64 * 1024**3  # protección frente a bombas ZIP


class ImportKind(StrEnum):
    ANDROIDQF = "androidqf"
    AFA = "afa"
    ZIP = "zip"
    ZIP_AGE = "zip_age"
    TAR = "tar"
    FOLDER = "folder"
    FILE = "file"


@dataclass
class ImportResult:
    evidence: Evidence
    kind: ImportKind
    analysis_root: Path  # carpeta a analizar (copia o extracción)
    warnings: list[str] = field(default_factory=list)
    source_hashes_ok: bool | None = None  # None: la fuente no traía hashes propios


def _es_androidqf(carpeta: Path) -> bool:
    acq = carpeta / "acquisition.json"
    if not acq.is_file():
        return False
    try:
        datos = json.loads(acq.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return False
    return isinstance(datos, dict) and ("androidqf_version" in datos or "uuid" in datos)


def detect_kind(path: Path) -> ImportKind:
    if path.is_dir():
        if (path / MANIFEST_NAME).is_file():
            return ImportKind.AFA
        if _es_androidqf(path):
            return ImportKind.ANDROIDQF
        return ImportKind.FOLDER
    nombre = path.name.lower()
    if nombre.endswith(".age"):
        return ImportKind.ZIP_AGE
    if zipfile.is_zipfile(path):
        return ImportKind.ZIP
    if tarfile.is_tarfile(path):
        return ImportKind.TAR
    return ImportKind.FILE


def safe_extract_zip(zip_path: Path, destino: Path) -> int:
    """Extrae evitando rutas absolutas, ``..`` y tamaños desmesurados."""
    destino.mkdir(parents=True, exist_ok=False)
    raiz = destino.resolve()
    total = 0
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            partes = PurePosixPath(info.filename.replace("\\", "/")).parts
            if not partes or info.filename.startswith(("/", "\\")) or ".." in partes:
                raise EvidenceError(f"Ruta peligrosa en el ZIP: {info.filename!r}")
            if ":" in partes[0]:
                raise EvidenceError(f"Ruta absoluta en el ZIP: {info.filename!r}")
            total += info.file_size
            if total > MAX_EXTRACT_BYTES:
                raise EvidenceError("El ZIP supera el tamaño máximo de extracción")
            objetivo = destino.joinpath(*partes)
            if not objetivo.resolve().is_relative_to(raiz):
                raise EvidenceError(f"Ruta fuera del destino en el ZIP: {info.filename!r}")
            if info.is_dir():
                objetivo.mkdir(parents=True, exist_ok=True)
                continue
            objetivo.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, objetivo.open("xb") as dst:
                while bloque := src.read(1024 * 1024):
                    dst.write(bloque)
    return total


def _buscar_androidqf(raiz: Path) -> Path | None:
    if _es_androidqf(raiz):
        return raiz
    for acq in sorted(raiz.rglob("acquisition.json")):
        if _es_androidqf(acq.parent):
            return acq.parent
    return None


def _registrar_hashes(
    session: CaseSession, ev: Evidence, actor: str, fuente: str, check: HashesCheck
) -> bool:
    ok = check.valid and check.total > 0
    session.record(
        actor,
        CustodyAction.INTEGRITY_VERIFIED if ok else CustodyAction.INTEGRITY_FAILED,
        ev.evidence_id,
        {
            "stage": "source_hashes",
            "source": fuente,
            "total": check.total,
            "ok": len(check.ok),
            "mismatched": check.mismatched,
            "missing": check.missing,
            "expected_exceptions": check.expected_exceptions,
        },
    )
    return ok


def import_extraction(
    session: CaseSession,
    path: Path,
    actor: str,
    label: str | None = None,
    evidence_type: EvidenceType | None = None,
) -> ImportResult:
    origen = path.expanduser().resolve()
    if not origen.exists():
        raise EvidenceError(f"La ruta a importar no existe: {origen}")
    tipo = detect_kind(origen)
    tipo_ev = evidence_type or {
        ImportKind.ANDROIDQF: EvidenceType.ANDROIDQF_EXTRACTION,
        ImportKind.AFA: EvidenceType.ANDROID_ADB_LOGICAL,
        ImportKind.TAR: EvidenceType.FILESYSTEM_EXTRACTION,
    }.get(tipo, EvidenceType.OTHER)
    ev = session.register_evidence(
        origen,
        label=label or f"Importación {tipo.value}: {origen.name}",
        evidence_type=tipo_ev,
        actor=actor,
        source_description=f"Importada ({tipo.value})",
    )
    copia = session.evidence_root(ev) / "raw" / origen.name
    resultado = ImportResult(ev, tipo, copia)

    if tipo is ImportKind.ZIP_AGE:
        resultado.warnings.append(
            "Extracción cifrada con age: se preserva y hashea, pero AFA no la descifra "
            "sin la clave privada."
        )
    elif tipo is ImportKind.TAR:
        resultado.warnings.append(
            "Archivo TAR preservado; su análisis se delega en ALEAPP (extracción completa)."
        )
    elif tipo is ImportKind.ZIP:
        destino = session.case_dir / "work" / ev.evidence_id / "extracted"
        bytes_ext = safe_extract_zip(copia, destino)
        resultado.analysis_root = destino
        session.record(
            actor,
            CustodyAction.NOTE,
            ev.evidence_id,
            {
                "operation": "zip_extracted",
                "target": f"work/{ev.evidence_id}/extracted",
                "bytes": bytes_ext,
            },
        )
        aqf = _buscar_androidqf(destino)
        if aqf is not None:
            resultado.kind = ImportKind.ANDROIDQF
            resultado.analysis_root = aqf
            resultado.source_hashes_ok = _registrar_hashes(
                session, ev, actor, "hashes.csv", verify_hashes_csv(aqf)
            )
    elif tipo is ImportKind.ANDROIDQF:
        resultado.source_hashes_ok = _registrar_hashes(
            session, ev, actor, "hashes.csv", verify_hashes_csv(copia)
        )
    elif tipo is ImportKind.AFA:
        reporte = verify_tree(copia, read_manifest(copia / MANIFEST_NAME))
        resultado.source_hashes_ok = reporte.ok
        session.record(
            actor,
            CustodyAction.INTEGRITY_VERIFIED if reporte.ok else CustodyAction.INTEGRITY_FAILED,
            ev.evidence_id,
            {
                "stage": "source_hashes",
                "source": MANIFEST_NAME,
                "manifest_intact": reporte.manifest_intact,
                "problems": [
                    {"path": f.path, "status": f.status.value}
                    for f in reporte.files
                    if f.status.value != "OK"
                ][:50],
            },
        )

    if resultado.source_hashes_ok is False:
        resultado.warnings.append(
            "Los hashes que traía la fuente no coinciden con su contenido: revise la custodia."
        )
    for aviso in resultado.warnings:
        log.warning("%s", aviso)
    return resultado
