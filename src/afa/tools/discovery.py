"""Localización multiplataforma de herramientas externas (ADB, AndroidQF, ALEAPP).

Orden de búsqueda: ruta configurada → variable de entorno ``AFA_*_PATH`` →
``tools_external/`` del proyecto → ``PATH`` del sistema. Nunca se instala nada.
"""

import os
import shutil
import sys
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Tool(StrEnum):
    ADB = "adb"
    ANDROIDQF = "androidqf"
    ALEAPP = "aleapp"


ENV_VARS: dict[Tool, str] = {
    Tool.ADB: "AFA_ADB_PATH",
    Tool.ANDROIDQF: "AFA_ANDROIDQF_PATH",
    Tool.ALEAPP: "AFA_ALEAPP_PATH",
}


def _exe(nombre: str) -> str:
    return f"{nombre}.exe" if IS_WINDOWS else nombre


def _es_ejecutable(p: Path) -> bool:
    if not p.is_file():
        return False
    if IS_WINDOWS:
        return p.suffix.lower() == ".exe"
    return os.access(p, os.X_OK)


def _candidatos_locales(tool: Tool, tools_dir: Path) -> list[Path]:
    if tool is Tool.ADB:
        return [tools_dir / "platform-tools" / _exe("adb")]
    if tool is Tool.ANDROIDQF:
        carpeta = tools_dir / "androidqf"
        if not carpeta.is_dir():
            return []
        sistema = "windows" if IS_WINDOWS else ("darwin" if sys.platform == "darwin" else "linux")
        # Se prefiere la versión más reciente (orden inverso por nombre).
        return sorted(
            (
                p
                for p in carpeta.glob("androidqf*")
                if sistema in p.name.lower() or p.stem == "androidqf"
            ),
            reverse=True,
        )
    return [tools_dir / "ALEAPP" / "aleapp.py"]


def _valido(tool: Tool, p: Path) -> bool:
    if tool is Tool.ALEAPP:
        if p.is_dir():
            p = p / "aleapp.py"
        return p.is_file() and p.name == "aleapp.py"
    return _es_ejecutable(p)


def _normalizar(tool: Tool, p: Path) -> Path:
    if tool is Tool.ALEAPP and p.is_dir():
        return p / "aleapp.py"
    return p


def find_tool(
    tool: Tool,
    configured: Path | None = None,
    env: Mapping[str, str] | None = None,
    tools_dir: Path | None = None,
    search_path: bool = True,
) -> Path | None:
    """Devuelve la ruta de ``tool`` o ``None`` si no se encuentra.

    Para ALEAPP devuelve la ruta de ``aleapp.py`` (se ejecuta con su propio intérprete,
    ver :func:`aleapp_python`).
    """
    entorno = os.environ if env is None else env
    candidatos: list[Path] = []
    if configured is not None:
        candidatos.append(configured.expanduser())
    valor = entorno.get(ENV_VARS[tool], "").strip()
    if valor:
        candidatos.append(Path(valor).expanduser())
    candidatos.extend(_candidatos_locales(tool, tools_dir or PROJECT_ROOT / "tools_external"))
    for c in candidatos:
        if _valido(tool, c):
            return _normalizar(tool, c).resolve()
    if search_path and tool is not Tool.ALEAPP:
        encontrado = shutil.which(tool.value)
        if encontrado:
            return Path(encontrado).resolve()
    return None


def aleapp_python(aleapp_script: Path) -> Path | None:
    """Intérprete del venv propio de ALEAPP (``.venv-win`` o ``.venv-linux``)."""
    raiz = aleapp_script.parent
    if IS_WINDOWS:
        candidato = raiz / ".venv-win" / "Scripts" / "python.exe"
    else:
        candidato = raiz / ".venv-linux" / "bin" / "python"
    return candidato if candidato.is_file() else None
