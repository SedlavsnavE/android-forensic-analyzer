"""Configuración multiplataforma de AFA.

Las evidencias reales se guardan **fuera del repositorio**: por defecto en
``platformdirs.user_data_dir("AFA")/cases`` y, si existe, en la ruta indicada por la
variable de entorno ``AFA_CASES_DIR``.
"""

import os
from datetime import UTC, datetime
from pathlib import Path

import platformdirs

from afa.core.errors import ConfigError

APP_NAME = "AFA"
ENV_CASES_DIR = "AFA_CASES_DIR"


def cases_dir(env: dict[str, str] | None = None) -> Path:
    """Devuelve la carpeta raíz de los casos (no la crea).

    ``env`` permite inyectar variables de entorno en pruebas; por defecto ``os.environ``.
    """
    entorno = os.environ if env is None else env
    valor = entorno.get(ENV_CASES_DIR, "").strip()
    if valor:
        ruta = Path(valor).expanduser()
        if not ruta.is_absolute():
            raise ConfigError(f"{ENV_CASES_DIR} debe ser una ruta absoluta: {valor!r}")
        return ruta
    return Path(platformdirs.user_data_dir(APP_NAME, appauthor=False)) / "cases"


def app_log_dir() -> Path:
    """Carpeta del log de aplicación (independiente de los logs por caso)."""
    return Path(platformdirs.user_log_dir(APP_NAME, appauthor=False))


def utc_now() -> datetime:
    """Fecha y hora actual en UTC con zona horaria explícita."""
    return datetime.now(UTC)


def iso_utc(momento: datetime) -> str:
    """Formato ISO-8601 en UTC terminado en ``Z`` (estable entre plataformas)."""
    if momento.tzinfo is None:
        raise ValueError("Se requiere una fecha con zona horaria")
    return momento.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_iso_utc(texto: str) -> datetime:
    """Inverso de :func:`iso_utc`; acepta también ``+00:00``."""
    momento = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    if momento.tzinfo is None:
        raise ValueError(f"Fecha sin zona horaria: {texto!r}")
    return momento.astimezone(UTC)
