# Android Forensic Analyzer (AFA)

Herramienta de escritorio multiplataforma (Windows 11 y Linux) para la **adquisición lógica, el análisis
y la generación de informes forenses de dispositivos Android**. Proyecto semestral de la asignatura
Ciberinformática, Tema 5: *Análisis Forense de Dispositivos Android*.

> Estado: **en desarrollo** (fases 1–4 completadas: requisitos, entorno, Skills y arquitectura).

## Qué hace
AFA implementa las seis etapas de una investigación forense digital:

1. **Gestión del caso**: número, nombre, investigador, fecha, tipo de evidencia, descripción y observaciones.
2. **Identificación de la evidencia**: marca, modelo, serie, versión de Android, nombre, almacenamiento, aplicaciones y fecha de adquisición.
3. **Verificación de integridad**: SHA-256 (más MD5 y SHA-1) antes del análisis, manifiesto de evidencias y cadena de custodia encadenada por hash.
4. **Análisis especializado**: dispositivo, contactos, SMS, llamadas (entrantes, salientes, perdidas), aplicaciones instaladas e información del sistema.
5. **Generación de hallazgos**: estadísticas, cruces, patrones de actividad, aplicaciones de origen desconocido y línea temporal.
6. **Informe técnico** automático en HTML y PDF.

Modalidades de trabajo:
- **A. Dispositivo conectado por ADB** (sin root), con adquisición propia o mediante **AndroidQF**.
- **B. Importación de extracciones existentes** (AndroidQF, salidas de AFA, extracciones completas analizables con **ALEAPP**).

## Tecnologías
Python 3.12 · PySide6 · SQLite · ADB · AndroidQF · ALEAPP · Pydantic · Jinja2 · ReportLab · pytest · Ruff · Mypy

## Instalación rápida
**Windows 11 (PowerShell):**
```powershell
.\scripts\setup_env_windows.ps1
.\.venv-win\Scripts\Activate.ps1
```
**Linux (Arch / CachyOS / Ubuntu):**
```bash
./scripts/setup_env_linux.sh
source .venv-linux/bin/activate
```
Comprobar herramientas: `python scripts/check_tools.py`

Herramientas externas (cada una en su propia carpeta, fuera del entorno de AFA):
- ADB: Android SDK Platform-Tools (o `android-tools` en Arch/CachyOS).
- AndroidQF: binario oficial de `mvt-project/androidqf` → variable `AFA_ANDROIDQF_PATH`.
- ALEAPP: repositorio `abrignoni/ALEAPP` con su propio venv → variable `AFA_ALEAPP_PATH`.

## Estructura
```
src/afa/        motor forense (core, acquisition, parsers, analysis, integrity, database, reporting, tools) e interfaz (ui)
tests/          pruebas unitarias e integración (pytest)
docs/           requisitos, plan, manuales
scripts/        preparación de entornos y utilidades
sample_data/    datos de prueba sintéticos (sin datos personales)
reports/        informes de ejemplo
```

## Principios forenses
Preservación de originales, hash antes del análisis, sin modificar la evidencia, registro de todas
las operaciones, distinción entre hechos, inferencias y sospechas, y documentación de las limitaciones
de una adquisición lógica sin root. Las evidencias reales nunca se guardan en el repositorio.

## Documentación
- [Requisitos](docs/requisitos.md) · [Plan de desarrollo](docs/plan_desarrollo.md)
- Manual de instalación y manual de usuario: *pendiente (Fase 12)*
- Video demostrativo: *pendiente*

## Licencia
MIT. Ver [LICENSE](LICENSE).
