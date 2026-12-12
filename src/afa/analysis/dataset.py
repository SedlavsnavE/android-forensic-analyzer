"""Conjunto de datos del análisis: registros normalizados con su fuente (ruta y SHA-256).

No depende de la base de datos: ``afa.core.analysis_service`` lo construye a partir del
caso y las pruebas lo construyen directamente con registros sintéticos.
"""

import hashlib
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from afa.parsers.models import (
    ArtifactRecord,
    CallRecord,
    Contact,
    InstalledApp,
    Property,
    SmsMessage,
    SystemInfo,
)


@dataclass(frozen=True)
class SourceRef:
    """Archivo de evidencia del que procede un registro."""

    evidence_id: str
    path: str
    sha256: str


@dataclass(frozen=True)
class Sourced[T: ArtifactRecord]:
    """Registro + evidencia + archivos fuente que lo respaldan."""

    record: T
    evidence_id: str
    refs: tuple[SourceRef, ...] = ()


@dataclass(frozen=True)
class AcquisitionEvent:
    evidence_id: str
    label: str
    evidence_type: str
    acquired_utc: datetime
    sha256: str


@dataclass(frozen=True)
class CustodyEntry:
    seq: int
    timestamp_utc: datetime
    action: str
    evidence_id: str | None
    entry_hash: str


def _clave_sms(s: SmsMessage) -> Hashable:
    cuerpo = hashlib.sha256((s.body or "").encode("utf-8")).hexdigest()
    return (s.address_normalized, s.timestamp_utc, s.type_code, cuerpo)


def _clave_llamada(c: CallRecord) -> Hashable:
    return (c.number_normalized, c.timestamp_utc, c.duration_seconds, c.type_code)


def _dedup[T: ArtifactRecord](
    items: Iterable[Sourced[T]], clave: Callable[[T], Hashable]
) -> list[Sourced[T]]:
    vistos: dict[Hashable, Sourced[T]] = {}
    for it in items:
        k = clave(it.record)
        if k in vistos:
            previo = vistos[k]
            refs = previo.refs + tuple(r for r in it.refs if r not in previo.refs)
            vistos[k] = Sourced(previo.record, previo.evidence_id, refs)
        else:
            vistos[k] = it
    return list(vistos.values())


@dataclass
class CaseDataset:
    """Registros de la última ejecución de parseo de cada evidencia, sin duplicados."""

    contacts: list[Sourced[Contact]] = field(default_factory=list)
    sms: list[Sourced[SmsMessage]] = field(default_factory=list)
    calls: list[Sourced[CallRecord]] = field(default_factory=list)
    apps: list[Sourced[InstalledApp]] = field(default_factory=list)
    properties: list[Sourced[Property]] = field(default_factory=list)
    system: list[Sourced[SystemInfo]] = field(default_factory=list)
    acquisitions: list[AcquisitionEvent] = field(default_factory=list)
    custody: list[CustodyEntry] = field(default_factory=list)
    evidence_types: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.sms = _dedup(self.sms, _clave_sms)
        self.calls = _dedup(self.calls, _clave_llamada)
        self.contacts = _dedup(self.contacts, lambda c: (c.contact_id, c.display_name))
        self.apps = _dedup(self.apps, lambda a: a.package)

    # --- propiedades y sistema -------------------------------------------------------
    def prop(self, namespace: str, key: str) -> Sourced[Property] | None:
        for p in self.properties:
            if p.record.namespace == namespace and p.record.key == key:
                return p
        return None

    def prop_value(self, namespace: str, key: str) -> str | None:
        p = self.prop(namespace, key)
        return p.record.value if p else None

    def system_value(self, campo: str) -> tuple[object, Sourced[SystemInfo] | None]:
        """Primer valor no nulo de ``campo`` entre los ``SystemInfo`` disponibles."""
        for s in self.system:
            valor = getattr(s.record, campo)
            if valor not in (None, ""):
                return valor, s
        return None, None

    # --- tiempo ----------------------------------------------------------------------
    @property
    def timezone_name(self) -> str | None:
        valor, _ = self.system_value("timezone")
        return str(valor) if valor else self.prop_value("getprop", "persist.sys.timezone")

    @property
    def timezone(self) -> tuple[tzinfo, bool]:
        """Zona del dispositivo y si se **supuso** UTC por no conocerla (inferencia)."""
        nombre = self.timezone_name
        if nombre:
            try:
                return ZoneInfo(nombre), False
            except (ZoneInfoNotFoundError, ValueError):
                pass
        return UTC, True

    def local(self, ts: datetime) -> datetime:
        return ts.astimezone(self.timezone[0])

    @property
    def reference_time(self) -> datetime | None:
        """Momento de la adquisición más reciente (referencia de "reciente" y "antiguo")."""
        return max((a.acquired_utc for a in self.acquisitions), default=None)
