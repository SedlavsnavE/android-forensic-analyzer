"""Identificación del dispositivo Android (etapa 2 del enunciado, §5.2).

Las funciones de parseo son puras: reciben la salida cruda ya guardada en disco y
devuelven valores normalizados. Un dato que el dispositivo no devolvió queda en
``None`` y su motivo en ``unavailable`` (regla: no inventar resultados).
"""

import re
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field

from afa.core.config import utc_now
from afa.tools.adb import AdbClient

_GETPROP = re.compile(r"^\[(?P<k>[^\]]+)\]:\s*\[(?P<v>.*)\]\s*$")


def parse_getprop(text: str) -> dict[str, str]:
    """``[clave]: [valor]`` → diccionario (las líneas no reconocidas se ignoran)."""
    props: dict[str, str] = {}
    for linea in text.splitlines():
        m = _GETPROP.match(linea.strip())
        if m:
            props[m["k"]] = m["v"]
    return props


def parse_df(text: str) -> tuple[int, int, int] | None:
    """Total, usado y disponible **en bytes** de la primera fila de ``df`` (bloques de 1K)."""
    for linea in text.splitlines()[1:]:
        campos = linea.split()
        if len(campos) >= 4 and all(c.isdigit() for c in campos[1:4]):
            total, usado, libre = (int(c) * 1024 for c in campos[1:4])
            return total, usado, libre
    return None


def count_packages(text: str) -> int:
    """Número de líneas ``package:`` de ``pm list packages``."""
    return sum(1 for linea in text.splitlines() if linea.startswith("package:"))


def parse_epoch(text: str) -> datetime | None:
    """Salida de ``date +%s`` → fecha UTC."""
    valor = text.strip()
    return datetime.fromtimestamp(int(valor), tz=UTC) if valor.isdigit() else None


def _limpio(valor: str | None) -> str | None:
    if valor is None:
        return None
    valor = valor.strip()
    return None if valor in {"", "null", "unknown"} else valor


class DeviceIdentification(BaseModel):
    """Datos de identificación del dispositivo exigidos por el enunciado (§5.2)."""

    model_config = ConfigDict(frozen=True)

    serial: str
    manufacturer: str | None = None
    brand: str | None = None
    model: str | None = None
    device: str | None = None
    device_name: str | None = None
    android_version: str | None = None
    sdk: int | None = None
    security_patch: str | None = None
    build_fingerprint: str | None = None
    timezone: str | None = None
    storage_total_bytes: int | None = None
    storage_used_bytes: int | None = None
    storage_available_bytes: int | None = None
    installed_apps: int | None = None
    third_party_apps: int | None = None
    system_apps: int | None = None
    acquired_utc: datetime
    device_time_utc: datetime | None = None
    clock_skew_seconds: float | None = None
    unavailable: dict[str, str] = Field(default_factory=dict)


# Claves esperadas en ``outputs`` (nombre del paso de adquisición → salida estándar).
STEP_GETPROP = "getprop"
STEP_DEVICE_NAME = "settings_device_name"
STEP_DF = "df_data"
STEP_DATE = "date"
STEP_PACKAGES = "packages_all"
STEP_PACKAGES_3 = "packages_third_party"
STEP_PACKAGES_S = "packages_system"


def build_identification(
    serial: str,
    outputs: Mapping[str, str | None],
    acquired_utc: datetime,
    host_time_at_date: datetime | None = None,
) -> DeviceIdentification:
    """Construye la identificación a partir de las salidas crudas de cada paso.

    ``outputs[paso]`` es ``None`` si el paso falló; ``host_time_at_date`` es la hora del
    host en el instante en que se ejecutó ``date +%s`` (para calcular el desfase).
    """
    faltan: dict[str, str] = {}
    props = parse_getprop(outputs.get(STEP_GETPROP) or "")
    if not props:
        faltan["getprop"] = "getprop no devolvió propiedades"

    def prop(clave: str, campo: str) -> str | None:
        v = _limpio(props.get(clave))
        if v is None and props:
            faltan[campo] = f"propiedad {clave} vacía o ausente"
        return v

    sdk_txt = prop("ro.build.version.sdk", "sdk")
    nombre = _limpio(outputs.get(STEP_DEVICE_NAME))
    if nombre is None:
        faltan["device_name"] = "settings get global device_name no devolvió valor"

    df = parse_df(outputs.get(STEP_DF) or "")
    if df is None:
        faltan["storage"] = "df /data no devolvió datos interpretables"

    def paquetes(paso: str, campo: str) -> int | None:
        salida = outputs.get(paso)
        if salida is None:
            faltan[campo] = f"falló el paso {paso}"
            return None
        return count_packages(salida)

    hora_disp = parse_epoch(outputs.get(STEP_DATE) or "")
    desfase = None
    if hora_disp is not None and host_time_at_date is not None:
        # ``date +%s`` tiene resolución de 1 s: el desfase es exacto solo a ±1 s.
        desfase = round((hora_disp - host_time_at_date).total_seconds(), 3)
    elif hora_disp is None:
        faltan["device_time"] = "date +%s no devolvió una marca de tiempo"

    return DeviceIdentification(
        serial=serial,
        manufacturer=prop("ro.product.manufacturer", "manufacturer"),
        brand=prop("ro.product.brand", "brand"),
        model=prop("ro.product.model", "model"),
        device=prop("ro.product.device", "device"),
        device_name=nombre,
        android_version=prop("ro.build.version.release", "android_version"),
        sdk=int(sdk_txt) if sdk_txt and sdk_txt.isdigit() else None,
        security_patch=prop("ro.build.version.security_patch", "security_patch"),
        build_fingerprint=prop("ro.build.fingerprint", "build_fingerprint"),
        timezone=prop("persist.sys.timezone", "timezone"),
        storage_total_bytes=df[0] if df else None,
        storage_used_bytes=df[1] if df else None,
        storage_available_bytes=df[2] if df else None,
        installed_apps=paquetes(STEP_PACKAGES, "installed_apps"),
        third_party_apps=paquetes(STEP_PACKAGES_3, "third_party_apps"),
        system_apps=paquetes(STEP_PACKAGES_S, "system_apps"),
        acquired_utc=acquired_utc,
        device_time_utc=hora_disp,
        clock_skew_seconds=desfase,
        unavailable=faltan,
    )


IDENTIFY_COMMANDS: dict[str, tuple[str, ...]] = {
    STEP_GETPROP: ("getprop",),
    STEP_DEVICE_NAME: ("settings", "get", "global", "device_name"),
    STEP_DF: ("df", "/data"),
    STEP_PACKAGES: ("pm", "list", "packages"),
    STEP_PACKAGES_3: ("pm", "list", "packages", "-3"),
    STEP_PACKAGES_S: ("pm", "list", "packages", "-s"),
    STEP_DATE: ("date", "+%s"),
}


def identify_device(
    client: AdbClient, serial: str, clock: Callable[[], datetime] = utc_now
) -> DeviceIdentification:
    """Identificación rápida (sin guardar evidencia), para la vista Dispositivos y la CLI."""
    salidas: dict[str, str | None] = {}
    hora_host: datetime | None = None
    for paso, argv in IDENTIFY_COMMANDS.items():
        res = client.shell(serial, argv)
        if paso == STEP_DATE:
            hora_host = res.started_utc + (res.finished_utc - res.started_utc) / 2
        salidas[paso] = res.text if res.returncode == 0 and not res.timed_out else None
    return build_identification(serial, salidas, clock(), hora_host)
