# Análisis de requisitos — Android Forensic Analyzer (AFA)

Fuente: *Proyecto Semestral — Desarrollo de una Herramienta de Análisis Forense Digital*,
Ciberinformática, Prof. Rafael Vejarano (14 páginas, leído completo). Temática asignada: **Tema 5, Análisis Forense de Dispositivos Android**.

Leyenda de origen: **[PDF §x]** exigencia del enunciado · **[EST]** exigencia adicional del estudiante.

## 1. Fechas y entregables
| ID | Requisito | Origen |
|---|---|---|
| E1 | Video demostrativo en YouTube (~10 min) publicado **a más tardar el 15/12/2026**, enlace en el README | PDF §8.2 |
| E2 | Entrega y sustentación oral (15–20 min) el **16/12/2026** | PDF portada, §9 |
| E3 | Repositorio **público** en GitHub, software de código abierto | PDF §1, §8.1 |
| E4 | Repositorio con: código completo, README profesional, manual de instalación, manual de usuario, capturas, dependencias, licencia, evidencias de prueba permitidas | PDF §8.1 |
| E5 | Datos de prueba (dataset público o datos propios) indicados en el repositorio y usados en la demo | PDF §8.3 |
| E6 | Video en orden sugerido: problema → arquitectura → herramientas integradas → demo con datos → análisis completo → resultados → informe → valor agregado | PDF §8.2 |

## 2. Alcance funcional del Tema 5
| ID | Requisito | Origen |
|---|---|---|
| T1 | Analizar dispositivos Android mediante ADB u otras herramientas autorizadas | PDF Tema 5 |
| T2 | Información general del dispositivo | PDF Tema 5 |
| T3 | Contactos | PDF Tema 5 |
| T4 | SMS | PDF Tema 5 |
| T5 | Llamadas entrantes, salientes y perdidas | PDF Tema 5 |
| T6 | Aplicaciones instaladas | PDF Tema 5 |
| T7 | Información básica del sistema | PDF Tema 5 |
| T8 | Resultado: informe técnico del dispositivo y de la actividad identificada | PDF Tema 5 |
| T9 | Modalidad A: dispositivo conectado por ADB | EST |
| T10 | Modalidad B: importación de extracciones existentes | EST |
| T11 | Adaptadores para AndroidQF (adquisición) y ALEAPP (análisis) | EST |

## 3. Arquitectura obligatoria de seis etapas [PDF §5]
| ID | Etapa | Detalle exigido |
|---|---|---|
| A1 | Gestión del caso (§5.1) | Nº de caso, nombre, investigador responsable, fecha del análisis, tipo de evidencia, descripción, observaciones |
| A2 | Identificación de la evidencia (§5.2, columna Android) | Marca y modelo, número de serie, versión de Android, nombre del dispositivo, capacidad de almacenamiento, aplicaciones instaladas, fecha y hora de adquisición |
| A3 | Verificación de integridad (§5.3) | Validar **antes** del análisis; al menos MD5, SHA-1 o SHA-256; resultado incorporado **automáticamente** al informe |
| A4 | Análisis especializado (§5.4) | Procesamiento **e interpretación**; no se acepta solo mostrar información |
| A5 | Generación de hallazgos (§5.5) | Identificar y resaltar evidencias relevantes, eventos importantes, elementos de interés investigativo, resultados estadísticos |
| A6 | Generación del informe (§5.6) | Automático, exportable a HTML o PDF |

## 4. Características obligatorias [PDF §6]
| ID | Característica | Cómo la cubre AFA |
|---|---|---|
| C1 | Interfaz gráfica intuitiva, amigable y profesional | PySide6, tema oscuro, navegación lateral por módulos |
| C2 | Automatización de la temática | Adquisición en un clic, parseo, hallazgos e informe automáticos |
| C3 | Integración con al menos una herramienta/biblioteca especializada | ADB, AndroidQF, ALEAPP, SQLite |
| C4 | Visualización: gráficos, estadísticas, tablas, líneas de tiempo, resúmenes | Dashboard con gráficos, tablas filtrables, línea temporal |
| C5 | Valor agregado: no solo ejecutar comandos externos | Parsers propios, normalización, cruces, motor de hallazgos, cadena de custodia encadenada, informe propio |

## 5. Estructura mínima del informe [PDF §7]
1. Información general del caso · 2. Información de la evidencia · 3. Validación de integridad ·
4. Metodología utilizada · 5. Herramientas empleadas · 6. Resultados del análisis ·
7. Hallazgos relevantes · 8. Evidencia gráfica · 9. Conclusiones técnicas · 10. Anexos

## 6. Requisitos técnicos y de calidad [EST]
- Python 3.12, PySide6, SQLite, ADB, AndroidQF, ALEAPP, ReportLab, pytest.
- Windows 11 y Linux (Arch / CachyOS); venv independiente por SO; herramientas externas fuera del venv.
- Parsers independientes que validan, identifican formato, conservan originales, normalizan, registran errores e identifican la fuente.
- Sin asumir root. Evidencias reales fuera de Git.
- Interfaz con: Dashboard, Investigaciones, Dispositivos, Adquisición, Explorador de evidencias, Contactos, SMS, Llamadas, Aplicaciones, Análisis, Línea temporal, Hallazgos, Integridad, Cadena de custodia, Informes.

## 7. Criterios de evaluación [PDF §9.1 y §9.2]
| Criterio | Peso | Implicación |
|---|---|---|
| Funcionalidad | 20 % | Las 6 etapas y los 6 artefactos deben funcionar de extremo a extremo |
| Automatización e integración forense | 15 % | Valor agregado visible sobre ADB/AndroidQF/ALEAPP |
| Interfaz y experiencia de usuario | 10 % | Robustez: sin bloqueos ni cierres ante errores de dispositivo |
| Informe técnico | 10 % | Las 10 secciones, integridad y conclusiones claras |
| Repositorio y documentación | 10 % | README, manuales, licencia, capturas |
| Video | 5 % | Demo completa con datos de prueba |
| **Sustentación oral** | **30 %** | Dominio del tema (8), demo en vivo (5), arquitectura (5), metodología (5), participación (3), preguntas (4) |

## 8. Observaciones y riesgos detectados
1. **Plazo muy corto**: hoy es 12/12/2026; el video vence el 15/12. Hay ~3 días para 12 fases: se prioriza un producto mínimo completo de extremo a extremo y luego se amplía.
2. El enunciado exige repositorio **público**; se preparará todo en local y se publicará cuando el estudiante lo decida, antes del 15/12 (el enlace del video va en el README).
3. Los datos de prueba deben poder publicarse: se usará un **dataset sintético generado** por `scripts/` (y, opcionalmente, una extracción de un teléfono de prueba sin datos personales). Los datos reales del teléfono personal solo se usan en la demo en vivo y nunca se suben.
4. El enunciado prevé grupos de 2; si el estudiante trabaja solo, conviene confirmarlo con el docente por el criterio "participación de todos los integrantes".
5. ALEAPP necesita extracciones de sistema de archivos (normalmente con root): se integrará en la modalidad B y se documentará que no aplica a la adquisición ADB lógica.
6. `content query` de SMS/llamadas puede estar restringido según fabricante y versión: se debe probar cuanto antes con el teléfono del estudiante.

## 9. Estado de cumplimiento (Fase 12, 12/12/2026)

Leyenda: ✅ cumplido · ⚠️ cumplido con limitación documentada · ⏳ pendiente del estudiante.

| ID | Estado | Evidencia de cumplimiento (módulo · prueba · documento) |
|---|---|---|
| E1 | ⏳ | Guion listo en [guion_video.md](guion_video.md). Falta grabarlo, publicarlo y pegar el enlace en el README. |
| E2 | ⏳ | Guion y 20 preguntas en [guion_sustentacion.md](guion_sustentacion.md) |
| E3 | ✅ | https://github.com/SedlavsnavE/android-forensic-analyzer (público, licencia MIT) |
| E4 | ✅ | [README](../README.md), [manual de instalación](manual_instalacion.md), [manual de usuario](manual_usuario.md), [capturas](screenshots/), `pyproject.toml`, [LICENSE](../LICENSE), [informe de ejemplo](../reports/ejemplo_sintetico/) |
| E5 | ✅ | `sample_data/synthetic_device/`, `scripts/generate_sample_case.py` y la sección «Datos de prueba» del README |
| E6 | ✅ | Orden del §8.2 en [guion_video.md](guion_video.md) |
| T1 | ✅ | `tools/adb.py` (lista blanca), `acquisition/adb_acquisition.py` · `test_adb.py`, `test_acquisition.py`, `tests/device/` |
| T2 | ✅ | `acquisition/device.py`, `parsers/system.py` · `test_acquisition.py`, `test_parsers.py` |
| T3 | ✅ | `parsers/content_query.py`, `parsers/sqlite_dbs.py` · `test_parsers.py` |
| T4 | ⚠️ | Ídem. Los enviados y RCS de Google Messages no están en el proveedor ([limitaciones_adquisicion.md](limitaciones_adquisicion.md)); regla `sms_sin_enviados_en_proveedor` |
| T5 | ✅ | `CallType` (entrante, saliente, perdida, rechazada…), vista Llamadas, regla `rafaga_llamadas_perdidas` · `test_parsers.py`, `test_analysis.py` |
| T6 | ✅ | `parsers/apps.py` (pm, dumpsys, AndroidQF) · `test_parsers.py` |
| T7 | ✅ | `parsers/system.py` (getprop, settings, df, battery, uptime, selinux) |
| T8 | ✅ | `reporting/` · `test_reporting.py`, `reports/ejemplo_sintetico/` |
| T9 | ✅ | Modalidad A: `afa-cli acquire` y la vista Adquisición |
| T10 | ✅ | Modalidad B: `acquisition/importer.py` (carpeta, ZIP, TAR, age) · `test_tools_import.py` |
| T11 | ⚠️ | `tools/androidqf.py`, `acquisition/androidqf_acquisition.py`, `parsers/aleapp.py`. AndroidQF 1.8.3 se ejecuta módulo a módulo ([herramientas_externas.md](herramientas_externas.md)). ALEAPP requiere una extracción de sistema de archivos. |
| A1 | ✅ | `core/case_service.py`, vista Investigaciones · `test_case_service.py` |
| A2 | ✅ | Vista Dispositivos y sección 2 del informe · `test_acquisition.py` |
| A3 | ✅ | `integrity/`, verificación antes de parsear, analizar y generar el informe, sección 3 del informe · `test_hashing.py`, `test_manifest.py`, `test_custody.py` |
| A4 | ✅ | 16 parsers, `analysis/statistics.py`, `analysis/crossref.py` · `test_analysis.py` |
| A5 | ✅ | `analysis/rules.py` (15 reglas con severidad y certeza), `analysis/timeline.py` · `test_analysis.py`, `test_analysis_service.py` |
| A6 | ✅ | `reporting/html_report.py`, `reporting/pdf_report.py` · `test_reporting.py` |
| C1 | ✅ | `ui/` (15 vistas, tema oscuro, tareas en segundo plano) · `test_ui.py`, [capturas](screenshots/) |
| C2 | ✅ | Adquisición, parseo, hallazgos e informe automáticos (GUI y CLI) |
| C3 | ✅ | ADB, AndroidQF, ALEAPP y SQLite |
| C4 | ✅ | Dashboard con gráficos, tablas filtrables y línea temporal; gráficos en el informe |
| C5 | ✅ | Sección «Herramientas integradas y valor agregado» del README y [arquitectura.md](arquitectura.md) |
| Informe §7 (10 secciones) | ✅ | `templates/report.html.j2` y `pdf_report.py` · `test_reporting.py` comprueba las 10 secciones |
| Calidad | ✅ | Ruff, Mypy estricto y pytest (231 pruebas, cobertura del 95 %), CI en Windows y Ubuntu · [validacion.md](validacion.md) |
| Linux | ✅ | CI en verde en ubuntu-latest y windows-latest. La prueba manual en Arch/CachyOS es opcional. |
| Prueba final con el teléfono | ✅ | `pytest -m device` (2 superadas), flujo completo en la UI (AFA-PRUEBA-002) y corte de ADB (AFA-PRUEBA-003) ([validacion.md §6](validacion.md)) |
