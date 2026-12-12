# Crea el entorno virtual de AFA para Windows 11 (.venv-win). No toca configuración global.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
py -3.12 -m venv .venv-win
& .\.venv-win\Scripts\python.exe -m pip install --upgrade pip
& .\.venv-win\Scripts\python.exe -m pip install -e ".[dev]"
& .\.venv-win\Scripts\python.exe scripts\check_tools.py
Write-Host "Activar con: .\.venv-win\Scripts\Activate.ps1"
