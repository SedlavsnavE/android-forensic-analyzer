# CLAUDE.md — Android Forensic Analyzer (AFA)

Proyecto semestral de Ciberinformática (Tema 5: Análisis Forense de Dispositivos Android).
Fuente principal de requisitos: `docs/enunciado_proyecto_semestral.pdf` y su análisis en `docs/requisitos.md`.
Plan de trabajo por fases: `docs/plan_desarrollo.md`.

## Reglas forenses permanentes (no negociables)
1. **Preservar siempre los archivos originales.** Se trabaja sobre copias verificadas dentro de la carpeta del caso.
2. **Calcular SHA-256 antes de cualquier análisis** y verificarlo de nuevo antes de generar el informe.
3. **No inventar resultados.** Si un dato no se obtuvo, se muestra como no disponible y se explica el motivo.
4. **Diferenciar hechos, inferencias y sospechas** en modelos, interfaz e informes (`certainty: fact | inference | suspicion`).
5. **Documentar las limitaciones de adquisición** (sin root, adquisición lógica en vivo, restricciones del fabricante, etc.).
6. **No modificar evidencias originales.** SQLite en modo `ro&immutable`, carpetas `raw/` en solo lectura, sin comandos ADB que escriban en el dispositivo.
7. **Registrar todas las operaciones** en el log del caso y en la cadena de custodia encadenada por hash.
8. **Usar rutas compatibles con Windows y Linux**: `pathlib`, `platformdirs`, sin separadores escritos a mano.
9. **Mantener independientes la interfaz y el motor forense**: nada fuera de `src/afa/ui` importa PySide6.
10. **Escribir pruebas para cada funcionalidad** (pytest, fixtures sintéticos).
11. **No declarar terminada una funcionalidad sin probarla** (pruebas + Ruff + Mypy en verde).

## Reglas de trabajo para Claude
- Leer la Skill correspondiente antes de trabajar en cada área (`.claude/skills/`):
  `android-forensics`, `forensic-acquisition`, `artifact-analysis`, `evidence-integrity`, `forensic-reporting`, `python-quality`.
- No asumir acceso root ni acceso a datos privados que Android no permita obtener.
- No sobrescribir código existente sin revisarlo antes.
- Pedir autorización antes de instalar herramientas, cambiar configuración global o tocar archivos fuera del proyecto.
- Al terminar cada fase: ejecutar las pruebas, y resumir lo implementado, los errores y lo pendiente.
- Nunca incluir datos personales reales (contactos, SMS, números) en el repositorio, en los fixtures ni en capturas públicas.
- Las evidencias reales viven **fuera del repositorio** (por defecto en `platformdirs.user_data_dir("AFA")/cases`, configurable con `AFA_CASES_DIR`).
- AndroidQF y ALEAPP son herramientas externas con su propio entorno: nunca se instalan en el venv de AFA.

## Estructura
```
src/afa/
  core/         servicios, modelos de dominio, configuración, errores
  acquisition/  adquisición ADB y orquestación AndroidQF; importación de extracciones
  parsers/      parsers independientes por formato
  analysis/     estadísticas, cruces, motor de hallazgos, línea temporal
  integrity/    hashing, manifiestos, verificación, cadena de custodia
  database/     esquema y repositorios SQLite por caso
  reporting/    informes HTML (Jinja2) y PDF (ReportLab)
  ui/           interfaz PySide6 (solo consume core)
  tools/        adaptadores de herramientas externas (adb, androidqf, aleapp)
tests/ docs/ scripts/ sample_data/ reports/
```

## Comandos
- Entorno Windows: `py -3.12 -m venv .venv-win` → `.venv-win\Scripts\activate` → `pip install -e ".[dev]"`
- Entorno Linux: `python3.12 -m venv .venv-linux` → `source .venv-linux/bin/activate` → `pip install -e ".[dev]"`
- Calidad: `ruff check . && ruff format --check . && mypy src`
- Pruebas: `pytest -m "not device" --cov=afa`
- Ejecutar: `afa` (interfaz) / `afa-cli` (motor sin interfaz)
