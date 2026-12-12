"""Contrato común de los parsers de AFA.

Un parser: valida el archivo, identifica su formato, procesa los registros conservando
los valores originales, normaliza, registra errores por registro sin abortar, identifica
la fuente (ruta, SHA-256, parser y versión) y no tiene efectos secundarios.
"""

import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field

from afa.integrity.hashing import hash_file
from afa.parsers.models import ArtifactRecord

log = logging.getLogger(__name__)


class ValidationResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    ok: bool
    reason: str | None = None


class ParseIssue(BaseModel):
    model_config = ConfigDict(frozen=True)

    location: str | None = None
    message: str


class SourceInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    path: str  # relativa a la carpeta del caso (o absoluta si no se indicó caso), POSIX
    sha256: str
    size: int
    parser: str
    parser_version: str
    format: str


class ParseResult(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    source: SourceInfo
    records: list[ArtifactRecord] = Field(default_factory=list)
    errors: list[ParseIssue] = Field(default_factory=list)
    warnings: list[ParseIssue] = Field(default_factory=list)


@dataclass(frozen=True)
class ParseContext:
    """Información auxiliar: zona horaria del dispositivo para fechas locales."""

    device_timezone: str | None = None


def adb_step_meta(path: Path) -> dict[str, Any] | None:
    """``<paso>.meta.json`` junto a ``<paso>.stdout`` (adquisición ADB de AFA)."""
    if not path.name.endswith(".stdout"):
        return None
    meta = path.with_name(path.name.removesuffix(".stdout") + ".meta.json")
    if not meta.is_file():
        return None
    try:
        datos = json.loads(meta.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None
    return datos if isinstance(datos, dict) else None


def adb_shell_argv(path: Path) -> tuple[str, ...] | None:
    """Argumentos tras ``shell`` del comando que produjo ``path``."""
    meta = adb_step_meta(path)
    if meta is None:
        return None
    comando = meta.get("command")
    if not isinstance(comando, list) or "shell" not in comando:
        return None
    return tuple(str(c) for c in comando[comando.index("shell") + 1 :])


class BaseParser(ABC):
    """Clase base: implementar ``detect_format`` y ``_parse``."""

    name: ClassVar[str]
    version: ClassVar[str] = "1.0"
    max_size: ClassVar[int] = 2 * 1024**3

    def validate(self, path: Path) -> ValidationResult:
        if not path.exists():
            return ValidationResult(ok=False, reason="el archivo no existe")
        if not path.is_file():
            return ValidationResult(ok=False, reason="no es un archivo regular")
        if path.stat().st_size > self.max_size:
            return ValidationResult(ok=False, reason="supera el tamaño máximo admitido")
        return ValidationResult(ok=True)

    @abstractmethod
    def detect_format(self, path: Path) -> str | None:
        """Identificador del formato, o ``None`` si este parser no aplica."""

    @abstractmethod
    def _parse(
        self, path: Path, fmt: str, ctx: ParseContext
    ) -> tuple[list[ArtifactRecord], list[ParseIssue], list[ParseIssue]]:
        """Devuelve ``(registros, errores, avisos)``."""

    def parse(
        self, path: Path, case_dir: Path | None = None, ctx: ParseContext | None = None
    ) -> ParseResult:
        validacion = self.validate(path)
        fmt = self.detect_format(path) if validacion.ok else None
        hashes = hash_file(path) if path.is_file() else None
        if case_dir is not None and path.resolve().is_relative_to(case_dir.resolve()):
            rel = PurePosixPath(*path.resolve().relative_to(case_dir.resolve()).parts).as_posix()
        else:
            rel = path.as_posix()
        fuente = SourceInfo(
            path=rel,
            sha256=hashes.sha256 if hashes else "",
            size=hashes.size if hashes else 0,
            parser=self.name,
            parser_version=self.version,
            format=fmt or "unknown",
        )
        resultado = ParseResult(source=fuente)
        if not validacion.ok:
            resultado.errors.append(ParseIssue(message=f"validación: {validacion.reason}"))
            return resultado
        if fmt is None:
            resultado.errors.append(ParseIssue(message="formato no reconocido por este parser"))
            return resultado
        try:
            registros, errores, avisos = self._parse(path, fmt, ctx or ParseContext())
        except Exception as exc:  # un archivo corrupto no debe detener el análisis
            log.exception("Error en %s procesando %s", self.name, path)
            resultado.errors.append(ParseIssue(message=f"{type(exc).__name__}: {exc}"))
            return resultado
        resultado.records.extend(registros)
        resultado.errors.extend(errores)
        resultado.warnings.extend(avisos)
        return resultado


def read_text(path: Path) -> tuple[str, bool]:
    """Texto UTF-8 con reemplazo e indicador de bytes no válidos."""
    from afa.parsers.normalize import decode_text

    return decode_text(path.read_bytes())
