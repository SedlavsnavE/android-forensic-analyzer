"""Adaptador ADB de AFA con lista blanca de comandos de solo lectura.

``adb shell`` concatena sus argumentos y los interpreta la shell del teléfono, por eso
cada comando se valida contra patrones exactos y se rechaza cualquier metacarácter.
Nunca se envía nada que escriba en el dispositivo (``rm``, ``pm uninstall``,
``settings put``, ``input``...).
"""

import logging
import re
import subprocess
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from afa.core.config import utc_now
from afa.core.errors import AcquisitionError

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 120.0

CONTENT_URIS = frozenset(
    {
        "content://com.android.contacts/data/phones",
        "content://com.android.contacts/contacts",
        "content://com.android.contacts/raw_contacts",
        "content://sms",
        "content://sms/inbox",
        "content://sms/sent",
        "content://sms/draft",
        "content://sms/outbox",
        "content://mms",
        "content://mms/inbox",
        "content://mms/sent",
        "content://call_log/calls",
    }
)
_NOMBRE = re.compile(r"^[A-Za-z0-9_.\-]+$")
_PROYECCION = re.compile(r"^[A-Za-z0-9_]+(:[A-Za-z0-9_]+)*$")
_RUTA_DF = re.compile(r"^/[A-Za-z0-9_./\-]*$")
_PM_FLAGS = frozenset({"-f", "-i", "-U", "-3", "-s", "-d", "-e", "-u", "--show-versioncode"})
_METACARACTERES = re.compile(r"[;&|`$<>(){}\[\]\\'\"*?!#~\s]")


class CommandNotAllowedError(AcquisitionError):
    """El comando no está en la lista blanca de solo lectura."""


def _es_valido(argv: Sequence[str]) -> bool:
    if not argv:
        return False
    cmd, *args = argv
    match cmd:
        case "getprop":
            return len(args) == 0 or (len(args) == 1 and bool(_NOMBRE.match(args[0])))
        case "settings":
            return (
                len(args) == 3
                and args[0] == "get"
                and args[1] in {"global", "secure", "system"}
                and bool(_NOMBRE.match(args[2]))
            )
        case "df":
            return all(a in {"-k", "-h"} or _RUTA_DF.match(a) for a in args)
        case "pm":
            return args[:2] == ["list", "packages"] and all(a in _PM_FLAGS for a in args[2:])
        case "dumpsys":
            return args in (["battery"], ["package"]) or (
                len(args) == 2 and args[0] == "package" and bool(_NOMBRE.match(args[1]))
            )
        case "content":
            if args[:2] != ["query", "--uri"] or len(args) < 3 or args[2] not in CONTENT_URIS:
                return False
            resto = args[3:]
            return resto == [] or (
                len(resto) == 2 and resto[0] == "--projection" and bool(_PROYECCION.match(resto[1]))
            )
        case "date":
            return args in ([], ["+%s"])
        case "uptime":
            return args == []
    return False


def validate_shell_command(argv: Sequence[str]) -> None:
    """Lanza :class:`CommandNotAllowedError` si ``argv`` no es de solo lectura conocido."""
    if any(_METACARACTERES.search(a) for a in argv) or not _es_valido(argv):
        raise CommandNotAllowedError(f"Comando ADB no permitido: {' '.join(argv)!r}")


@dataclass(frozen=True)
class AdbResult:
    """Resultado crudo de una invocación de adb."""

    args: tuple[str, ...]
    returncode: int
    stdout: bytes
    stderr: bytes
    started_utc: datetime
    finished_utc: datetime
    timed_out: bool = False

    @property
    def text(self) -> str:
        return self.stdout.decode("utf-8", errors="replace")

    @property
    def error_text(self) -> str:
        return self.stderr.decode("utf-8", errors="replace")


class AdbRunner(Protocol):
    """Ejecuta ``adb <args>``. Se sustituye por un doble (``FakeAdb``) en las pruebas."""

    def run(self, args: Sequence[str], timeout: float = DEFAULT_TIMEOUT) -> AdbResult: ...


@dataclass
class SubprocessAdbRunner:
    """Implementación real con ``subprocess.run`` sin shell."""

    adb_path: Path
    calls: list[tuple[str, ...]] = field(default_factory=list)

    def run(self, args: Sequence[str], timeout: float = DEFAULT_TIMEOUT) -> AdbResult:
        argv = (str(self.adb_path), *args)
        self.calls.append(tuple(args))
        inicio = utc_now()
        t0 = time.monotonic()
        try:
            r = subprocess.run(argv, capture_output=True, timeout=timeout, check=False)
            res = AdbResult(tuple(args), r.returncode, r.stdout, r.stderr, inicio, utc_now())
        except subprocess.TimeoutExpired as exc:
            res = AdbResult(
                tuple(args), -1, exc.stdout or b"", exc.stderr or b"", inicio, utc_now(), True
            )
        except OSError as exc:
            raise AcquisitionError(f"No se pudo ejecutar adb ({self.adb_path}): {exc}") from exc
        log.info(
            "adb %s -> rc=%d (%.2fs)%s",
            " ".join(args),
            res.returncode,
            time.monotonic() - t0,
            " TIMEOUT" if res.timed_out else "",
        )
        return res


class DeviceState(StrEnum):
    DEVICE = "device"
    UNAUTHORIZED = "unauthorized"
    OFFLINE = "offline"
    NO_PERMISSIONS = "no permissions"
    RECOVERY = "recovery"
    SIDELOAD = "sideload"
    BOOTLOADER = "bootloader"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class AdbDevice:
    serial: str
    state: DeviceState
    attributes: dict[str, str]


STATE_HELP: dict[DeviceState, str] = {
    DeviceState.UNAUTHORIZED: (
        "El teléfono no ha autorizado este equipo: desbloquéelo y acepte la huella RSA "
        "('¿Permitir depuración USB?')."
    ),
    DeviceState.OFFLINE: "Dispositivo offline: reconecte el cable o reinicie el servidor adb.",
    DeviceState.NO_PERMISSIONS: (
        "Sin permisos USB (Linux): instale reglas udev (paquete android-udev en Arch/CachyOS) "
        "y añada el usuario al grupo adbusers."
    ),
}


def parse_devices(text: str) -> list[AdbDevice]:
    """Interpreta la salida de ``adb devices -l``."""
    dispositivos: list[AdbDevice] = []
    for linea in text.splitlines():
        linea = linea.strip()
        if not linea or linea.startswith(("List of devices", "*", "adb server")):
            continue
        serial, _, resto = linea.partition(" ")
        resto = resto.strip()
        if resto.startswith("no permissions"):
            estado = DeviceState.NO_PERMISSIONS
            resto = ""
        else:
            token, _, resto = resto.partition(" ")
            try:
                estado = DeviceState(token)
            except ValueError:
                estado = DeviceState.UNKNOWN
        atributos = dict(
            par.split(":", 1) for par in resto.split() if ":" in par and not par.startswith("(")
        )
        dispositivos.append(AdbDevice(serial, estado, atributos))
    return dispositivos


class AdbClient:
    """Operaciones ADB de alto nivel; toda orden ``shell`` pasa por la lista blanca."""

    def __init__(self, runner: AdbRunner, timeout: float = DEFAULT_TIMEOUT) -> None:
        self.runner = runner
        self.timeout = timeout

    def version(self) -> AdbResult:
        return self.runner.run(["version"], timeout=30)

    def devices_raw(self) -> AdbResult:
        return self.runner.run(["devices", "-l"], timeout=30)

    def devices(self) -> list[AdbDevice]:
        res = self.devices_raw()
        if res.returncode != 0:
            raise AcquisitionError(f"adb devices falló: {res.error_text.strip()}")
        return parse_devices(res.text)

    def require_device(self, serial: str | None = None) -> AdbDevice:
        """Devuelve el dispositivo listo o explica por qué no se puede usar."""
        lista = self.devices()
        if serial is not None:
            lista = [d for d in lista if d.serial == serial]
        if not lista:
            raise AcquisitionError(
                "No hay ningún dispositivo conectado"
                + (f" con serie {serial}" if serial else "")
                + ". Active la depuración USB y conecte el cable."
            )
        if serial is None and len(lista) > 1:
            raise AcquisitionError("Hay varios dispositivos conectados: indique el número de serie")
        disp = lista[0]
        if disp.state is not DeviceState.DEVICE:
            ayuda = STATE_HELP.get(disp.state, f"Estado no utilizable: {disp.state.value}")
            raise AcquisitionError(f"{disp.serial}: {ayuda}")
        return disp

    def shell(self, serial: str, argv: Sequence[str], timeout: float | None = None) -> AdbResult:
        validate_shell_command(argv)
        return self.runner.run(["-s", serial, "shell", *argv], timeout=timeout or self.timeout)
