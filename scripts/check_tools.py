"""Comprueba las herramientas necesarias para AFA sin instalar ni modificar nada.

Uso:  python scripts/check_tools.py
Funciona igual en Windows y Linux (solo usa la biblioteca estándar).
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys

HERRAMIENTAS = {
    "adb": (["version"], "AFA_ADB_PATH"),
    "git": (["--version"], None),
    "androidqf": (["-version"], "AFA_ANDROIDQF_PATH"),
}


def ejecutar(cmd: list[str]) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"error: {exc}"
    salida = (r.stdout or r.stderr).strip()
    return salida.splitlines()[0] if salida else "sin salida"


def main() -> int:
    print(f"Sistema   : {platform.system()} {platform.release()} ({platform.machine()})")
    print(f"Python    : {sys.version.split()[0]} en {sys.executable}")
    ok_py = sys.version_info[:2] == (3, 12)
    print(f"  -> {'OK' if ok_py else 'AVISO: se requiere Python 3.12'}")
    for nombre, (args, env) in HERRAMIENTAS.items():
        ruta = (os.environ.get(env) if env else None) or shutil.which(nombre)
        if not ruta:
            print(f"{nombre:<10}: NO ENCONTRADO" + (f" (PATH o {env})" if env else ""))
            continue
        print(f"{nombre:<10}: {ruta} -> {ejecutar([ruta, *args])}")
    aleapp = os.environ.get("AFA_ALEAPP_PATH")
    print(f"aleapp    : {aleapp or 'NO CONFIGURADO (AFA_ALEAPP_PATH)'}")
    for mod in ["PySide6", "pydantic", "reportlab", "jinja2", "defusedxml", "platformdirs"]:
        try:
            m = __import__(mod)
            print(f"{mod:<10}: {getattr(m, '__version__', 'instalado')}")
        except ImportError:
            print(f"{mod:<10}: no instalado en este entorno")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
