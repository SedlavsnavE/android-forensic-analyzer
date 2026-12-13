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
| Pruebas con teléfono | `pytest -m device` | ✅ 2 superadas (12/12/2026, teléfono de prueba autorizado; Android con depuración USB) |
| Linux y Windows en CI | `.github/workflows/ci.yml` (windows-latest + ubuntu-latest) | ✅ en verde (13/12/2026). El primer run en Ubuntu detectó dos fallos propios de Linux, ya corregidos: borrar el contenido de carpetas selladas en 0o555 al trasladar un caso, y un archivo que `.gitignore` excluía por error (`androidqf_acquisition.py`). Queda pendiente probarlo en Arch/CachyOS. |

## 2. Flujo completo con la interfaz (caso nuevo)

Pasos: `afa` → **Investigaciones › Nuevo caso** → **Dispositivos** (detectar) →
**Adquisición** (ADB) → **Análisis** (parsear y analizar) → **Hallazgos** → **Integridad**
(verificar) → **Informes** (HTML y PDF).

| Paso | Resultado |
|---|---|
| Crear caso desde la UI | ✅ (prueba `test_ui.py` y capturas `docs/screenshots/02_cases.png`) |
| Detectar e identificar el dispositivo | ✅ desde la UI (caso AFA-PRUEBA-002): estado `device`, 11 de 11 campos del §5.2 obtenidos |
| Adquisición ADB desde la UI | ✅ 16/16 pasos con progreso en vivo, 49 archivos sellados, sin limitaciones, 9 s |
| Parseo y análisis | ✅ caso sintético (UI), caso real AFA-PRUEBA-001 (CLI) y caso real AFA-PRUEBA-002 (UI) |
| Hallazgos con certeza y severidad | ✅ caso sintético (50), AFA-PRUEBA-001 (58) y AFA-PRUEBA-002 (58: 50 hechos, 7 inferencias, 1 sospecha) |
| Verificación de integridad y custodia | ✅ AFA-PRUEBA-001: 2 evidencias OK, cadena válida · AFA-PRUEBA-002 (UI): evidencia OK, cadena íntegra |
| Informe HTML + PDF desde la UI | ✅ caso sintético (`docs/screenshots/15_reports.png`) y AFA-PRUEBA-002: HTML y PDF con integridad previa OK |

Observación: el caso real se creó inicialmente en la carpeta de datos que Windows asigna a la
app desde la que se ejecutó AFA (almacenamiento virtualizado). Se trasladó a la carpeta del
usuario (ver sección 5).

## 3. Robustez

| Escenario | Cómo se probó | Resultado esperado | Resultado |
|---|---|---|---|
| Teléfono desconectado durante la adquisición | `test_adquisicion_con_desconexion_a_mitad` (ADB devuelve `device not found` tras 12 comandos) | Los pasos restantes se registran como limitación (`ACQUISITION_LIMITATION`); lo obtenido se sella, es de solo lectura y verifica OK | ✅ |
| Corte de la conexión ADB con el teléfono real (AFA-PRUEBA-003) | `adb kill-server` en el equipo 3 s después de iniciar `afa-cli acquire` (corta la conexión sin tocar el teléfono) | igual que arriba | ✅ el paso en curso (`dumpsys_package`) falló con código 255 y se registró como `ACQUISITION_LIMITATION`; adb se reinició solo y el resto de pasos continuó; 49 archivos sellados en solo lectura; `verify` OK y cadena válida |
| Quitar el cable físicamente a mitad | manual | igual que arriba | ⏳ no se hizo: la adquisición completa dura unos 9 s, demasiado poco para coordinarlo a distancia. El comportamiento con desconexión total está cubierto por `test_adquisicion_con_desconexion_a_mitad` |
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

## 6. Prueba final con el teléfono (12/12/2026, Fase 12)

Casos reales en `AFA_CASES_DIR` (fuera del repositorio). Solo se registran estados y recuentos.

| Caso | Cómo | Resultado |
|---|---|---|
| AFA-PRUEBA-002 | Flujo completo sobre la ventana real de AFA, con un script (Qt offscreen) que ejecuta las mismas acciones que los botones (vistas Investigaciones → Dispositivos → Adquisición → Análisis → Hallazgos → Integridad → Cadena de custodia → Informes) | Recuentos: 98 contactos, 793 SMS, 166 llamadas y 434 apps. Hallazgos: 58 (10 medios, 41 bajos y 7 informativos). 5 verificaciones de integridad OK. Cadena de 12 eventos íntegra. HTML y PDF generados. Ningún error en la UI. |
| AFA-PRUEBA-003 | Corte de la conexión ADB a mitad (ver sección 3) | Evidencia parcial sellada, `verify` OK y la limitación registrada en la custodia |

Observación: los SMS siguen siendo solo los recibidos (limitación de Google Messages; ver
`limitaciones_adquisicion.md`).

## 7. Pendiente para el usuario

1. Probar `afa.bundle` en Linux (Arch/CachyOS) y ejecutar `pytest`.
2. Opcional: quitar el cable físicamente durante una adquisición y comprobar que `verify` da OK.
