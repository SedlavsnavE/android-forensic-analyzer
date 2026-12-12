"""Patrones en texto de SMS (enlaces, acortadores, códigos OTP) y enmascarado.

Solo se **marca** el patrón: el texto del mensaje nunca se copia a los hallazgos, y
los códigos se enmascaran por completo.
"""

import re
from dataclasses import dataclass

SHORTENERS = frozenset(
    {
        "bit.ly",
        "bitly.com",
        "tinyurl.com",
        "t.co",
        "goo.gl",
        "ow.ly",
        "is.gd",
        "buff.ly",
        "cutt.ly",
        "rebrand.ly",
        "rb.gy",
        "shorturl.at",
        "tiny.cc",
        "s.id",
        "t.ly",
        "v.gd",
        "lnkd.in",
        "acortar.link",
    }
)

_URL = re.compile(
    r"(?i)\b(?:https?://|www\.)?((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24})"
    r"(?::\d{2,5})?(/[^\s]*)?"
)
_TLD_COMUNES = re.compile(
    r"(?i)\.(com|net|org|info|io|ly|co|me|gl|gy|at|cc|id|in|link|app|xyz|top|site|online|"
    r"es|mx|pa|ar|cl|pe|uk|de|fr|br|us|ru|cn|tk|ml|ga|cf|gq|click|live|shop)$"
)
_OTP_CLAVE = re.compile(
    r"(?i)(c[oó]digo|code|otp|verificaci[oó]n|verification|clave|pin|token|contrase[nñ]a|"
    r"password|passcode|g-\d)"
)
_OTP_NUM = re.compile(r"(?<![\d.,/:-])(\d{4,8})(?![\d,/:-]|\.\d)")
_ESQUEMA = re.compile(r"(?i)^(https?://|www\.)")


@dataclass(frozen=True)
class LinkMatch:
    domain: str
    shortener: bool
    explicit_scheme: bool


def find_links(texto: str | None) -> list[LinkMatch]:
    """Dominios enlazados en ``texto``. Se exige esquema/``www.`` o un TLD habitual."""
    if not texto:
        return []
    salida: list[LinkMatch] = []
    for m in _URL.finditer(texto):
        if m.start() > 0 and texto[m.start() - 1] == "@":
            continue  # dirección de correo, no enlace
        dominio = m.group(1).lower().rstrip(".")
        explicito = bool(_ESQUEMA.match(m.group(0)))
        if not explicito and not _TLD_COMUNES.search(dominio):
            continue
        if not explicito and re.fullmatch(r"[\d.]+", dominio):
            continue
        base = dominio[4:] if dominio.startswith("www.") else dominio
        salida.append(LinkMatch(base, base in SHORTENERS, explicito))
    return salida


def find_otp(texto: str | None) -> list[str]:
    """Códigos de 4 a 8 dígitos acompañados de una palabra clave de verificación."""
    if not texto or not _OTP_CLAVE.search(texto):
        return []
    return [m.group(1) for m in _OTP_NUM.finditer(texto)]


def mask_code(codigo: str) -> str:
    """Enmascara un código por completo conservando solo su longitud."""
    return "•" * len(codigo)


def mask_number(numero: str | None, visibles: int = 3) -> str:
    """Enmascara un número de teléfono dejando visibles los últimos dígitos."""
    if not numero:
        return "(desconocido)"
    digitos = [c for c in numero if c.isdigit()]
    if len(digitos) <= visibles:
        return "•" * len(digitos)
    return "•" * (len(digitos) - visibles) + "".join(digitos[-visibles:])


def mask_text(texto: str | None) -> str:
    """Texto de un SMS para listados: enlaces y códigos OTP enmascarados.

    Los enlaces se sustituyen por ``[enlace: dominio]`` y, si el mensaje contiene una
    palabra clave de verificación, cada código de 4 a 8 dígitos se sustituye por puntos
    (mismo criterio que :func:`find_otp` y los hallazgos).
    """
    if not texto:
        return ""
    salida = texto
    if _OTP_CLAVE.search(salida):
        salida = _OTP_NUM.sub(lambda m: mask_code(m.group(1)), salida)
    dominios = {e.domain for e in find_links(salida)}
    if not dominios:
        return salida

    def _sustituir(m: re.Match[str]) -> str:
        if m.start() > 0 and salida[m.start() - 1] == "@":
            return m.group(0)
        dominio = m.group(1).lower().rstrip(".")
        base = dominio[4:] if dominio.startswith("www.") else dominio
        return f"[enlace: {base}]" if base in dominios else m.group(0)

    return _URL.sub(_sustituir, salida)
