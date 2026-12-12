"""Adaptador de AndroidQF (mvt-project/androidqf) como herramienta externa.

AndroidQF es un binario independiente: nunca se instala en el venv de AFA. AFA lo
ejecuta como proceso, con el ``adb`` del propio AFA en el ``PATH`` del proceso hijo
(así ambos usan el mismo servidor y versión de adb) y la entrada estándar cerrada.

Compatibilidad de versiones:

* Versiones con opciones desatendidas (``-backup``/``-download`` en la ayuda): una sola
  ejecución ``-n -backup none -download none -intrusion-logs no``.
* Versiones sin ellas (p. ej. 1.8.3): una ejecución por módulo seguro (``-m <módulo>``),
  cada una en su subcarpeta, porque cada ejecución reescribe ``acquisition.json``.

AndroidQF escribe ``hashes.csv`` con rutas absolutas y calcula el hash de
``command.log`` antes de terminar de escribirlo y el de ``hashes.csv`` cuando aún está
vacío: esas dos discrepancias son esperables y se informan aparte.
"""

import csv
import io
import logging
import os
import re
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath

from afa.core.errors import AcquisitionError
from afa.integrity.hashing import hash_file

log = logging.getLogger(__name__)

SAFE_MODULES: tuple[str, ...] = (
    "getprop",
    "settings",
    "environment",
    "selinux",
    "mounts",
    "root_binaries",
    "processes",
    "services",
    "dumpsys",
    "packages",
)
# Módulos por defecto en modo por módulo. ``packages`` queda fuera: en 1.8.3 pregunta
# de forma interactiva si descargar los APK y, con la entrada cerrada, falla sin generar
# packages.json (comprobado con un teléfono real). Las apps se obtienen con el ADB de AFA.
DEFAULT_MODULES: tuple[str, ...] = tuple(m for m in SAFE_MODULES if m != "packages")
_ERROR_MODULO = re.compile(r"^\s*ERROR:\s*(.+)$", re.MULTILINE)


def module_errors(stdout: bytes, stderr: bytes) -> list[str]:
    """Errores que AndroidQF informa por consola aunque termine con código 0."""
    texto = _ANSI.sub("", (stdout + b"\n" + stderr).decode("utf-8", errors="replace"))
    return [m.strip() for m in _ERROR_MODULO.findall(texto)]


MODULE_TIMEOUTS: dict[str, float] = {"packages": 1800.0, "dumpsys": 900.0}
DEFAULT_TIMEOUT = 600.0
SELF_HASH_EXCEPTIONS = frozenset({"command.log", "hashes.csv"})
_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


@dataclass(frozen=True)
class AndroidQFCapabilities:
    version: str | None
    unattended_flags: bool


@dataclass(frozen=True)
class AndroidQFRun:
    module: str | None
    argv: tuple[str, ...]
    output_dir: Path
    returncode: int
    timed_out: bool
    stdout: bytes
    stderr: bytes


@dataclass
class HashesCheck:
    """Resultado de comparar ``hashes.csv`` con los archivos presentes."""

    total: int = 0
    ok: list[str] = field(default_factory=list)
    mismatched: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    expected_exceptions: list[str] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.mismatched and not self.missing


ProcessRunner = Callable[..., subprocess.CompletedProcess[bytes]]


class AndroidQF:
    """Ejecuta AndroidQF de forma desatendida."""

    def __init__(
        self,
        binary: Path,
        adb_path: Path | None = None,
        runner: ProcessRunner = subprocess.run,
    ) -> None:
        self.binary = binary
        self.adb_path = adb_path
        self._run = runner

    def _env(self) -> dict[str, str]:
        env = dict(os.environ)
        if self.adb_path is not None:
            env["PATH"] = str(self.adb_path.parent) + os.pathsep + env.get("PATH", "")
        return env

    def _exec(self, args: Sequence[str], timeout: float) -> tuple[int, bool, bytes, bytes]:
        argv = [str(self.binary), *args]
        try:
            r = self._run(
                argv,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=timeout,
                check=False,
                env=self._env(),
            )
            return r.returncode, False, r.stdout or b"", r.stderr or b""
        except subprocess.TimeoutExpired as exc:
            return -1, True, exc.stdout or b"", exc.stderr or b""
        except OSError as exc:
            raise AcquisitionError(f"No se pudo ejecutar AndroidQF ({self.binary}): {exc}") from exc

    def capabilities(self) -> AndroidQFCapabilities:
        _, _, out, err = self._exec(["-h"], 30)
        ayuda = _ANSI.sub("", (out + err).decode("utf-8", errors="replace"))
        _, _, vout, verr = self._exec(["-version"], 30)
        texto = _ANSI.sub("", (vout + verr).decode("utf-8", errors="replace"))
        m = re.search(r"version:\s*v?([0-9][\w.\-]*)", texto, re.IGNORECASE)
        return AndroidQFCapabilities(
            version=m.group(1) if m else None,
            unattended_flags=bool(re.search(r"^\s*-backup\b", ayuda, re.MULTILINE)),
        )

    def build_runs(
        self,
        serial: str,
        output_dir: Path,
        caps: AndroidQFCapabilities,
        modules: Sequence[str] = DEFAULT_MODULES,
        sms_backup: bool = False,
    ) -> list[tuple[str | None, tuple[str, ...], Path]]:
        """Plan de ejecuciones: ``(módulo, argumentos, carpeta de salida)``."""
        if caps.unattended_flags:
            args = (
                "-n",
                "-backup",
                "sms" if sms_backup else "none",
                "-download",
                "none",
                "-intrusion-logs",
                "no",
                "-serial",
                serial,
                "-output",
                str(output_dir),
            )
            return [(None, args, output_dir)]
        if sms_backup:
            raise AcquisitionError(
                f"AndroidQF {caps.version or ''} no admite el backup de SMS desatendido: "
                "ejecútelo de forma interactiva o use una versión con la opción -backup."
            )
        for mod in modules:
            if mod not in SAFE_MODULES:
                raise AcquisitionError(f"Módulo de AndroidQF no permitido: {mod}")
        return [
            (mod, ("-s", serial, "-o", str(output_dir / mod), "-m", mod), output_dir / mod)
            for mod in modules
        ]

    def run(
        self,
        serial: str,
        output_dir: Path,
        modules: Sequence[str] = DEFAULT_MODULES,
        sms_backup: bool = False,
        progress: Callable[[int, int, str], None] | None = None,
    ) -> tuple[AndroidQFCapabilities, list[AndroidQFRun]]:
        caps = self.capabilities()
        plan = self.build_runs(serial, output_dir, caps, modules, sms_backup)
        ejecuciones: list[AndroidQFRun] = []
        for i, (mod, args, salida) in enumerate(plan):
            if progress:
                progress(i, len(plan), f"androidqf {mod or 'completo'}")
            salida.mkdir(parents=True, exist_ok=True)
            timeout = MODULE_TIMEOUTS.get(mod or "", DEFAULT_TIMEOUT if mod else 3600.0)
            rc, agotado, out, err = self._exec(args, timeout)
            log.info(
                "androidqf %s -> rc=%d%s", mod or "completo", rc, " TIMEOUT" if agotado else ""
            )
            ejecuciones.append(AndroidQFRun(mod, args, salida, rc, agotado, out, err))
        if progress:
            progress(len(plan), len(plan), "androidqf terminado")
        return caps, ejecuciones


def encrypted_outputs(folder: Path) -> list[Path]:
    """Salidas cifradas con age (``key.txt`` presente al adquirir): AFA no las descifra."""
    return sorted(folder.rglob("*.age"))


def _partes(ruta: str) -> tuple[str, ...]:
    if "\\" in ruta or re.match(r"^[A-Za-z]:", ruta):
        return PureWindowsPath(ruta).parts
    return PurePosixPath(ruta).parts


def parse_hashes_csv(text: str) -> list[tuple[str, str]]:
    """Filas ``ruta,sha256`` de ``hashes.csv`` (las líneas no válidas se ignoran)."""
    filas: list[tuple[str, str]] = []
    for fila in csv.reader(io.StringIO(text)):
        if len(fila) >= 2 and _HEX64.match(fila[-1].strip()):
            filas.append((",".join(fila[:-1]).strip(), fila[-1].strip().lower()))
    return filas


def verify_hashes_csv(folder: Path) -> HashesCheck:
    """Compara ``folder/hashes.csv`` con los archivos de ``folder``.

    Las rutas de ``hashes.csv`` son absolutas en el equipo que adquirió: se relacionan
    con ``folder`` por el sufijo de ruta más largo que exista dentro de él.
    """
    resultado = HashesCheck()
    csv_path = folder / "hashes.csv"
    if not csv_path.is_file():
        return resultado
    for ruta, esperado in parse_hashes_csv(csv_path.read_text(encoding="utf-8", errors="replace")):
        resultado.total += 1
        partes = _partes(ruta)
        raiz = folder.resolve()
        local: Path | None = None
        for i in range(1, len(partes) + 1):
            sufijo = partes[-i:]
            if any(p in {"..", "."} or p.endswith(("\\", "/", ":")) for p in sufijo):
                break
            candidato = folder.joinpath(*sufijo)
            if candidato.is_file() and candidato.resolve().is_relative_to(raiz):
                local = candidato  # se queda con el sufijo más largo que exista
        if local is not None and not local.is_file():
            local = None
        nombre = PurePosixPath(*partes[-1:]).as_posix() if partes else ruta
        if local is None:
            resultado.missing.append(nombre)
            continue
        rel = local.relative_to(folder).as_posix()
        if hash_file(local).sha256 == esperado:
            resultado.ok.append(rel)
        elif rel in SELF_HASH_EXCEPTIONS:
            resultado.expected_exceptions.append(rel)
        else:
            resultado.mismatched.append(rel)
    return resultado
