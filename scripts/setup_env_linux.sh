#!/usr/bin/env bash
# Crea el entorno virtual de AFA para Linux (.venv-linux). Probado para Arch/CachyOS y Ubuntu.
# Requisitos del sistema (no se instalan automáticamente):
#   Arch/CachyOS: sudo pacman -S python312 android-tools android-udev   (python312 desde AUR si hace falta)
#   Ubuntu/Debian: sudo apt install python3.12-venv adb
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3.12}"
"$PY" -m venv .venv-linux
.venv-linux/bin/python -m pip install --upgrade pip
.venv-linux/bin/python -m pip install -e ".[dev]"
.venv-linux/bin/python scripts/check_tools.py
echo "Activar con: source .venv-linux/bin/activate"
