"""Cruces contactos ↔ llamadas/SMS.

La comparación de números se hace por los últimos ``phone_key_digits`` dígitos; por
eso todo resultado de cruce se etiqueta como **inferencia** (dos números distintos
pueden compartir terminación y un mismo número puede escribirse de varias formas).
"""

from collections import defaultdict
from dataclasses import dataclass, field

from afa.analysis.config import AnalysisConfig
from afa.analysis.dataset import CaseDataset, Sourced
from afa.core.models import Certainty
from afa.parsers.models import CallRecord, Contact, SmsMessage
from afa.parsers.normalize import phone_key

MIN_PHONE_DIGITS = 7  # menos dígitos: código corto o remitente de servicio


def is_phone_number(numero: str | None) -> bool:
    return bool(numero) and sum(c.isdigit() for c in numero or "") >= MIN_PHONE_DIGITS


@dataclass
class NumberActivity:
    """Actividad de un número (agrupado por clave de cruce)."""

    key: str
    display: str
    calls: list[Sourced[CallRecord]] = field(default_factory=list)
    sms: list[Sourced[SmsMessage]] = field(default_factory=list)
    contact_name: str | None = None

    @property
    def total(self) -> int:
        return len(self.calls) + len(self.sms)


@dataclass
class CrossReference:
    certainty: Certainty
    activity: dict[str, NumberActivity]
    contact_index: dict[str, str]
    unknown: list[NumberActivity]
    contacts_without_activity: list[Sourced[Contact]]
    service_senders: dict[str, int]


def contact_index(dataset: CaseDataset, digitos: int) -> dict[str, str]:
    """Clave de cruce → nombre del contacto."""
    indice: dict[str, str] = {}
    for c in dataset.contacts:
        for n in c.record.numbers:
            k = phone_key(n.number_normalized or n.number_raw, digitos)
            if k:
                indice.setdefault(k, c.record.display_name or "(sin nombre)")
    return indice


def cross_reference(dataset: CaseDataset, cfg: AnalysisConfig) -> CrossReference:
    d = cfg.phone_key_digits
    indice = contact_index(dataset, d)
    actividad: dict[str, NumberActivity] = {}
    servicios: dict[str, int] = defaultdict(int)

    def entrada(numero: str | None) -> NumberActivity | None:
        if not is_phone_number(numero):
            servicios[numero or "(desconocido)"] += 1
            return None
        k = phone_key(numero, d)
        if k is None:
            return None
        if k not in actividad:
            actividad[k] = NumberActivity(k, numero or k, contact_name=indice.get(k))
        return actividad[k]

    for call in dataset.calls:
        a = entrada(call.record.number_normalized or call.record.number_raw)
        if a:
            a.calls.append(call)
    for sms in dataset.sms:
        a = entrada(sms.record.address_normalized or sms.record.address_raw)
        if a:
            a.sms.append(sms)

    desconocidos = sorted(
        (a for a in actividad.values() if a.contact_name is None),
        key=lambda a: (-a.total, a.key),
    )
    sin_actividad = [
        c
        for c in dataset.contacts
        if not any(
            (k := phone_key(n.number_normalized or n.number_raw, d)) and k in actividad
            for n in c.record.numbers
        )
    ]
    return CrossReference(
        Certainty.INFERENCE, actividad, indice, desconocidos, sin_actividad, dict(servicios)
    )
