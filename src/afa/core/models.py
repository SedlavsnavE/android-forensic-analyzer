"""Modelos de dominio de AFA (Pydantic v2).

Etapa 1 del enunciado (§5.1, gestión del caso) y soporte de las etapas 2 y 3
(identificación de la evidencia y verificación de integridad).
"""

import re
import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from afa.core.config import utc_now

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def nuevo_id() -> str:
    """Identificador único (UUID4 en hexadecimal)."""
    return uuid.uuid4().hex


class Certainty(StrEnum):
    """Grado de certeza de un resultado (regla 4 de CLAUDE.md)."""

    FACT = "fact"
    INFERENCE = "inference"
    SUSPICION = "suspicion"


class EvidenceType(StrEnum):
    """Tipo de evidencia del caso."""

    ANDROID_ADB_LOGICAL = "android_adb_logical"
    ANDROIDQF_EXTRACTION = "androidqf_extraction"
    FILESYSTEM_EXTRACTION = "filesystem_extraction"
    ANDROID_BACKUP = "android_backup"
    OTHER = "other"


class CustodyAction(StrEnum):
    """Acciones registradas en la cadena de custodia."""

    CASE_CREATED = "CASE_CREATED"
    CASE_OPENED = "CASE_OPENED"
    EVIDENCE_ACQUIRED = "EVIDENCE_ACQUIRED"
    EVIDENCE_IMPORTED = "EVIDENCE_IMPORTED"
    ACQUISITION_STARTED = "ACQUISITION_STARTED"
    ACQUISITION_LIMITATION = "ACQUISITION_LIMITATION"
    TOOL_EXECUTED = "TOOL_EXECUTED"
    HASH_COMPUTED = "HASH_COMPUTED"
    INTEGRITY_VERIFIED = "INTEGRITY_VERIFIED"
    INTEGRITY_FAILED = "INTEGRITY_FAILED"
    CUSTODY_VERIFIED = "CUSTODY_VERIFIED"
    ANALYSIS_RUN = "ANALYSIS_RUN"
    FINDING_CREATED = "FINDING_CREATED"
    REPORT_GENERATED = "REPORT_GENERATED"
    EXPORT = "EXPORT"
    CASE_TRANSFERRED = "CASE_TRANSFERRED"
    NOTE = "NOTE"


class VerificationStatus(StrEnum):
    """Resultado de verificar un archivo contra su manifiesto."""

    OK = "OK"
    MODIFIED = "MODIFIED"
    MISSING = "MISSING"
    UNEXPECTED = "UNEXPECTED"


class _Modelo(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)


class Case(_Modelo):
    """Datos del caso exigidos por el enunciado (§5.1)."""

    case_id: str = Field(default_factory=nuevo_id)
    case_number: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    investigator: str = Field(min_length=1, max_length=120)
    analysis_date: date
    evidence_type: EvidenceType
    description: str = ""
    observations: str = ""
    created_utc: datetime = Field(default_factory=utc_now)

    @field_validator("created_utc")
    @classmethod
    def _con_zona(cls, valor: datetime) -> datetime:
        if valor.tzinfo is None:
            raise ValueError("created_utc debe incluir zona horaria")
        return valor


class HashSet(_Modelo):
    """Hashes de un archivo calculados en una sola pasada."""

    sha256: str
    md5: str
    sha1: str
    size: int = Field(ge=0)

    @field_validator("sha256")
    @classmethod
    def _sha256_valido(cls, valor: str) -> str:
        if not SHA256_RE.fullmatch(valor):
            raise ValueError("SHA-256 inválido")
        return valor


class Evidence(_Modelo):
    """Evidencia registrada en un caso.

    ``sha256`` es el hash del archivo (evidencia de un solo archivo) o el hash agregado
    del manifiesto (evidencia de carpeta). ``manifest_sha256`` protege el propio
    ``afa_manifest.json``. ``md5``/``sha1`` solo aplican a evidencias de un archivo.
    """

    evidence_id: str = Field(default_factory=nuevo_id)
    case_id: str
    label: str = Field(min_length=1, max_length=200)
    evidence_type: EvidenceType
    original_path: str
    stored_path: str  # relativa a la carpeta del caso, en formato POSIX
    is_directory: bool
    file_count: int = Field(ge=0)
    total_size: int = Field(ge=0)
    sha256: str
    manifest_sha256: str
    md5: str | None = None
    sha1: str | None = None
    acquired_utc: datetime
    hashed_utc: datetime
    source_description: str = ""


class ManifestFile(_Modelo):
    """Entrada de un archivo en ``afa_manifest.json``."""

    path: str  # relativa a la raíz de la evidencia, POSIX
    size: int = Field(ge=0)
    sha256: str
    md5: str
    sha1: str
    modified_utc: datetime
    source_command: str | None = None


class FileVerification(_Modelo):
    """Resultado de verificar un archivo."""

    path: str
    status: VerificationStatus
    expected_sha256: str | None = None
    actual_sha256: str | None = None


class VerificationReport(_Modelo):
    """Resultado de verificar una evidencia completa."""

    evidence_id: str
    verified_utc: datetime
    manifest_intact: bool
    files: tuple[FileVerification, ...]

    @property
    def ok(self) -> bool:
        """``True`` solo si el manifiesto está intacto y todos los archivos son ``OK``."""
        return self.manifest_intact and all(f.status is VerificationStatus.OK for f in self.files)

    def count(self, status: VerificationStatus) -> int:
        """Número de archivos con el estado indicado."""
        return sum(1 for f in self.files if f.status is status)


class CustodyEvent(_Modelo):
    """Evento de la cadena de custodia (append-only, encadenado por hash)."""

    seq: int = Field(ge=1)
    event_id: str
    timestamp_utc: str
    case_id: str
    actor: str
    action: CustodyAction
    evidence_id: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    prev_hash: str
    entry_hash: str


class ChainVerification(_Modelo):
    """Resultado de verificar la cadena de custodia."""

    valid: bool
    event_count: int
    first_invalid_seq: int | None = None
    reason: str | None = None
