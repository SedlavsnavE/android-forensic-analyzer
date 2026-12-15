# Android Forensic Analyzer (AFA)

[![CI](https://github.com/SedlavsnavE/android-forensic-analyzer/actions/workflows/ci.yml/badge.svg)](https://github.com/SedlavsnavE/android-forensic-analyzer/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![Licencia MIT](https://img.shields.io/badge/licencia-MIT-green)

Herramienta de escritorio de código abierto, para Windows 11 y Linux, que realiza la
**adquisición lógica, el análisis y el informe forense de dispositivos Android**.
Proyecto semestral de Ciberinformática, Tema 5: *Análisis Forense de Dispositivos Android*.

![Dashboard de AFA con el caso sintético](docs/screenshots/01_dashboard.png)

> **Video demostrativo:** [youtu.be/7Z4_JnmqQy8](https://youtu.be/7Z4_JnmqQy8)

## El problema forense

Un teléfono Android contiene la actividad de su usuario: contactos, mensajes, llamadas y
aplicaciones instaladas. Para que esa información sirva en una investigación hay que obtenerla
**sin alterar el dispositivo**, demostrar que **no se ha modificado** desde que se obtuvo,
**interpretarla** (no solo listarla) y **documentar** el proceso en un informe técnico
reproducible.

Las herramientas sueltas cubren partes del proceso. ADB extrae datos, AndroidQF automatiza
una adquisición y ALEAPP interpreta extracciones completas. Ninguna gestiona el caso, la cadena
de custodia, los hallazgos y el informe a la vez. AFA reúne todo el flujo en una sola
aplicación:

```
caso → identificación → adquisición → SHA-256 → parseo → análisis → hallazgos → informe
                         └──────────── cadena de custodia encadenada por hash ───────────┘
```

## Características por etapa (§5 del enunciado)

| Etapa | Qué hace AFA |
|---|---|
| **1. Gestión del caso** | Número, nombre, investigador, fecha, tipo de evidencia, descripción y observaciones. Cada caso tiene su carpeta y su base SQLite, **fuera del repositorio**. |
| **2. Identificación de la evidencia** | Marca, modelo, número de serie, versión de Android, nombre, almacenamiento, aplicaciones instaladas y fecha y hora de adquisición, leídos por ADB (`getprop`, `df`, `pm`, `settings`). |
| **3. Verificación de integridad** | SHA-256, MD5 y SHA-1 de cada archivo **antes** del análisis. Incluye un manifiesto de la evidencia, la carpeta `raw/` en solo lectura y una nueva verificación antes de parsear y antes de cada informe. El resultado entra en el informe automáticamente. |
| **4. Análisis especializado** | 16 parsers propios: `getprop`, `settings`, `df`, `dumpsys`, `pm list`, `content query`, bases SQLite (`contacts2`, `calllog`, `mmssms`) en modo `ro&immutable`, `packages.json` de AndroidQF y TSV de ALEAPP. Normalización de números y fechas, con la fuente y el SHA-256 de cada registro. |
| **5. Generación de hallazgos** | Estadísticas, cruce de contactos con comunicaciones, 15 reglas declarativas (apps fuera de Play Store, permisos sensibles, accesibilidad, ráfagas de llamadas perdidas, actividad nocturna, smishing, OTP, parche antiguo…) y línea temporal unificada. Cada hallazgo indica **severidad** y **certeza** (`hecho`, `inferencia` o `sospecha`). |
| **6. Informe técnico** | HTML autocontenido (Jinja2) y PDF (ReportLab) con las **10 secciones** del §7, gráficos, hashes y conclusiones. El SHA-256 de cada informe se registra en la custodia. |

Modalidades de trabajo:
- **A. Dispositivo conectado por ADB** (sin root): adquisición lógica propia de AFA o mediante **AndroidQF**.
- **B. Importación de extracciones existentes**: carpetas de AndroidQF, extracciones de sistema de archivos y salidas de **ALEAPP**.

## Arquitectura

```mermaid
flowchart TD
    UI["ui · PySide6<br/>15 vistas, tareas en segundo plano"] --> CORE
    CLI["cli · afa-cli"] --> CORE
    CORE["core<br/>servicios de caso, parseo, análisis y traslado · modelos Pydantic"]
    CORE --> ACQ["acquisition<br/>ADB lógico, AndroidQF, importación"]
    CORE --> PAR["parsers<br/>16 parsers independientes"]
    CORE --> ANA["analysis<br/>estadísticas, cruces, reglas, línea temporal"]
    CORE --> INT["integrity<br/>hashes, manifiesto, solo lectura, custodia"]
    CORE --> REP["reporting<br/>HTML Jinja2 · PDF ReportLab"]
    CORE --> DB["database<br/>SQLite por caso, tablas append-only"]
    ACQ --> TOOLS["tools<br/>adaptadores adb · androidqf · aleapp"]
    TOOLS --> EXT[("ADB · AndroidQF · ALEAPP<br/>procesos externos")]
```

La interfaz solo consume `core`, y ningún módulo fuera de `src/afa/ui` importa PySide6. El
mismo motor funciona sin interfaz con `afa-cli`. Más detalle en
[docs/arquitectura.md](docs/arquitectura.md).

## Herramientas integradas y valor agregado

| Herramienta | Uso en AFA |
|---|---|
| **ADB** (Android SDK Platform-Tools) | Identificación y adquisición lógica con una **lista blanca** de comandos de solo lectura (`getprop`, `pm`, `dumpsys`, `settings get`, `content query`). Ningún comando escribe en el teléfono. |
| **AndroidQF** (mvt-project) | Adquisición alternativa, desatendida módulo a módulo. AFA detecta las opciones de cada versión y valida su `hashes.csv`. |
| **ALEAPP** (abrignoni) | Análisis de extracciones de sistema de archivos (modalidad B). Se ejecuta en su propio entorno, y AFA importa sus TSV. |
| **SQLite** | Base del caso con tablas de custodia e integridad *append-only* (triggers). Lectura de bases de Android en modo `ro&immutable`. |

**Aportación propia de AFA**, que va más allá de ejecutar comandos externos:
- Gestión de casos con **cadena de custodia encadenada por hash**, de modo que cualquier edición, borrado o reordenación se detecta.
- **Parsers propios** con validación, detección de formato, normalización y trazabilidad (archivo fuente y SHA-256 de cada registro).
- **Motor de hallazgos** declarativo y configurable, que distingue hechos, inferencias y sospechas.
- **Cruces** de contactos con llamadas y SMS, números desconocidos frecuentes y **línea temporal** unificada.
- **Informe técnico propio** con las 10 secciones del enunciado, verificación previa y hash registrado.
- **Traslado verificado** de casos entre carpetas, con hash origen = destino antes de borrar.
- Interfaz robusta: un teléfono desconectado, un tiempo agotado o una evidencia alterada se registran y se muestran sin que la aplicación se cierre.

## Capturas

| | |
|---|---|
| ![Investigaciones](docs/screenshots/02_cases.png) Investigaciones | ![Dispositivos](docs/screenshots/14_devices.png) Dispositivos |
| ![Adquisición](docs/screenshots/13_acquisition.png) Adquisición | ![Evidencias](docs/screenshots/03_evidence.png) Explorador de evidencias |
| ![Contactos](docs/screenshots/04_contacts.png) Contactos | ![SMS](docs/screenshots/05_sms.png) SMS |
| ![Llamadas](docs/screenshots/06_calls.png) Llamadas | ![Aplicaciones](docs/screenshots/07_apps.png) Aplicaciones |
| ![Análisis](docs/screenshots/08_analysis.png) Análisis | ![Línea temporal](docs/screenshots/09_timeline.png) Línea temporal |
| ![Hallazgos](docs/screenshots/10_findings.png) Hallazgos | ![Integridad](docs/screenshots/11_integrity.png) Integridad |
| ![Cadena de custodia](docs/screenshots/12_custody.png) Cadena de custodia | ![Informes](docs/screenshots/15_reports.png) Informes |

Todas las capturas usan el **caso sintético**. No muestran datos personales reales.

## Datos de prueba

El repositorio incluye un **dispositivo sintético** en
[`sample_data/synthetic_device/`](sample_data/synthetic_device/). Contiene la salida de cada
comando ADB del plan de adquisición para un teléfono ficticio (*DemoBrand AFA-Demo*): 60
contactos, 300 SMS, 149 llamadas y 113 aplicaciones. Los números usan el prefijo **+999**, que
no está asignado. Los nombres son combinaciones aleatorias y la semilla es fija, así que el
resultado es reproducible.

```bash
python scripts/generate_sample_case.py            # caso completo en AFA_CASES_DIR
python scripts/generate_sample_case.py --cases-dir <carpeta>
python scripts/generate_sample_report.py          # regenera reports/ejemplo_sintetico/
python scripts/take_screenshots.py                # regenera docs/screenshots/
```

`generate_sample_case.py` simula el teléfono con un `AdbRunner` que responde con esos archivos
y ejecuta la **adquisición real** de AFA: copia, hashes, manifiesto, solo lectura, custodia,
parseo y análisis.

**Informe de ejemplo:** [HTML](reports/ejemplo_sintetico/informe_sintetico.html) ·
[PDF](reports/ejemplo_sintetico/informe_sintetico.pdf) ·
[SHA256SUMS](reports/ejemplo_sintetico/SHA256SUMS.txt)

## Instalación rápida

Requisitos: **Python 3.12** y **ADB**. Guía completa en [docs/manual_instalacion.md](docs/manual_instalacion.md).

**Windows 11 (PowerShell):**
```powershell
.\scripts\setup_env_windows.ps1
.\.venv-win\Scripts\Activate.ps1
python scripts\check_tools.py
```

**Linux (Arch / CachyOS / Ubuntu):**
```bash
./scripts/setup_env_linux.sh
source .venv-linux/bin/activate
python scripts/check_tools.py
```

## Uso rápido

**Interfaz gráfica:**
```bash
afa
```
Flujo: **Investigaciones › Crear caso** → **Dispositivos › Buscar e identificar** →
**Adquisición › Iniciar** → **Análisis › Parsear y analizar** → **Hallazgos** →
**Integridad › Verificar** → **Informes › Generar HTML y PDF**.

**Línea de comandos (mismo motor):**
```bash
afa-cli tools                                   # herramientas externas detectadas
afa-cli devices                                 # teléfonos conectados por ADB
afa-cli acquire --investigator "Perito" --case-number CASO-001 --name "Caso 001"
afa-cli parse   --investigator "Perito" --case-dir <carpeta_del_caso>
afa-cli analyze <carpeta_del_caso> --investigator "Perito"
afa-cli verify  --investigator "Perito" --case-dir <carpeta_del_caso>
afa-cli report  <carpeta_del_caso> --investigator "Perito" --format both
```

El manual de usuario completo está en [docs/manual_usuario.md](docs/manual_usuario.md).

## Limitaciones

- **Adquisición lógica sin root.** AFA no accede a `/data/data`, a datos eliminados ni a las bases privadas de las aplicaciones. Solo obtiene lo que Android expone por ADB y por los *content providers*, que el fabricante puede restringir.
- **Google Messages / RCS.** Los mensajes enviados y los chats RCS pueden no estar en `content://sms`. AFA lo detecta y lo informa como limitación ([docs/limitaciones_adquisicion.md](docs/limitaciones_adquisicion.md)).
- **AndroidQF 1.8.3** no tiene modo desatendido, por lo que AFA lo ejecuta módulo a módulo. Sus módulos `packages` y backup de SMS requieren interacción ([docs/herramientas_externas.md](docs/herramientas_externas.md)).
- **ALEAPP** necesita extracciones de sistema de archivos, que normalmente requieren root. Se usa en la modalidad B.
- El teléfono sigue encendido durante la adquisición, así que los estados volátiles pueden cambiar.

## Principios forenses

1. Preservar los originales y trabajar sobre copias verificadas.
2. Calcular el SHA-256 antes de cualquier análisis y verificarlo de nuevo antes del informe.
3. No inventar resultados: lo que no se obtuvo aparece como *no disponible*, con el motivo.
4. Diferenciar **hechos, inferencias y sospechas**.
5. Documentar las limitaciones de la adquisición.
6. No modificar la evidencia: `raw/` en solo lectura, SQLite `ro&immutable` y comandos ADB de solo lectura.
7. Registrar cada operación en el log del caso y en la cadena de custodia.

## Calidad

```bash
ruff check . && ruff format --check . && mypy src
pytest -m "not device" --cov=afa
```
CI en GitHub Actions sobre Windows y Ubuntu. Resultados de validación en [docs/validacion.md](docs/validacion.md).

## Documentación

- [Manual de instalación](docs/manual_instalacion.md) · [Manual de usuario](docs/manual_usuario.md) · [Arquitectura](docs/arquitectura.md)
- [Requisitos y cumplimiento](docs/requisitos.md) · [Plan de desarrollo](docs/plan_desarrollo.md) · [Validación](docs/validacion.md)
- [Herramientas externas](docs/herramientas_externas.md) · [Limitaciones de adquisición](docs/limitaciones_adquisicion.md)
- [Guion del video](docs/guion_video.md) · [Guion de la sustentación](docs/guion_sustentacion.md)
- [CHANGELOG](CHANGELOG.md) · [Cómo contribuir](CONTRIBUTING.md)

## Licencia

MIT. Ver [LICENSE](LICENSE). ADB, AndroidQF y ALEAPP mantienen sus propias licencias y no se
redistribuyen con AFA.

## Autor

Evans. Ciberinformática, proyecto semestral 2026 (Tema 5).
