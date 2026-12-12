"""Línea temporal unificada: llamadas, SMS, apps, adquisiciones y custodia.

Los SMS aparecen sin su texto (solo dirección y remitente); el contenido se consulta en
la vista de mensajes, no en la línea temporal.
"""

from collections.abc import Iterable
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from afa.analysis.dataset import CaseDataset, Sourced
from afa.core.models import Certainty
from afa.parsers.models import ArtifactRecord, CallType, SmsDirection


class TimelineKind(StrEnum):
    CALL = "call"
    SMS = "sms"
    APP_INSTALL = "app_install"
    APP_UPDATE = "app_update"
    ACQUISITION = "acquisition"
    CUSTODY = "custody"


_LLAMADA = {
    CallType.INCOMING: "Llamada entrante",
    CallType.OUTGOING: "Llamada saliente",
    CallType.MISSED: "Llamada perdida",
    CallType.VOICEMAIL: "Buzón de voz",
    CallType.REJECTED: "Llamada rechazada",
    CallType.BLOCKED: "Llamada bloqueada",
    CallType.ANSWERED_EXTERNALLY: "Llamada atendida en otro dispositivo",
}
_SMS = {
    SmsDirection.RECEIVED: "SMS recibido",
    SmsDirection.SENT: "SMS enviado",
    SmsDirection.DRAFT: "SMS borrador",
    SmsDirection.OUTBOX: "SMS en bandeja de salida",
    SmsDirection.FAILED: "SMS fallido",
    SmsDirection.QUEUED: "SMS en cola",
}


class TimelineEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    timestamp_utc: datetime
    kind: TimelineKind
    title: str
    description: str
    certainty: Certainty
    subject: str | None = None
    evidence_id: str | None = None
    source_path: str | None = None
    source_sha256: str | None = None
    record_ref: str | None = None


def _evento(
    ts: datetime,
    kind: TimelineKind,
    titulo: str,
    desc: str,
    item: Sourced[ArtifactRecord],
    subject: str | None,
    ref: str,
) -> TimelineEvent:
    fuente = item.refs[0] if item.refs else None
    return TimelineEvent(
        timestamp_utc=ts,
        kind=kind,
        title=titulo,
        description=desc,
        certainty=item.record.certainty,
        subject=subject,
        evidence_id=item.evidence_id,
        source_path=fuente.path if fuente else None,
        source_sha256=fuente.sha256 if fuente else None,
        record_ref=ref,
    )


def build_timeline(dataset: CaseDataset) -> list[TimelineEvent]:
    """Todos los eventos con fecha, ordenados cronológicamente (UTC)."""
    eventos: list[TimelineEvent] = []
    for c in dataset.calls:
        r = c.record
        if r.timestamp_utc:
            dur = f", {r.duration_seconds} s" if r.duration_seconds else ""
            eventos.append(
                _evento(
                    r.timestamp_utc,
                    TimelineKind.CALL,
                    _LLAMADA.get(r.call_type, f"Llamada (tipo {r.type_code})"),
                    f"{r.name or r.number_raw or 'número oculto'}{dur}",
                    c,
                    r.number_raw,
                    f"call:{r.call_id}",
                )
            )
    for s in dataset.sms:
        m = s.record
        if m.timestamp_utc:
            eventos.append(
                _evento(
                    m.timestamp_utc,
                    TimelineKind.SMS,
                    _SMS.get(m.direction, f"SMS (tipo {m.type_code})"),
                    m.address_raw or "remitente desconocido",
                    s,
                    m.address_raw,
                    f"sms:{m.message_id}",
                )
            )
    for a in dataset.apps:
        app = a.record
        if app.first_install_utc:
            eventos.append(
                _evento(
                    app.first_install_utc,
                    TimelineKind.APP_INSTALL,
                    "Instalación de aplicación",
                    f"{app.package} (instalador: {app.installer or 'no registrado'})",
                    a,
                    app.package,
                    f"app:{app.package}",
                )
            )
        if app.last_update_utc and app.last_update_utc != app.first_install_utc:
            eventos.append(
                _evento(
                    app.last_update_utc,
                    TimelineKind.APP_UPDATE,
                    "Actualización de aplicación",
                    f"{app.package} versión {app.version_name or '?'}",
                    a,
                    app.package,
                    f"app:{app.package}",
                )
            )
    for adq in dataset.acquisitions:
        eventos.append(
            TimelineEvent(
                timestamp_utc=adq.acquired_utc,
                kind=TimelineKind.ACQUISITION,
                title="Adquisición de evidencia",
                description=f"{adq.label} ({adq.evidence_type})",
                certainty=Certainty.FACT,
                evidence_id=adq.evidence_id,
                source_sha256=adq.sha256,
                record_ref=f"evidence:{adq.evidence_id}",
            )
        )
    for ev in dataset.custody:
        eventos.append(
            TimelineEvent(
                timestamp_utc=ev.timestamp_utc,
                kind=TimelineKind.CUSTODY,
                title=f"Custodia: {ev.action}",
                description=f"Evento {ev.seq} de la cadena de custodia",
                certainty=Certainty.FACT,
                evidence_id=ev.evidence_id,
                source_sha256=ev.entry_hash,
                record_ref=f"custody:{ev.seq}",
            )
        )
    eventos.sort(key=lambda e: (e.timestamp_utc, e.kind.value, e.record_ref or ""))
    return eventos


def filter_timeline(
    eventos: Iterable[TimelineEvent],
    kinds: Iterable[TimelineKind | str] | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> list[TimelineEvent]:
    """Filtra por tipos y por rango ``[start, end]`` (ambos inclusive, aware)."""
    tipos = {TimelineKind(k) for k in kinds} if kinds else None
    return [
        e
        for e in eventos
        if (tipos is None or e.kind in tipos)
        and (start is None or e.timestamp_utc >= start)
        and (end is None or e.timestamp_utc <= end)
    ]
