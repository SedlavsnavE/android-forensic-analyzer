"""Parser de los TSV que exporta ALEAPP (``_TSV Exports/*.tsv``).

ALEAPP cambia nombres de archivo y de columna entre versiones, así que el artefacto se
deduce del nombre del archivo y cada campo se asigna buscando su columna entre varios
alias. Por eso los registros se marcan como ``inference`` (el valor es literal de
ALEAPP, pero su correspondencia con el campo de AFA es deducida) y se conserva la fila.
"""

import csv
import io
import re
from datetime import UTC, datetime
from pathlib import Path

from dateutil import parser as dateparser

from afa.core.models import Certainty
from afa.parsers.base import BaseParser, ParseContext, ParseIssue, read_text
from afa.parsers.models import (
    ArtifactRecord,
    CallRecord,
    CallType,
    Contact,
    ContactNumber,
    InstalledApp,
    RawValues,
    SmsDirection,
    SmsMessage,
)
from afa.parsers.normalize import code_to_enum, normalize_phone, to_int

Result = tuple[list[ArtifactRecord], list[ParseIssue], list[ParseIssue]]

KINDS: list[tuple[str, re.Pattern[str]]] = [
    ("calls", re.compile(r"call.?log|calls?\b", re.IGNORECASE)),
    ("sms", re.compile(r"\bsms|mms.?sms|messages?\b", re.IGNORECASE)),
    ("contacts", re.compile(r"contacts?", re.IGNORECASE)),
    ("apps", re.compile(r"installed.?apps|packages?|apps?\b", re.IGNORECASE)),
]
ALIAS: dict[str, tuple[str, ...]] = {
    "date": ("date", "timestamp", "call date", "message date", "date/time", "date sent"),
    "number": ("phone number", "number", "phone", "address", "to/from", "partner"),
    "duration": ("duration", "call duration", "duration (seconds)"),
    "type": ("call type", "type", "direction", "message type"),
    "name": ("name", "display name", "contact name", "cached name"),
    "body": ("message", "body", "message body", "text"),
    "package": ("package name", "bundle id", "package", "app id"),
    "installer": ("installer", "installer package"),
    "version": ("version", "version name"),
}
CALL_WORDS = {
    "incoming": CallType.INCOMING,
    "outgoing": CallType.OUTGOING,
    "missed": CallType.MISSED,
    "voicemail": CallType.VOICEMAIL,
    "rejected": CallType.REJECTED,
    "blocked": CallType.BLOCKED,
}
SMS_WORDS = {
    "received": SmsDirection.RECEIVED,
    "inbox": SmsDirection.RECEIVED,
    "incoming": SmsDirection.RECEIVED,
    "sent": SmsDirection.SENT,
    "outgoing": SmsDirection.SENT,
    "draft": SmsDirection.DRAFT,
    "outbox": SmsDirection.OUTBOX,
    "failed": SmsDirection.FAILED,
    "queued": SmsDirection.QUEUED,
}


def _campo(fila: RawValues, campo: str) -> str | None:
    claves = {k.strip().lower(): k for k in fila}
    for alias in ALIAS[campo]:
        if alias in claves:
            valor = fila[claves[alias]]
            return valor if valor not in {"", None} else None
    return None


def _fecha(valor: str | None) -> tuple[datetime | None, bool]:
    """ALEAPP exporta fechas como texto; sin zona se asume UTC (inferencia)."""
    if not valor:
        return None, False
    try:
        fecha = dateparser.parse(valor)
    except (ValueError, OverflowError):
        return None, False
    if fecha.tzinfo is None:
        return fecha.replace(tzinfo=UTC), True
    return fecha.astimezone(UTC), False


def _codigo(valor: str | None, palabras: dict[str, int]) -> tuple[int | None, int | None]:
    """(código numérico literal, código deducido de una palabra)."""
    if valor is None:
        return None, None
    numero = to_int(valor)
    if numero is not None:
        return numero, numero
    texto = valor.lower()
    for palabra, codigo in palabras.items():
        if palabra in texto:
            return None, int(codigo)
    return None, None


class AleappTsvParser(BaseParser):
    name = "aleapp_tsv"

    def detect_format(self, path: Path) -> str | None:
        if path.suffix.lower() != ".tsv":
            return None
        for kind, patron in KINDS:
            if patron.search(path.stem):
                return f"aleapp_tsv_{kind}"
        return None

    def _parse(self, path: Path, fmt: str, ctx: ParseContext) -> Result:
        texto, _ = read_text(path)
        lector = csv.DictReader(io.StringIO(texto), delimiter="\t")
        filas: list[RawValues] = [
            {str(k): v for k, v in f.items() if k is not None} for f in lector
        ]
        kind = fmt.removeprefix("aleapp_tsv_")
        registros: list[ArtifactRecord] = []
        avisos: list[ParseIssue] = []
        nota = ("campo asignado por nombre de columna de ALEAPP",)
        for i, fila in enumerate(filas, start=2):
            if kind == "calls":
                fecha, supuesta = _fecha(_campo(fila, "date"))
                literal, codigo = _codigo(_campo(fila, "type"), dict(CALL_WORDS))
                registros.append(
                    CallRecord(
                        call_id=str(i),
                        number_raw=_campo(fila, "number"),
                        number_normalized=normalize_phone(_campo(fila, "number")),
                        timestamp_utc=fecha,
                        timestamp_raw=_campo(fila, "date"),
                        duration_seconds=to_int(_campo(fila, "duration")),
                        call_type=code_to_enum(CallType, codigo),
                        type_code=literal,
                        name=_campo(fila, "name"),
                        certainty=Certainty.INFERENCE,
                        notes=nota + (("fecha sin zona: se asumió UTC",) if supuesta else ()),
                        raw=fila,
                    )
                )
            elif kind == "sms":
                fecha, supuesta = _fecha(_campo(fila, "date"))
                literal, codigo = _codigo(_campo(fila, "type"), dict(SMS_WORDS))
                registros.append(
                    SmsMessage(
                        message_id=str(i),
                        address_raw=_campo(fila, "number"),
                        address_normalized=normalize_phone(_campo(fila, "number")),
                        timestamp_utc=fecha,
                        timestamp_raw=_campo(fila, "date"),
                        direction=code_to_enum(SmsDirection, codigo),
                        type_code=literal,
                        body=_campo(fila, "body"),
                        certainty=Certainty.INFERENCE,
                        notes=nota + (("fecha sin zona: se asumió UTC",) if supuesta else ()),
                        raw=fila,
                    )
                )
            elif kind == "contacts":
                numero = _campo(fila, "number")
                registros.append(
                    Contact(
                        contact_id=str(i),
                        display_name=_campo(fila, "name"),
                        numbers=(
                            ContactNumber(
                                number_raw=numero, number_normalized=normalize_phone(numero)
                            ),
                        )
                        if numero
                        else (),
                        certainty=Certainty.INFERENCE,
                        notes=nota,
                        raw=fila,
                    )
                )
            elif kind == "apps":
                paquete = _campo(fila, "package")
                if not paquete:
                    avisos.append(ParseIssue(location=f"línea {i}", message="fila sin paquete"))
                    continue
                registros.append(
                    InstalledApp(
                        package=paquete,
                        installer=_campo(fila, "installer"),
                        version_name=_campo(fila, "version"),
                        sources=(fmt,),
                        certainty=Certainty.INFERENCE,
                        notes=nota,
                        raw=fila,
                    )
                )
        return registros, [], avisos
