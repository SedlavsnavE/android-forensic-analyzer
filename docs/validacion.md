# Validación (Fase 11)

Fecha: 2026-12-12. Equipo: Windows 11, Python 3.12 (`.venv-win`).
Este documento no contiene datos personales: los casos de prueba son sintéticos y del
caso real solo se indican estados y recuentos.

Leyenda: ✅ superado · ⚠️ superado con observaciones · ⏳ pendiente (requiere al usuario o el teléfono).

## 1. Suite automática

| Comprobación | Comando | Resultado |
|---|---|---|
| Lint | `ruff check .` | ✅ sin avisos |
| Formato | `ruff format --check .` | ✅ todos los archivos formateados |
| Tipos | `mypy src` | ✅ sin errores (75 módulos) |
| Pruebas sin dispositivo | `pytest -m "not device" --cov=afa` | ✅ 231 superadas, 2 de dispositivo excluidas; cobertura 95 % |
| Pruebas con teléfono | `pytest -m device` | ⏳ 2 omitidas: no había teléfono autorizado conectado durante la validación. Se superaron en la Fase 6 con el teléfono de prueba. |
| Linux | `.github/workflows/ci.yml` (windows-latest + ubuntu-latest) y `afa.bundle` | ⏳ pendiente de ejecución en Linux |

## 2. Flujo completo con la interfaz (caso nuevo)

Pasos: `afa` → **Investigaciones › Nuevo caso** → **Dispositivos** (detectar) →
**Adquisición** (ADB) → **Análisis** (parsear y analizar) → **Hallazgos** → **Integridad**
(verificar) → **Informes** (HTML y PDF).

| Paso | Resultado |
|---|---|
| Crear caso desde la UI | ✅ (prueba `test_ui.py` y capturas `docs/screenshots/02_cases.png`) |
| Detectar e identificar el dispositivo | ✅ con el teléfono de prueba en la Fase 6 / ⏳ repetir con la UI sobre un caso nuevo |
| Adquisición ADB desde la UI | ⏳ requiere el teléfono conectado y autorizado |
| Parseo y análisis | ✅ caso sintético (UI) y caso real AFA-PRUEBA-001 (CLI) |
| Hallazgos con certeza y severidad | ✅ caso sintético (50) y caso real (58) |
| Verificación de integridad y custodia | ✅ caso real: 2 evidencias OK, cadena válida |
| Informe HTML + PDF desde la UI | ✅ vista Informes en segundo plano (`docs/screenshots/15_reports.png`) |

Observación: el caso real se creó inicialmente en la carpeta de datos que Windows asigna a la
app desde la que se ejecutó AFA (almacenamiento virtualizado). Se trasladó a la carpeta del
usuario (ver sección 5).

## 3. Robustez

| Escenario | Cómo se probó | Resultado esperado | Resultado |
|---|---|---|---|
| Teléfono desconectado durante la adquisición | `test_adquisicion_con_desconexion_a_mitad` (ADB devuelve `device not found` tras 12 comandos) | Los pasos restantes se registran como limitación (`ACQUISITION_LIMITATION`); lo obtenido se sella, es de solo lectura y verifica OK | ✅ |
| Ídem con el teléfono real (quitar el cable a mitad) | manual | igual que arriba | ⏳ requiere el teléfono |
| Adquirir sin teléfono conectado | `afa-cli acquire` | Error claro, código 1, sin crear evidencia | ✅ «No hay ningún dispositivo conectado…» |
| Tiempo agotado en un comando | `test_adquisicion_continua_tras_timeout` | Se documenta y la adquisición continúa | ✅ |
| Archivo de evidencia modificado | se añadió un byte a `raw/sms.stdout` de un caso sintético | `verify` → FAILED (código 2); `parse` bloqueado; el informe se genera con advertencia destacada (código 2) | ✅ |
| Cadena de custodia alterada | `test_reporting.py` (evento 2 modificado) | Informe con «ROTA en el evento 2» | ✅ |
| Carpeta de caso inexistente | `afa-cli verify/report --case-dir <no_existe>` | Error claro, código 1 | ✅ «No existe la base de datos del caso…» |
| Importar ruta inexistente | `afa-cli import <no_existe>` | Error claro, código 1 | ✅ «La ruta a importar no existe…» |
| SMS con HTML/JS malicioso | SMS sintético con `<script>` e `<img onerror>` | Escapado en HTML y PDF; sin ejecución (CSP sin scripts) | ✅ |
| Celda más alta que una página (lista de permisos) | `test_pdf_celda_mas_alta_que_una_pagina` | El PDF divide la fila y se genera | ✅ (fallo real corregido en la Fase 10) |
| Caracteres sin glifo en la fuente del PDF | `test_pdf_avisa_de_glifos_que_faltan` | Nota tipográfica con los códigos Unicode; el HTML los conserva | ✅ |

## 4. Informe del caso real

| Modo | Páginas PDF | Integridad previa |
|---|---|---|
| Anexos completos (`--annex full`) | 319 | OK |
| Anexos resumidos (`--annex summary`, por defecto) | 76 | OK |

El HTML conserva siempre los listados completos.

## 5. Traslado del caso real a `Documentos\AFA\cases`

Decisión del usuario: guardar los casos en `Documentos\AFA\cases` (ruta real de Documentos,
sin redirección a OneDrive).

| Paso | Resultado |
|---|---|
| Variable de usuario `AFA_CASES_DIR` = `%USERPROFILE%\Documents\AFA\cases` | ✅ `afa` y `afa-cli` la usan por defecto (procesos nuevos) |
| Copia con `afa-cli transfer` (copy2: conserva fechas y solo lectura) | ✅ 113 archivos, 107 de solo lectura en origen y destino |
| SHA-256 de cada archivo origen = destino (antes de abrir la copia) | ✅ |
| Comprobación independiente con `Get-FileHash` | ✅ solo difieren `case.db` y `logs/afa.log`, que cambian al abrir la copia para registrar la verificación y el traslado |
| `afa-cli verify` sobre la copia | ✅ 2 evidencias OK, cadena de custodia válida |
| Evento `CASE_TRANSFERRED` en la custodia de la copia | ✅ origen, destino, nº de archivos y hash del conjunto |
| Borrado del original (solo tras volver a hashearlo y coincidir) | ✅ |
| La ruta nueva es visible fuera de la app (`cmd /c dir`) | ✅ |

## 6. Pendiente para el usuario

1. Conectar el teléfono y ejecutar `pytest -m device`.
2. Repetir el flujo de la sección 2 con la UI sobre un caso nuevo, incluida la adquisición ADB.
3. Desconectar el cable durante una adquisición y comprobar que la evidencia parcial verifica OK.
