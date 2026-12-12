# Manual de usuario — AFA

Este manual recorre el flujo completo de una investigación con la interfaz gráfica (`afa`) y
con la línea de comandos (`afa-cli`). Todas las capturas proceden del **caso sintético**. La
instalación se explica en [manual_instalacion.md](manual_instalacion.md).

## 1. Flujo completo paso a paso

| Paso | Vista | Acción | Resultado forense |
|---|---|---|---|
| 1 | Investigaciones | **Crear caso** con los campos del §5.1 | Carpeta del caso, `case.db` y evento `CASE_CREATED` |
| 2 | Dispositivos | **Buscar dispositivos** → **Identificar seleccionado** | Ficha del §5.2, sin guardar evidencia |
| 3 | Adquisición | Elegir el modo (ADB, AndroidQF o importación) → **Iniciar** | `evidence/<id>/raw/` en solo lectura, con manifiesto y hashes, y evento `EVIDENCE_ACQUIRED` |
| 4 | Integridad | **Verificar ahora** | Comprueba los SHA-256 del manifiesto (`INTEGRITY_VERIFIED`) |
| 5 | Análisis | **Parsear y analizar** | Registros normalizados, estadísticas, hallazgos y línea temporal |
| 6 | Contactos, SMS, Llamadas, Aplicaciones | Revisar y filtrar | Tablas con la fuente y la certeza de cada registro |
| 7 | Hallazgos y Línea temporal | Revisar los hallazgos y su soporte | Interpretación (§5.5) |
| 8 | Cadena de custodia | **Verificar cadena** | Cadena encadenada válida (`CUSTODY_VERIFIED`) |
| 9 | Informes | **Generar HTML y PDF** | Informe de 10 secciones, con el SHA-256 en la custodia (`REPORT_GENERATED`) |

La barra de estado muestra siempre el caso activo, el dispositivo y el resultado de la última
verificación de integridad. Las tareas largas se ejecutan en segundo plano con una barra de
progreso, y la ventana no se bloquea.

## 2. Las 15 vistas

### Dashboard
![Dashboard](screenshots/01_dashboard.png)

Resumen del caso activo: indicadores (contactos, SMS, llamadas, apps y hallazgos) y gráficos de
llamadas por tipo, actividad por hora (hora del dispositivo), apps por instalador y hallazgos
por severidad. Si la última verificación de integridad falló, aparece un aviso en rojo. También
indica la zona horaria usada y recuerda que los cruces de números son inferencias.

### Investigaciones
![Investigaciones](screenshots/02_cases.png)

Crear un caso con número, nombre, investigador, fecha del análisis, tipo de evidencia,
descripción y observaciones. La lista muestra los casos de `AFA_CASES_DIR`. **Abrir
seleccionado**, **Abrir carpeta…** (un caso en otra ubicación) y **Cerrar caso**.

### Dispositivos
![Dispositivos](screenshots/14_devices.png)

**Buscar dispositivos** ejecuta `adb devices -l` e indica los estados problemáticos
(`unauthorized`, `offline` o `no permissions`) con su solución. **Identificar seleccionado
(§5.2)** muestra la marca, el modelo, la serie, la versión de Android, el nombre, el
almacenamiento, el número de apps y las fechas del dispositivo y del equipo, con su desfase.
Solo se usan comandos de lectura.

### Adquisición
![Adquisición](screenshots/13_acquisition.png)

Hay tres modos:
- **ADB lógica (AFA):** ejecuta el plan de comandos de solo lectura (identificación, `pm`,
  `dumpsys`, `settings get` y `content query` de contactos, SMS y llamadas).
- **AndroidQF:** módulos desatendidos. La casilla de backup de SMS requiere confirmarlo en el
  teléfono.
- **Importar extracción existente:** una carpeta o un ZIP (AndroidQF, salida de ALEAPP o
  sistema de archivos).

El log se ve en vivo y **Cancelar** detiene la adquisición tras el paso en curso. Si el teléfono
se desconecta o se agota el tiempo de un comando, el paso se registra como limitación y lo
obtenido se sella igualmente.

### Evidencias
![Evidencias](screenshots/03_evidence.png)

Árbol de los archivos sellados de cada evidencia, con su tamaño y SHA-256 según el manifiesto.
El visor abre los archivos en **solo lectura**.

### Contactos, SMS, Llamadas y Aplicaciones
![Contactos](screenshots/04_contacts.png)
![SMS](screenshots/05_sms.png)
![Llamadas](screenshots/06_calls.png)
![Aplicaciones](screenshots/07_apps.png)

Son tablas con búsqueda y filtros: dirección del SMS, tipo de llamada (entrante, saliente,
perdida, rechazada…) y apps de sistema o de terceros. Cada fila indica su **fuente** (parser y
archivo) y su **certeza**. En Aplicaciones, al seleccionar una app se ven su instalador, sus
fechas y sus permisos, con los grupos sensibles resaltados.

### Análisis
![Análisis](screenshots/08_analysis.png)

**1. Parsear evidencias**, **2. Ejecutar análisis** o **Parsear y analizar** de una vez. Ambos
pasos verifican antes la integridad y **se bloquean si la evidencia fue modificada**. Muestra
estadísticas, el top de números por llamadas y por SMS, y los cruces entre contactos y
comunicaciones (inferencia por los últimos dígitos).

### Línea temporal
![Línea temporal](screenshots/09_timeline.png)

Eventos de llamadas, SMS, instalaciones y actualizaciones de apps, de la adquisición y de la custodia,
ordenados en el tiempo. Se puede filtrar por tipo y por rango de fechas (UTC); **Todo el
periodo** quita el filtro de fechas.

### Hallazgos
![Hallazgos](screenshots/10_findings.png)

Lista con su severidad (alto, medio, bajo o info) y su certeza. Al seleccionar un hallazgo
aparece su ficha: descripción, fundamento, detalles y **evidencia de soporte** (evidencia,
archivo fuente y SHA-256).

### Integridad
![Integridad](screenshots/11_integrity.png)

**Verificar ahora** recalcula el SHA-256 de cada archivo y lo compara con el manifiesto sellado.
El resultado de cada archivo es `OK`, `MODIFIED`, `MISSING` o `UNEXPECTED`. Abajo aparece el
historial de verificaciones, que no se puede borrar.

### Cadena de custodia
![Cadena de custodia](screenshots/12_custody.png)

Todos los eventos del caso con su fecha UTC, actor, acción, `prev_hash` y `entry_hash`.
**Verificar cadena** recalcula los hashes y, si alguien edita, borra o reordena un evento,
indica **en qué evento se rompe**.

### Informes
![Informes](screenshots/15_reports.png)

**Generar HTML**, **Generar PDF** o **Generar HTML y PDF**. Antes de generar el informe se
reverifican las evidencias y la custodia. La casilla **Anexos completos en el PDF** incluye
todos los listados; sin marcarla, el PDF lleva un resumen y el HTML conserva siempre los
listados completos. La tabla registra cada informe con su fecha, su integridad previa y su
SHA-256. **Abrir informe** y **Abrir carpeta** dan acceso a los archivos.

## 3. Interpretación de los hallazgos

| Certeza | Significado | Ejemplo |
|---|---|---|
| **Hecho** | Se lee literalmente en la evidencia | Una app tiene concedido `READ_SMS`, o el instalador no es Play Store |
| **Inferencia** | Se deduce con una regla o con un supuesto | Un número desconocido frecuente, comparado por los últimos 9 dígitos |
| **Sospecha** | Un patrón asociado a abuso que debe valorar el perito | Un SMS con un enlace acortado (posible *smishing*) |

| Severidad | Uso |
|---|---|
| Alto | Riesgo directo, por ejemplo un servicio de accesibilidad activo |
| Medio | Requiere revisión: app fuera de Play Store, parche antiguo, enlace acortado |
| Bajo | Contexto relevante: permisos sensibles, actividad nocturna, ráfaga de perdidas |
| Info | Dato descriptivo: llamadas largas, OTP, depuración USB, limitaciones |

Reglas incluidas: `app_fuera_play_store`, `app_permisos_sensibles`,
`servicio_accesibilidad_activo`, `app_instalacion_reciente`, `rafaga_llamadas_perdidas`,
`actividad_nocturna`, `llamada_larga`, `sms_enlace_acortado`, `sms_enlace`, `sms_codigo_otp`,
`sms_sin_enviados_en_proveedor`, `numero_desconocido_frecuente`, `parche_seguridad_antiguo`,
`depuracion_usb_activa` y `opciones_desarrollador_activas`.

Los umbrales se pueden ajustar con un JSON que se pasa a `afa-cli analyze --config`, por
ejemplo:

```json
{"night_start_hour": 23, "night_end_hour": 6, "long_call_seconds": 1200, "disabled_rules": ["sms_enlace"]}
```

La configuración usada se guarda con cada análisis. **Un hallazgo no es una conclusión:** la
valoración final corresponde al perito.

## 4. Integridad y cadena de custodia

- Cada archivo adquirido o importado se hashea con SHA-256, MD5 y SHA-1. El manifiesto de la
  evidencia tiene a su vez su propio SHA-256, guardado en la base del caso.
- La carpeta `raw/` queda en **solo lectura**. Las bases SQLite de Android se abren en modo
  `ro&immutable`.
- Se verifica **antes de parsear, antes de analizar y antes de cada informe**. Si algo no
  coincide, el informe se genera con una advertencia destacada en la sección 3.
- La custodia registra cada operación: creación, apertura, adquisición, limitaciones,
  verificaciones, análisis, informes y traslados.

## 5. Línea de comandos (`afa-cli`)

Opciones globales: `--adb <ruta>`, `--json` (salida JSON) y `-v` (detallado). Los comandos que
trabajan sobre un caso aceptan `--case-dir <carpeta>` (caso existente) o crean uno nuevo con
`--case-number`, `--name`, `--description` y `--evidence-type`. Todos exigen
`--investigator`, que queda registrado como actor en la custodia.

| Comando | Para qué sirve | Ejemplo |
|---|---|---|
| `tools` | Herramientas externas detectadas | `afa-cli tools` |
| `devices` | Dispositivos ADB y su estado | `afa-cli devices` |
| `identify` | Ficha del §5.2 sin adquirir | `afa-cli identify --serial <serie>` |
| `acquire` | Adquisición lógica ADB | `afa-cli acquire --investigator "Perito" --case-number C-001 --name "Caso 1"` |
| `androidqf` | Adquisición con AndroidQF | `afa-cli androidqf --investigator "Perito" --case-dir <caso> --modules getprop,settings,dumpsys` |
| `import` | Importar una extracción existente | `afa-cli import <carpeta_o_zip> --investigator "Perito" --case-dir <caso>` |
| `parse` | Parsear (verifica antes) | `afa-cli parse --investigator "Perito" --case-dir <caso>` |
| `analyze` | Estadísticas, hallazgos y línea temporal | `afa-cli analyze <caso> --investigator "Perito" [--config umbrales.json]` |
| `verify` | Verificar las evidencias y la custodia | `afa-cli verify --investigator "Perito" --case-dir <caso>` |
| `report` | Informe HTML y/o PDF | `afa-cli report <caso> --investigator "Perito" --format both --annex summary` |
| `transfer` | Copiar un caso a otra carpeta y verificar la copia | `afa-cli transfer <caso> --dest <raíz> --investigator "Perito" [--remove-source]` |

Códigos de salida: `0` correcto, `1` error de uso o de entorno, y `2` integridad fallida (el
comando termina, pero con advertencia).

## 6. Informes

Las 10 secciones del §7: información general del caso, información de la evidencia, validación
de integridad, metodología, herramientas empleadas, resultados del análisis, hallazgos
relevantes, evidencia gráfica, conclusiones técnicas y anexos.

Los informes se guardan en `<caso>/reports/` con el nombre `<nº de caso>_<fecha UTC>.html|pdf`.
El HTML es autocontenido, sin scripts. El PDF usa DejaVu Sans (incluida) y, si un carácter no
tiene glifo, añade una nota tipográfica al final. El informe de ejemplo está en
[reports/ejemplo_sintetico/](../reports/ejemplo_sintetico/).

## 7. Buenas prácticas

- No trabajar nunca sobre la carpeta `raw/` con otras herramientas. Para compartir un caso, usar
  `afa-cli transfer`.
- No guardar casos reales dentro del repositorio ni en carpetas sincronizadas públicas.
- Para capturas o demostraciones, usar el caso sintético
  (`python scripts/generate_sample_case.py`).
