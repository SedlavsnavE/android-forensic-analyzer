"""Parsers de información del dispositivo y del sistema (ADB y AndroidQF).

getprop (``[k]: [v]``), settings (``clave=valor`` o valor único de ``settings get``),
``df``, ``dumpsys battery``, ``uptime``, ``date +%s``, ``acquisition.json`` de AndroidQF
y ``selinux.txt``.
"""

import json
import re
from datetime import UTC, datetime
from pathlib import Path

from afa.parsers.base import BaseParser, ParseContext, ParseIssue, adb_shell_argv, read_text
from afa.parsers.models import (
    AcquisitionInfo,
    ArtifactRecord,
    BatteryStatus,
    DeviceClock,
    Property,
    StorageInfo,
    Uptime,
)
from afa.parsers.normalize import to_bool, to_int

Result = tuple[list[ArtifactRecord], list[ParseIssue], list[ParseIssue]]
_GETPROP = re.compile(r"^\[(?P<k>[^\]]+)\]:\s*\[(?P<v>.*)\]\s*$", re.DOTALL)
_INICIO_MULTILINEA = re.compile(r"^\[[^\]]+\]:\s*\[")


class GetpropParser(BaseParser):
    name = "getprop"

    def detect_format(self, path: Path) -> str | None:
        if adb_shell_argv(path) == ("getprop",):
            return "adb_getprop"
        if path.name == "getprop.txt":
            inicio = path.read_bytes()[:1].strip()
            return (
                "androidqf_getprop_json"
                if inicio in {b"[", b"{"} and _es_json(path)
                else ("androidqf_getprop")
            )
        return None

    def _parse(self, path: Path, fmt: str, ctx: ParseContext) -> Result:
        texto, _ = read_text(path)
        registros: list[ArtifactRecord] = []
        errores: list[ParseIssue] = []
        if fmt == "androidqf_getprop_json":
            datos = json.loads(texto)
            items = (
                datos
                if isinstance(datos, list)
                else [{"name": k, "value": v} for k, v in datos.items()]
            )
            for it in items:
                if isinstance(it, dict) and "name" in it:
                    registros.append(
                        Property(
                            namespace="getprop", key=str(it["name"]), value=_str(it.get("value"))
                        )
                    )
            return registros, errores, []
        pendiente: tuple[int, str] | None = None  # valor que continúa en líneas siguientes
        for n, linea in enumerate(texto.splitlines(), start=1):
            if pendiente is not None:
                inicio, acumulado = pendiente
                acumulado += "\n" + linea
                if linea.rstrip().endswith("]"):
                    pendiente = None
                    linea, n = acumulado, inicio
                else:
                    pendiente = (inicio, acumulado)
                    continue
            elif _INICIO_MULTILINEA.match(linea) and not _GETPROP.match(linea.strip()):
                pendiente = (n, linea)
                continue
            if not linea.strip():
                continue
            m = _GETPROP.match(linea.strip())
            if m:
                registros.append(
                    Property(
                        namespace="getprop",
                        key=m["k"],
                        value=m["v"],
                        raw={"line": linea},
                    )
                )
            else:
                errores.append(ParseIssue(location=f"línea {n}", message="línea no reconocida"))
        if pendiente is not None:
            errores.append(
                ParseIssue(location=f"línea {pendiente[0]}", message="valor multilínea sin cerrar")
            )
        return registros, errores, []


class SettingsParser(BaseParser):
    name = "settings"

    def detect_format(self, path: Path) -> str | None:
        argv = adb_shell_argv(path)
        if argv and argv[:2] == ("settings", "get") and len(argv) == 4:
            return f"adb_settings_get:{argv[2]}:{argv[3]}"
        m = re.fullmatch(r"settings_(global|secure|system)\.txt", path.name)
        return f"androidqf_settings_{m.group(1)}" if m else None

    def _parse(self, path: Path, fmt: str, ctx: ParseContext) -> Result:
        texto, _ = read_text(path)
        if fmt.startswith("adb_settings_get:"):
            _, ns, clave = fmt.split(":")
            valor = texto.strip()
            return (
                [
                    Property(
                        namespace=f"settings_{ns}",
                        key=clave,
                        value=None if valor in {"", "null"} else valor,
                        raw={"stdout": texto},
                    )
                ],
                [],
                [],
            )
        ns = "settings_" + fmt.rsplit("_", 1)[1]
        registros: list[ArtifactRecord] = []
        errores: list[ParseIssue] = []
        for n, linea in enumerate(texto.splitlines(), start=1):
            if not linea.strip():
                continue
            clave, sep, valor = linea.partition("=")
            if not sep:
                errores.append(ParseIssue(location=f"línea {n}", message="sin '='"))
                continue
            registros.append(
                Property(namespace=ns, key=clave.strip(), value=valor if valor != "null" else None)
            )
        return registros, errores, []


class DfParser(BaseParser):
    name = "df"

    def detect_format(self, path: Path) -> str | None:
        argv = adb_shell_argv(path)
        return "adb_df_1k" if argv and argv[0] == "df" and "-h" not in argv else None

    def _parse(self, path: Path, fmt: str, ctx: ParseContext) -> Result:
        texto, _ = read_text(path)
        registros: list[ArtifactRecord] = []
        errores: list[ParseIssue] = []
        for n, linea in enumerate(texto.splitlines()[1:], start=2):
            c = linea.split()
            if len(c) >= 6 and all(x.isdigit() for x in c[1:4]):
                registros.append(
                    StorageInfo(
                        filesystem=c[0],
                        mount_point=" ".join(c[5:]),
                        total_bytes=int(c[1]) * 1024,
                        used_bytes=int(c[2]) * 1024,
                        available_bytes=int(c[3]) * 1024,
                        raw={"line": linea},
                    )
                )
            elif linea.strip():
                errores.append(
                    ParseIssue(location=f"línea {n}", message="fila de df no reconocida")
                )
        return registros, errores, []


class BatteryParser(BaseParser):
    name = "dumpsys_battery"

    def detect_format(self, path: Path) -> str | None:
        return "adb_dumpsys_battery" if adb_shell_argv(path) == ("dumpsys", "battery") else None

    def _parse(self, path: Path, fmt: str, ctx: ParseContext) -> Result:
        texto, _ = read_text(path)
        kv: dict[str, str | None] = {}
        for linea in texto.splitlines():
            if linea.startswith("  ") and ":" in linea:
                k, _, v = linea.strip().partition(":")
                kv.setdefault(k.strip(), v.strip())
        temp = to_int(kv.get("temperature"))
        return (
            [
                BatteryStatus(
                    level=to_int(kv.get("level")),
                    scale=to_int(kv.get("scale")),
                    status_code=to_int(kv.get("status")),
                    health_code=to_int(kv.get("health")),
                    ac_powered=to_bool(kv.get("AC powered")),
                    usb_powered=to_bool(kv.get("USB powered")),
                    temperature_c=temp / 10 if temp is not None else None,
                    raw=kv,
                )
            ],
            [],
            [] if kv else [ParseIssue(message="dumpsys battery sin pares clave: valor")],
        )


_UPTIME = re.compile(
    r"up\s+(?:(?P<d>\d+)\s+days?,\s*)?(?:(?P<h>\d+):(?P<m>\d+)|(?P<min>\d+)\s+min)"
)


class UptimeParser(BaseParser):
    name = "uptime"

    def detect_format(self, path: Path) -> str | None:
        return "adb_uptime" if adb_shell_argv(path) == ("uptime",) else None

    def _parse(self, path: Path, fmt: str, ctx: ParseContext) -> Result:
        texto, _ = read_text(path)
        m = _UPTIME.search(texto)
        segundos = None
        if m:
            dias = int(m["d"] or 0)
            horas = int(m["h"] or 0)
            minutos = int(m["m"] or m["min"] or 0)
            segundos = ((dias * 24 + horas) * 60 + minutos) * 60
        avisos = [] if m else [ParseIssue(message="formato de uptime no reconocido")]
        return (
            [Uptime(uptime_seconds=segundos, text=texto.strip(), raw={"stdout": texto})],
            [],
            avisos,
        )


class DateParser(BaseParser):
    name = "device_date"

    def detect_format(self, path: Path) -> str | None:
        return "adb_date_epoch" if adb_shell_argv(path) == ("date", "+%s") else None

    def _parse(self, path: Path, fmt: str, ctx: ParseContext) -> Result:
        texto, _ = read_text(path)
        valor = texto.strip()
        fecha = datetime.fromtimestamp(int(valor), tz=UTC) if valor.isdigit() else None
        avisos = [] if fecha else [ParseIssue(message=f"date +%s devolvió {valor!r}")]
        return [DeviceClock(device_time_utc=fecha, raw={"stdout": texto})], [], avisos


class AndroidQFAcquisitionParser(BaseParser):
    name = "androidqf_acquisition"

    def detect_format(self, path: Path) -> str | None:
        if path.name != "acquisition.json" or not _es_json(path):
            return None
        datos = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(datos, dict) and ("androidqf_version" in datos or "uuid" in datos):
            return "androidqf_acquisition_json"
        return None

    def _parse(self, path: Path, fmt: str, ctx: ParseContext) -> Result:
        datos = json.loads(path.read_text(encoding="utf-8"))
        raw = {k: _str(v) for k, v in datos.items() if not isinstance(v, (dict, list))}
        return (
            [
                AcquisitionInfo(
                    tool="androidqf",
                    tool_version=_str(datos.get("androidqf_version")),
                    started=_str(datos.get("started")),
                    completed=_str(datos.get("completed")),
                    identifier=_str(datos.get("uuid")),
                    raw=raw,
                )
            ],
            [],
            [],
        )


class SelinuxParser(BaseParser):
    name = "selinux"

    def detect_format(self, path: Path) -> str | None:
        return "androidqf_selinux" if path.name == "selinux.txt" else None

    def _parse(self, path: Path, fmt: str, ctx: ParseContext) -> Result:
        texto, _ = read_text(path)
        return [Property(namespace="selinux", key="mode", value=texto.strip() or None)], [], []


def _es_json(path: Path) -> bool:
    try:
        json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeDecodeError):
        return False
    return True


def _str(v: object) -> str | None:
    return None if v is None else str(v)
