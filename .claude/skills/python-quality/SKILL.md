---
name: python-quality
description: Estándares de arquitectura modular, Python 3.12, PySide6, pytest, Ruff, Mypy y compatibilidad Windows/Linux para AFA. Úsala antes de escribir o revisar cualquier código Python del proyecto.
---

# Python Quality (AFA)

## Arquitectura en capas
```
ui (PySide6)  →  core (servicios/casos de uso)  →  acquisition / parsers / analysis / integrity / reporting
                                                  →  database (SQLite)      →  tools (adaptadores externos)
```
- `ui` **solo** llama a servicios de `core`. Ningún módulo fuera de `ui` importa PySide6.
- El motor forense debe poder ejecutarse sin interfaz (CLI `afa-cli` y pruebas).
- Tareas largas (adquisición, hashing, ALEAPP) en `QThreadPool`/`QRunnable` con señales de progreso; el motor expone callbacks agnósticos de Qt.
- Inyección de dependencias simple: los adaptadores externos (ADB, AndroidQF, ALEAPP) implementan un `Protocol` y se sustituyen por dobles en pruebas.

## Estilo y tipado
- Python **3.12**, `from __future__ import annotations` no necesario; usar `X | None`, `list[str]`.
- Tipado completo; `mypy --strict` sobre `src/afa` (excepto `ui`, con reglas relajadas si PySide6 lo requiere).
- Ruff: `select = ["E","F","W","I","B","UP","N","S","SIM","PTH","RUF"]`; `PTH` obliga a pathlib.
- Modelos de datos con **Pydantic v2**; dataclasses solo para estructuras internas simples.
- Nada de `print`: `logging`.
- Excepciones propias en `afa.core.errors` (`AcquisitionError`, `ParserError`, `IntegrityError`...).

## Multiplataforma
- `pathlib.Path` siempre; nunca concatenar rutas con `"/"` o `"\\"` como texto.
- Directorios de usuario con `platformdirs` (`user_data_dir("AFA")`, `user_log_dir("AFA")`).
- `subprocess.run([...], shell=False)`; ejecutable con sufijo `.exe` en Windows (`sys.platform == "win32"`).
- Codificación explícita `encoding="utf-8"` al abrir archivos de texto.
- Nombres de archivo seguros (sin `: * ? " < > |`) por Windows; timestamps en nombres como `20261212T053800Z`.
- Permisos de solo lectura: `os.chmod(p, stat.S_IREAD)` funciona en ambos (en Windows activa el atributo read-only).
- Fin de línea: `.gitattributes` con `* text=auto eol=lf`.

## Entornos virtuales
- Un venv por sistema operativo: `.venv-win/` (Windows) y `.venv-linux/` (Linux). Ambos ignorados por Git.
- ALEAPP en su propio venv (`tools/aleapp/.venv-<os>`) y AndroidQF como binario: **nunca** en el venv de AFA.

## Pruebas
- pytest + pytest-qt + pytest-cov. Estructura: `tests/unit`, `tests/integration`, `tests/fixtures`.
- Cada parser con fixtures sintéticos (nunca datos personales reales en el repositorio).
- Adaptadores externos probados con salidas grabadas (`tests/fixtures/adb/*.txt`) y un `FakeAdb`.
- Pruebas que necesitan teléfono real marcadas `@pytest.mark.device` y excluidas por defecto.
- Cobertura objetivo ≥ 80 % del motor (`src/afa` excepto `ui`).
- Comandos:
  - `ruff check . && ruff format --check .`
  - `mypy src`
  - `pytest -m "not device" --cov=afa`

## Definición de terminado
Una funcionalidad está terminada solo si: tiene pruebas que pasan, Ruff y Mypy limpios, funciona en Windows y Linux (o la diferencia está documentada) y está registrada en la documentación.
