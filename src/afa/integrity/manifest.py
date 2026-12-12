"""Manifiesto de evidencia (``afa_manifest.json``) y verificación de integridad.

Las rutas se guardan relativas a la raíz de la evidencia y en formato POSIX, de modo
que el manifiesto es idéntico en Windows y Linux. El ``manifest_sha256`` es el hash de
la lista ordenada ``(path, size, sha256)`` serializada canónicamente.
"""

import getpass
import json
import platform
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

import afa
from afa.core.config import iso_utc, utc_now
from afa.core.errors import IntegrityError
from afa.core.models import (
    FileVerification,
    ManifestFile,
    VerificationReport,
    VerificationStatus,
)
from afa.integrity.canonical import canonical_json
from afa.integrity.hashing import hash_file, sha256_bytes

MANIFEST_NAME = "afa_manifest.json"
SCHEMA_VERSION = "1.0"


class Manifest(BaseModel):
    """Contenido de ``afa_manifest.json``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = SCHEMA_VERSION
    case_id: str
    evidence_id: str
    created_utc: str
    tool: dict[str, str]
    host: dict[str, str]
    files: tuple[ManifestFile, ...]
    manifest_sha256: str = Field(min_length=64, max_length=64)


def manifest_digest(files: Iterable[ManifestFile]) -> str:
    """Hash agregado de la evidencia: SHA-256 de ``[(path, size, sha256), ...]`` ordenado."""
    filas = sorted([f.path, f.size, f.sha256] for f in files)
    return sha256_bytes(canonical_json(filas))


def relative_posix(path: Path, root: Path) -> str:
    """Ruta relativa a ``root`` en formato POSIX; falla si ``path`` está fuera de ``root``."""
    try:
        rel = path.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise IntegrityError(f"{path} está fuera de {root}") from exc
    return PurePosixPath(*rel.parts).as_posix()


def iter_evidence_files(root: Path, exclude_manifest: bool = True) -> list[Path]:
    """Archivos regulares bajo ``root`` (orden estable).

    Con ``exclude_manifest`` se omite el ``afa_manifest.json`` de la raíz (el propio
    manifiesto de la evidencia). Al hashear un **original** a importar no se omite: su
    manifiesto forma parte de la fuente. Los enlaces simbólicos no se siguen ni se
    hashean: podrían apuntar fuera de la evidencia.
    """
    return sorted(
        p
        for p in root.rglob("*")
        if p.is_file()
        and not p.is_symlink()
        and not (exclude_manifest and p.parent == root and p.name == MANIFEST_NAME)
    )


def hash_tree(
    root: Path,
    source_commands: dict[str, str] | None = None,
    exclude_manifest: bool = True,
) -> list[ManifestFile]:
    """Calcula los hashes de todos los archivos de ``root``."""
    comandos = source_commands or {}
    entradas: list[ManifestFile] = []
    for archivo in iter_evidence_files(root, exclude_manifest):
        rel = relative_posix(archivo, root)
        hashes = hash_file(archivo)
        mtime = datetime.fromtimestamp(archivo.stat().st_mtime, tz=UTC)
        entradas.append(
            ManifestFile(
                path=rel,
                size=hashes.size,
                sha256=hashes.sha256,
                md5=hashes.md5,
                sha1=hashes.sha1,
                modified_utc=mtime,
                source_command=comandos.get(rel),
            )
        )
    return entradas


def build_manifest(
    root: Path,
    case_id: str,
    evidence_id: str,
    source_commands: dict[str, str] | None = None,
) -> Manifest:
    """Construye el manifiesto de la carpeta ``root`` (no lo escribe)."""
    files = tuple(hash_tree(root, source_commands))
    return Manifest(
        case_id=case_id,
        evidence_id=evidence_id,
        created_utc=iso_utc(utc_now()),
        tool={"name": "AFA", "version": afa.__version__},
        host=_host_info(),
        files=files,
        manifest_sha256=manifest_digest(files),
    )


def write_manifest(manifest: Manifest, root: Path) -> Path:
    """Escribe ``afa_manifest.json`` en ``root``. Falla si ya existe (no se sobrescribe)."""
    destino = root / MANIFEST_NAME
    datos = manifest.model_dump(mode="json")
    try:
        with destino.open("x", encoding="utf-8", newline="\n") as fh:
            json.dump(datos, fh, indent=2, ensure_ascii=False, sort_keys=True)
            fh.write("\n")
    except FileExistsError as exc:
        raise IntegrityError(f"El manifiesto ya existe y no se sobrescribe: {destino}") from exc
    return destino


def read_manifest(path: Path) -> Manifest:
    """Lee y valida un manifiesto."""
    try:
        datos: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return Manifest.model_validate(datos)
    except FileNotFoundError as exc:
        raise IntegrityError(f"Manifiesto no encontrado: {path}") from exc
    except (ValueError, OSError) as exc:
        raise IntegrityError(f"Manifiesto inválido {path}: {exc}") from exc


def verify_tree(
    root: Path,
    manifest: Manifest,
    expected_digest: str | None = None,
) -> VerificationReport:
    """Recalcula los hashes de ``root`` y los compara con ``manifest``.

    ``expected_digest`` es el ``manifest_sha256`` guardado en la base de datos del caso;
    si se indica, detecta también la manipulación del propio archivo de manifiesto.
    """
    intacto = manifest_digest(manifest.files) == manifest.manifest_sha256
    if expected_digest is not None:
        intacto = intacto and manifest.manifest_sha256 == expected_digest

    esperados = {f.path: f for f in manifest.files}
    actuales = {relative_posix(p, root): p for p in iter_evidence_files(root)}
    resultados: list[FileVerification] = []

    for rel, entrada in sorted(esperados.items()):
        ruta = actuales.get(rel)
        if ruta is None:
            resultados.append(
                FileVerification(
                    path=rel, status=VerificationStatus.MISSING, expected_sha256=entrada.sha256
                )
            )
            continue
        actual = hash_file(ruta).sha256
        estado = VerificationStatus.OK if actual == entrada.sha256 else VerificationStatus.MODIFIED
        resultados.append(
            FileVerification(
                path=rel, status=estado, expected_sha256=entrada.sha256, actual_sha256=actual
            )
        )

    for rel in sorted(set(actuales) - set(esperados)):
        resultados.append(
            FileVerification(
                path=rel,
                status=VerificationStatus.UNEXPECTED,
                actual_sha256=hash_file(actuales[rel]).sha256,
            )
        )

    return VerificationReport(
        evidence_id=manifest.evidence_id,
        verified_utc=utc_now(),
        manifest_intact=intacto,
        files=tuple(resultados),
    )


def _host_info() -> dict[str, str]:
    try:
        usuario = getpass.getuser()
    except (OSError, KeyError):
        usuario = "desconocido"
    return {
        "os": platform.platform(),
        "python": platform.python_version(),
        "user": usuario,
    }
