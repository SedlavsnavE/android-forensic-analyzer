# Arquitectura — AFA

## 1. Capas y módulos

```mermaid
flowchart TD
    UI["ui (PySide6)"] --> CORE
    CLI["cli.py (afa-cli)"] --> CORE
    CORE["core: CaseService · ParseService · AnalysisService · transfer · modelos"]
    CORE --> ACQ[acquisition]
    CORE --> PAR[parsers]
    CORE --> ANA[analysis]
    CORE --> INT[integrity]
    CORE --> REP[reporting]
    CORE --> DB[database]
    ACQ --> TOOLS[tools]
    ACQ --> INT
    PAR --> INT
    REP --> ANA
```

| Paquete | Responsabilidad | Archivos principales |
|---|---|---|
| `core` | Servicios de caso, parseo y análisis, modelos Pydantic (`Case`, `Evidence`, `CustodyEvent`, `Certainty`), configuración (`AFA_CASES_DIR`), errores y traslado verificado | `case_service.py`, `parse_service.py`, `analysis_service.py`, `models.py`, `transfer.py` |
| `acquisition` | Identificación del dispositivo (§5.2), plan de adquisición lógica ADB, orquestación de AndroidQF e importación de extracciones | `device.py`, `adb_acquisition.py`, `androidqf_acquisition.py`, `importer.py` |
| `tools` | Adaptadores de procesos externos: ADB con lista blanca, AndroidQF con detección de opciones y descubrimiento de herramientas | `adb.py`, `androidqf.py`, `discovery.py` |
| `integrity` | Hashes (SHA-256, MD5, SHA-1), manifiesto, JSON canónico, solo lectura y cadena de custodia | `hashing.py`, `manifest.py`, `custody.py`, `readonly.py`, `canonical.py` |
| `parsers` | 16 parsers independientes, registro y modelos de artefactos | `base.py`, `registry.py`, `system.py`, `apps.py`, `content_query.py`, `sqlite_dbs.py`, `aleapp.py`, `normalize.py` |
| `analysis` | Conjunto de datos del caso, estadísticas, cruces, motor de reglas, reglas, patrones (enlaces y OTP) y línea temporal | `dataset.py`, `statistics.py`, `crossref.py`, `findings.py`, `rules.py`, `timeline.py`, `config.py` |
| `database` | Esquema SQLite por caso con migraciones y repositorios | `schema.py`, `repositories.py` |
| `reporting` | Contexto del informe, gráficos, HTML (Jinja2) y PDF (ReportLab), y fuentes | `context.py`, `builder.py`, `html_report.py`, `pdf_report.py`, `charts.py`, `service.py` |
| `ui` | Ventana, 15 vistas, controlador con señales Qt y tareas en hilos | `main_window.py`, `controller.py`, `tasks.py`, `views/` |

**Regla de dependencia:** nada fuera de `src/afa/ui` importa PySide6 (lo comprueba
`tests/unit/test_estructura.py`). La interfaz y el CLI son dos clientes del mismo `core`, así
que todo lo que se hace en la interfaz se puede reproducir y probar sin ella.

## 2. Flujo de datos

```
Teléfono ──adb (lista blanca)──► evidence/<id>/raw/*.stdout|stderr  (solo lectura)
                                   │  afa_manifest.json + SHA-256/MD5/SHA-1 por archivo
                                   ▼
                     custody_events: EVIDENCE_ACQUIRED (entry_hash encadenado)
                                   │
                    verify ◄───────┤ (antes de parsear)
                                   ▼
          registry.detect → parser.validate → detect_format → _parse
                                   │  registros con source_id, certeza y ts_utc
                                   ▼
                     parse_runs / parsed_sources / artifact_records
                                   │
                    verify ◄───────┤ (antes de analizar)
                                   ▼
        CaseDataset → statistics + crossref + RULES → findings + timeline_events
                                   │
                    verify ◄───────┤ (antes del informe)
                                   ▼
           ReportContext → HTML (Jinja2) / PDF (ReportLab) → REPORT_GENERATED (SHA-256)
```

Estructura de un caso (`AFA_CASES_DIR/<nº>_<id8>/`):

```
case.db            base SQLite del caso
logs/afa.log       log de operaciones
evidence/<id>/raw/ salidas originales, en solo lectura
evidence/<id>/afa_manifest.json  manifiesto (solo lectura)
reports/           informes generados
work/              archivos de trabajo (nunca evidencia)
```

## 3. Modelo de datos SQLite (versión 3 del esquema)

| Tabla | Contenido | Protección |
|---|---|---|
| `cases` | Datos del §5.1 | — |
| `evidence` | Etiqueta, tipo, rutas, número de archivos, tamaño, `sha256`, `manifest_sha256`, `md5`, `sha1` y fechas | Trigger: no se borra; los hashes y la ruta son inmutables |
| `custody_events` | `seq`, acción, actor, evidencia, detalles (JSON), `prev_hash` y `entry_hash` | Append-only (triggers que impiden UPDATE y DELETE) y encadenamiento por hash |
| `integrity_checks` | Resultado de cada verificación | Append-only |
| `parse_runs`, `parsed_sources` | Ejecución, archivo fuente, SHA-256, parser y versión, formato, recuentos, errores y avisos | — |
| `artifact_records` | Registros normalizados (`kind`, `certainty`, `ts_utc`, `lookup_key`, `data` JSON) | Se enlazan con la fuente y la evidencia |
| `analysis_runs` | Configuración, estadísticas y resumen de cada análisis | — |
| `findings` | Regla, severidad, certeza, título, sujeto y datos de soporte | `CHECK` de los valores de severidad y certeza |
| `timeline_events` | Eventos ordenados por `ts_utc` | — |

La versión se controla con `PRAGMA user_version`, y las migraciones están en `schema._MIGRATIONS`.

## 4. Decisiones de diseño

**Adquisición lógica (sin root).** El objetivo es una herramienta que cualquier perito pueda
usar con un teléfono en estado original. Rootear o desbloquear el bootloader modifica el
dispositivo y suele borrar los datos del usuario, lo que es incompatible con el principio de no
alteración. Se aceptan las limitaciones (sin datos borrados, sin bases privadas) y se
documentan en cada informe.

**Lista blanca de comandos ADB.** `tools/adb.py` solo permite subcomandos de lectura. Cualquier
otro comando se rechaza antes de ejecutarse, así que un error de programación no puede escribir
en el teléfono.

**Cadena de custodia encadenada por hash.** Los triggers SQLite evitan las ediciones
accidentales, pero cualquiera con acceso al archivo podría quitarlos. El encadenamiento
`entry_hash = SHA-256(prev_hash + JSON canónico)` hace que una manipulación deliberada sea
**detectable** y localizable. El JSON canónico (claves ordenadas, sin espacios, UTF-8) garantiza
el mismo hash en Windows y en Linux.

**SHA-256 como referencia, más MD5 y SHA-1.** SHA-256 decide la integridad. MD5 y SHA-1 se
calculan porque el enunciado los cita y otros laboratorios los usan para cotejar.

**Parsers propios además de ALEAPP.** ALEAPP necesita una extracción de sistema de archivos,
que sin root no existe, y no entiende las salidas de `content query`, `pm` o `dumpsys`. Los
parsers de AFA cubren la modalidad A, normalizan a un modelo común y guardan la fuente y el
SHA-256 de cada registro. Los TSV de ALEAPP se importan con un parser más, así que el análisis
y el informe son los mismos venga de donde venga el dato.

**Certeza explícita.** Cada registro y cada hallazgo lleva `fact`, `inference` o `suspicion`.
Esto evita presentar deducciones (cruces por terminación, zona horaria supuesta) como hechos.

**Reglas declarativas.** Cada regla es una `Rule(id, título, descripción, severidad, certeza,
función)`. Se pueden activar o desactivar y sus umbrales se configuran en `AnalysisConfig`, que
se guarda con cada análisis para que sea reproducible.

**UTC en todo el almacenamiento.** Las horas locales se calculan al mostrarlas, con la zona del
dispositivo.

**Separación entre la UI y el motor.** Facilita las pruebas (231 sin interfaz), el CLI y una
futura automatización.

## 5. Cómo añadir un parser

1. Crear una clase en `src/afa/parsers/` que herede de `BaseParser`:
   ```python
   class MiParser(BaseParser):
       name = "mi_formato"
       version = "1.0"

       def detect_format(self, path: Path) -> str | None:
           return "mi_formato_v1" if path.name == "mi_archivo.txt" else None

       def _parse(self, path, fmt, ctx):
           registros, errores, avisos = [], [], []
           # leer con read_text(path) o sqlite en modo ro&immutable; nunca escribir
           return registros, errores, avisos
   ```
2. Devolver modelos de `parsers/models.py` (`Contact`, `SmsMessage`, `CallRecord`,
   `InstalledApp`…) con su `certainty`, o añadir un modelo nuevo.
3. Registrarla en `ALL_PARSERS` (`parsers/registry.py`), respetando el orden: `getprop` va
   primero porque aporta la zona horaria.
4. Añadir un fixture sintético en `tests/fixtures/` y pruebas en `tests/unit/test_parsers.py`
   que cubran formato válido, formato no reconocido, archivo corrupto y fuente o hash del
   registro.

## 6. Cómo añadir una regla de hallazgo

1. Escribir la función en `analysis/rules.py`:
   ```python
   def r_mi_regla(ctx: RuleContext) -> Iterator[Match]:
       for item in ctx.dataset.sms:
           if condicion(item.record):
               yield Match(subject=..., summary="...", items=[item], details={...})
   ```
2. Añadirla a `RULES` con su id, título, descripción, severidad y certeza por defecto.
3. Si tiene umbrales, añadirlos a `AnalysisConfig` con su validación (`Field(ge=..)`).
4. Escribir pruebas en `tests/unit/test_analysis.py`: un caso que la dispare, uno que no y uno
   en el límite del umbral.
5. Revisar que el texto distinga el patrón observado de la valoración, que corresponde al perito.
