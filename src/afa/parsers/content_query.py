"""Parser de ``adb shell content query`` (contactos, SMS y llamadas).

El formato ``Row: N col=valor, col=valor`` es ambiguo: los valores pueden contener
``", "`` y saltos de línea. Con la proyección conocida (guardada en ``meta.json``) se
corta cada fila buscando ``", <siguiente_columna>="`` en orden; la última columna se
queda con el resto, por eso la proyección de AFA pone el texto libre (``body``) al final.
Una fila empieza solo en una línea ``Row: <n> <primera_columna>=``.
"""

import re
from collections import OrderedDict
from pathlib import Path

from afa.parsers.base import BaseParser, ParseContext, ParseIssue, adb_shell_argv, read_text
from afa.parsers.models import (
    ArtifactRecord,
    CallRecord,
    CallType,
    Contact,
    ContactNumber,
    RawValues,
    SmsDirection,
    SmsMessage,
)
from afa.parsers.normalize import (
    code_to_enum,
    epoch_ms_to_utc,
    normalize_phone,
    null,
    to_bool,
    to_int,
)

URI_KIND = {
    "content://com.android.contacts/data/phones": "contacts",
    "content://sms": "sms",
    "content://sms/inbox": "sms",
    "content://sms/sent": "sms",
    "content://call_log/calls": "calls",
}
_PAR = re.compile(r"(?:^|, )([A-Za-z_][A-Za-z0-9_]*)=")


def split_rows(text: str, first_column: str | None) -> list[tuple[int, str]]:
    """Separa filas ``(índice, cuerpo)`` respetando valores con saltos de línea."""
    inicio = re.compile(
        rf"^Row: (\d+) (?={re.escape(first_column)}=)" if first_column else r"^Row: (\d+) ",
        re.MULTILINE,
    )
    marcas = list(inicio.finditer(text))
    filas: list[tuple[int, str]] = []
    for i, m in enumerate(marcas):
        fin = marcas[i + 1].start() if i + 1 < len(marcas) else len(text)
        cuerpo = text[m.end() : fin]
        if cuerpo.endswith("\n"):
            cuerpo = cuerpo[:-1]
        if cuerpo.endswith("\r"):
            cuerpo = cuerpo[:-1]
        filas.append((int(m.group(1)), cuerpo))
    return filas


def split_columns(body: str, columns: list[str] | None) -> RawValues:
    """Valores de una fila. Con proyección: corte determinista; sin ella: heurístico."""
    valores: RawValues = OrderedDict()
    if columns:
        pos = 0
        for i, col in enumerate(columns):
            prefijo = f"{col}="
            if not body.startswith(prefijo, pos):
                encontrado = body.find(f", {prefijo}", pos)
                if encontrado < 0:
                    valores[col] = None
                    continue
                pos = encontrado + 2
            pos += len(prefijo)
            fin = len(body)
            for siguiente in columns[i + 1 :]:  # la siguiente columna presente cierra el valor
                sig = body.find(f", {siguiente}=", pos)
                if sig >= 0:
                    fin = sig
                    break
            valores[col] = null(body[pos:fin])
            pos = fin
        return valores
    marcas = list(_PAR.finditer(body))
    for i, m in enumerate(marcas):
        fin = marcas[i + 1].start() if i + 1 < len(marcas) else len(body)
        valores[m.group(1)] = null(body[m.end() : fin])
    return valores


class ContentQueryParser(BaseParser):
    name = "adb_content_query"
    version = "1.0"

    def detect_format(self, path: Path) -> str | None:
        argv = adb_shell_argv(path)
        if not argv or argv[:3] != ("content", "query", "--uri") or len(argv) < 4:
            return None
        tipo = URI_KIND.get(argv[3])
        return f"adb_content_query_{tipo}" if tipo else "adb_content_query_generic"

    @staticmethod
    def _projection(path: Path) -> list[str] | None:
        argv = adb_shell_argv(path) or ()
        if "--projection" in argv:
            i = argv.index("--projection")
            if i + 1 < len(argv):
                return argv[i + 1].split(":")
        return None

    def _parse(
        self, path: Path, fmt: str, ctx: ParseContext
    ) -> tuple[list[ArtifactRecord], list[ParseIssue], list[ParseIssue]]:
        texto, reemplazos = read_text(path)
        avisos: list[ParseIssue] = []
        if reemplazos:
            avisos.append(ParseIssue(message="bytes UTF-8 no válidos sustituidos por U+FFFD"))
        if "No result found" in texto:
            return [], [], avisos
        columnas = self._projection(path)
        filas = [
            (n, split_columns(b, columnas))
            for n, b in split_rows(texto, columnas[0] if columnas else None)
        ]
        errores: list[ParseIssue] = []
        registros: list[ArtifactRecord] = []
        if fmt.endswith("_contacts"):
            registros.extend(contacts_from_rows(filas))
        elif fmt.endswith("_sms"):
            for n, raw in filas:
                sms, aviso = sms_from_row(raw, reemplazos)
                registros.append(sms)
                if aviso:
                    avisos.append(ParseIssue(location=f"Row {n}", message=aviso))
        elif fmt.endswith("_calls"):
            for n, raw in filas:
                llamada, aviso = call_from_row(raw)
                registros.append(llamada)
                if aviso:
                    avisos.append(ParseIssue(location=f"Row {n}", message=aviso))
        else:
            errores.append(ParseIssue(message=f"URI sin mapeo de artefacto ({len(filas)} filas)"))
        return registros, errores, avisos


def contacts_from_rows(filas: list[tuple[int, RawValues]]) -> list[Contact]:
    """Agrupa filas de ``data/phones`` por contacto (un contacto puede tener varios números)."""
    grupos: OrderedDict[str, list[RawValues]] = OrderedDict()
    for n, raw in filas:
        clave = raw.get("contact_id") or raw.get("raw_contact_id") or f"row{n}"
        grupos.setdefault(clave, []).append(raw)
    contactos: list[Contact] = []
    for clave, raws in grupos.items():
        numeros = tuple(
            ContactNumber(
                number_raw=r.get("data1") or r.get("number"),
                number_normalized=normalize_phone(r.get("data1") or r.get("number")),
                type_code=to_int(r.get("data2")),
                label=r.get("data3"),
            )
            for r in raws
        )
        primero = raws[0]
        contactos.append(
            Contact(
                contact_id=primero.get("contact_id") or clave,
                raw_contact_id=primero.get("raw_contact_id"),
                display_name=primero.get("display_name"),
                numbers=numeros,
                source_rows=len(raws),
                raw={f"row{i}.{k}": v for i, r in enumerate(raws) for k, v in r.items()},
            )
        )
    return contactos


def sms_from_row(raw: RawValues, reemplazos: bool = False) -> tuple[SmsMessage, str | None]:
    fecha, aviso = epoch_ms_to_utc(raw.get("date"))
    enviado, _ = epoch_ms_to_utc(raw.get("date_sent"))
    codigo = to_int(raw.get("type"))
    return (
        SmsMessage(
            message_id=raw.get("_id"),
            thread_id=raw.get("thread_id"),
            address_raw=raw.get("address"),
            address_normalized=normalize_phone(raw.get("address")),
            timestamp_utc=fecha,
            timestamp_raw=raw.get("date"),
            date_sent_utc=enviado,
            direction=code_to_enum(SmsDirection, codigo),
            type_code=codigo,
            read=to_bool(raw.get("read")),
            body=raw.get("body"),
            body_had_replacements=reemplazos and "�" in (raw.get("body") or ""),
            raw=dict(raw),
            notes=(aviso,) if aviso else (),
        ),
        aviso,
    )


def call_from_row(raw: RawValues) -> tuple[CallRecord, str | None]:
    fecha, aviso = epoch_ms_to_utc(raw.get("date"))
    codigo = to_int(raw.get("type"))
    return (
        CallRecord(
            call_id=raw.get("_id"),
            number_raw=raw.get("number"),
            number_normalized=normalize_phone(raw.get("number")),
            timestamp_utc=fecha,
            timestamp_raw=raw.get("date"),
            duration_seconds=to_int(raw.get("duration")),
            call_type=code_to_enum(CallType, codigo),
            type_code=codigo,
            name=raw.get("name"),
            raw=dict(raw),
            notes=(aviso,) if aviso else (),
        ),
        aviso,
    )
