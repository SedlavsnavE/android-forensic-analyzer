"""Estadísticas del caso (valor agregado exigido por el enunciado)."""

from collections import Counter

from pydantic import BaseModel, ConfigDict

from afa.analysis.config import AnalysisConfig
from afa.analysis.crossref import CrossReference
from afa.analysis.dataset import CaseDataset
from afa.core.models import Certainty
from afa.parsers.models import InstalledApp

WEEKDAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


class TopEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    in_contacts: bool
    count: int


class Statistics(BaseModel):
    model_config = ConfigDict(frozen=True)

    timezone: str
    timezone_assumed: bool
    totals: dict[str, int]
    calls_by_type: dict[str, int]
    call_duration_total_seconds: int
    call_duration_mean_seconds: float | None
    calls_with_duration: int
    sms_by_direction: dict[str, int]
    top_by_calls: list[TopEntry]
    top_by_sms: list[TopEntry]
    activity_by_hour: dict[str, list[int]]
    activity_by_weekday: dict[str, list[int]]
    apps_by_origin: dict[str, int]
    crossref: dict[str, int]
    crossref_certainty: Certainty
    events_without_timestamp: int


def app_origin(app: InstalledApp, cfg: AnalysisConfig) -> str:
    """``system`` | ``play_store`` | ``other_installer`` | ``unknown_installer``."""
    if app.is_system:
        return "system"
    if app.installer in cfg.trusted_installers:
        return "play_store"
    return "other_installer" if app.installer else "unknown_installer"


def compute_statistics(
    dataset: CaseDataset, cross: CrossReference, cfg: AnalysisConfig
) -> Statistics:
    tz_nombre = dataset.timezone_name or "UTC"
    _, supuesta = dataset.timezone

    llamadas = [c.record for c in dataset.calls]
    duraciones = [c.duration_seconds for c in llamadas if c.duration_seconds]
    por_hora = {"calls": [0] * 24, "sms": [0] * 24}
    por_dia = {"calls": [0] * 7, "sms": [0] * 7}
    sin_fecha = 0
    for serie, eventos in (
        ("calls", [c.timestamp_utc for c in llamadas]),
        ("sms", [s.record.timestamp_utc for s in dataset.sms]),
    ):
        for ts in eventos:
            if ts is None:
                sin_fecha += 1
                continue
            local = dataset.local(ts)
            por_hora[serie][local.hour] += 1
            por_dia[serie][local.weekday()] += 1

    def top(campo: str) -> list[TopEntry]:
        filas = [
            TopEntry(
                key=a.key,
                label=a.contact_name or a.display,
                in_contacts=a.contact_name is not None,
                count=len(getattr(a, campo)),
            )
            for a in cross.activity.values()
            if getattr(a, campo)
        ]
        filas.sort(key=lambda t: (-t.count, t.key))
        return filas[: cfg.top_n]

    origenes = Counter(app_origin(a.record, cfg) for a in dataset.apps)
    return Statistics(
        timezone=tz_nombre,
        timezone_assumed=supuesta,
        totals={
            "contacts": len(dataset.contacts),
            "contact_numbers": sum(len(c.record.numbers) for c in dataset.contacts),
            "calls": len(dataset.calls),
            "sms": len(dataset.sms),
            "apps": len(dataset.apps),
        },
        calls_by_type=dict(Counter(c.call_type.name for c in llamadas)),
        call_duration_total_seconds=sum(duraciones),
        call_duration_mean_seconds=round(sum(duraciones) / len(duraciones), 1)
        if duraciones
        else None,
        calls_with_duration=len(duraciones),
        sms_by_direction=dict(Counter(s.record.direction.name for s in dataset.sms)),
        top_by_calls=top("calls"),
        top_by_sms=top("sms"),
        activity_by_hour=por_hora,
        activity_by_weekday=por_dia,
        apps_by_origin={
            k: origenes.get(k, 0)
            for k in ("play_store", "other_installer", "unknown_installer", "system")
        },
        crossref={
            "numbers_with_activity": len(cross.activity),
            "unknown_numbers": len(cross.unknown),
            "contacts_without_activity": len(cross.contacts_without_activity),
            "service_senders": len(cross.service_senders),
        },
        crossref_certainty=cross.certainty,
        events_without_timestamp=sin_fecha,
    )
