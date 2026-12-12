"""Motor de hallazgos basado en reglas declarativas.

Cada regla declara ``id``, título, descripción, severidad y certeza por defecto, y una
función que evalúa el conjunto de datos y devuelve coincidencias (:class:`Match`). El
motor convierte cada coincidencia en un :class:`Finding` con su evidencia de soporte
(evidencia, archivo fuente y SHA-256). Las reglas no deciden nada fuera de su ámbito:
describen un patrón observable; la valoración final corresponde al perito.
"""

import hashlib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict

from afa.analysis.config import AnalysisConfig
from afa.analysis.crossref import CrossReference
from afa.analysis.dataset import CaseDataset, Sourced
from afa.core.models import Certainty
from afa.parsers.models import ArtifactRecord


class Severity(StrEnum):
    INFO = "info"
    LOW = "bajo"
    MEDIUM = "medio"
    HIGH = "alto"


SEVERITY_ORDER = {Severity.INFO: 0, Severity.LOW: 1, Severity.MEDIUM: 2, Severity.HIGH: 3}


class SupportingEvidence(BaseModel):
    """Referencia verificable a la fuente de un hallazgo (nunca contenido de mensajes)."""

    model_config = ConfigDict(frozen=True)

    evidence_id: str
    source_path: str
    sha256: str
    record_ref: str | None = None
    timestamp_utc: datetime | None = None
    note: str | None = None


class Finding(BaseModel):
    model_config = ConfigDict(frozen=True)

    finding_id: str
    rule_id: str
    title: str
    description: str
    rationale: str
    severity: Severity
    certainty: Certainty
    subject: str | None = None
    details: dict[str, Any] = {}
    support: tuple[SupportingEvidence, ...] = ()
    support_total: int = 0


@dataclass(frozen=True)
class Match:
    """Resultado de una regla; los campos ``None`` toman el valor declarado por la regla."""

    subject: str | None
    summary: str
    items: Sequence[Sourced[Any]] = ()
    details: dict[str, Any] = field(default_factory=dict)
    severity: Severity | None = None
    certainty: Certainty | None = None
    notes: dict[int, str] = field(default_factory=dict)  # índice de item → nota


@dataclass(frozen=True)
class RuleContext:
    dataset: CaseDataset
    config: AnalysisConfig
    cross: CrossReference


Evaluator = Callable[[RuleContext], Iterable[Match]]


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    description: str
    severity: Severity
    certainty: Certainty
    evaluate: Evaluator


def record_ref(rec: ArtifactRecord) -> str | None:
    for campo in ("message_id", "call_id", "package", "contact_id", "key"):
        valor = getattr(rec, campo, None)
        if valor:
            return f"{rec.kind}:{valor}"
    return rec.kind


def record_ts(rec: ArtifactRecord) -> datetime | None:
    for campo in ("timestamp_utc", "last_update_utc", "first_install_utc", "device_time_utc"):
        valor = getattr(rec, campo, None)
        if isinstance(valor, datetime):
            return valor
    return None


def _soporte(m: Match, limite: int) -> tuple[tuple[SupportingEvidence, ...], int]:
    salida: list[SupportingEvidence] = []
    for i, it in enumerate(m.items):
        for ref in it.refs or ():
            salida.append(
                SupportingEvidence(
                    evidence_id=ref.evidence_id,
                    source_path=ref.path,
                    sha256=ref.sha256,
                    record_ref=record_ref(it.record),
                    timestamp_utc=record_ts(it.record),
                    note=m.notes.get(i),
                )
            )
    total = len(salida)
    return tuple(salida[:limite]), total


def _id_estable(rule_id: str, subject: str | None, summary: str) -> str:
    base = f"{rule_id}|{subject or ''}|{summary}".encode()
    return hashlib.sha256(base).hexdigest()[:16]


def run_rules(ctx: RuleContext, rules: Iterable[Rule]) -> list[Finding]:
    """Evalúa las reglas activas y devuelve los hallazgos ordenados por severidad."""
    hallazgos: list[Finding] = []
    for regla in rules:
        if regla.id in ctx.config.disabled_rules:
            continue
        for m in regla.evaluate(ctx):
            soporte, total = _soporte(m, ctx.config.max_support_items)
            hallazgos.append(
                Finding(
                    finding_id=_id_estable(regla.id, m.subject, m.summary),
                    rule_id=regla.id,
                    title=regla.title,
                    description=m.summary,
                    rationale=regla.description,
                    severity=m.severity or regla.severity,
                    certainty=m.certainty or regla.certainty,
                    subject=m.subject,
                    details=m.details,
                    support=soporte,
                    support_total=total,
                )
            )
    hallazgos.sort(key=lambda f: (-SEVERITY_ORDER[f.severity], f.rule_id, f.subject or ""))
    return hallazgos
