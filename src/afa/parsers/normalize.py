"""Normalización común: fechas, teléfonos, texto y códigos."""

import re
from datetime import UTC, datetime
from enum import IntEnum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_NO_DIGITOS = re.compile(r"[^\d]")
# Rango plausible para epoch en ms: 1990-01-01 .. 2100-01-01
_MS_MIN = 631152000000
_MS_MAX = 4102444800000


def null(valor: str | None) -> str | None:
    """``NULL``/vacío de ``content query`` → ``None``."""
    if valor is None:
        return None
    return None if valor in {"NULL", "null", ""} else valor


def epoch_ms_to_utc(valor: str | int | None) -> tuple[datetime | None, str | None]:
    """Epoch en milisegundos → (fecha UTC o ``None``, aviso o ``None``)."""
    if valor is None or (isinstance(valor, str) and null(valor) is None):
        return None, None
    try:
        ms = int(valor)
    except ValueError:
        return None, f"marca de tiempo no numérica: {valor!r}"
    if ms <= 0:
        return None, f"marca de tiempo nula o negativa ({ms})"
    if ms < _MS_MIN // 1000 * 10:  # parece estar en segundos
        ms *= 1000
    if not _MS_MIN <= ms <= _MS_MAX:
        return None, f"marca de tiempo fuera de rango ({ms})"
    return datetime.fromtimestamp(ms / 1000, tz=UTC), None


def local_to_utc(texto: str | None, tz: str | None) -> tuple[datetime | None, bool]:
    """``YYYY-MM-DD HH:MM:SS`` en hora local del dispositivo → UTC.

    Devuelve ``(fecha, supuesto)``: ``supuesto`` es ``True`` si no se conocía la zona
    horaria del dispositivo y se asumió UTC (inferencia, no hecho).
    """
    if not texto:
        return None, False
    try:
        local = datetime.strptime(texto.strip(), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None, False
    zona = None
    if tz:
        try:
            zona = ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError):
            zona = None
    if zona is None:
        return local.replace(tzinfo=UTC), True
    return local.replace(tzinfo=zona).astimezone(UTC), False


def normalize_phone(numero: str | None) -> str | None:
    """Solo dígitos, conservando ``+`` inicial. Direcciones alfanuméricas se conservan."""
    if numero is None or null(numero) is None:
        return None
    limpio = numero.strip()
    digitos = _NO_DIGITOS.sub("", limpio)
    if not digitos:
        return limpio  # remitente alfanumérico (p. ej. "BANCO")
    if sum(c.isalpha() for c in limpio) > 0:
        return limpio
    return ("+" if limpio.startswith("+") else "") + digitos


def phone_key(numero: str | None, digitos: int = 9) -> str | None:
    """Clave de cruce por los últimos dígitos (comparación = inferencia)."""
    if not numero:
        return None
    solo = _NO_DIGITOS.sub("", numero)
    return solo[-digitos:] if len(solo) >= 6 else None


def to_int(valor: str | None) -> int | None:
    valor = null(valor)
    if valor is None:
        return None
    try:
        return int(valor.strip())
    except ValueError:
        return None


def to_bool(valor: str | None) -> bool | None:
    valor = null(valor)
    if valor is None:
        return None
    v = valor.strip().lower()
    if v in {"1", "true", "yes"}:
        return True
    if v in {"0", "false", "no"}:
        return False
    return None


def code_to_enum[E: IntEnum](enum: type[E], codigo: int | None) -> E:
    """Código numérico → miembro; desconocido → ``UNKNOWN`` (el código se guarda aparte)."""
    if codigo is not None:
        try:
            return enum(codigo)
        except ValueError:
            pass
    return enum["UNKNOWN"]


def decode_text(data: bytes) -> tuple[str, bool]:
    """UTF-8 con reemplazo; indica si hubo bytes no válidos."""
    try:
        return data.decode("utf-8"), False
    except UnicodeDecodeError:
        return data.decode("utf-8", errors="replace"), True
