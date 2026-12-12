---
name: artifact-analysis
description: Diseño e implementación de parsers forenses en AFA para SQLite, XML, JSON y salidas ADB (contactos, SMS, llamadas, aplicaciones, metadatos). Úsala al crear o modificar cualquier archivo de src/afa/parsers/ o src/afa/analysis/.
---

# Artifact Analysis (AFA)

## Contrato de un parser
Todo parser hereda de `afa.parsers.base.BaseParser` y cumple:
1. **validate(path)** → comprueba existencia, tamaño, firma o estructura. No lanza; devuelve resultado con motivo.
2. **detect_format(path)** → identifica el formato (p. ej. `adb_content_query`, `sqlite_mmssms`, `androidqf_packages_json`, `aleapp_tsv`).
3. **parse(path)** → itera registros y produce `ParseResult` con:
   - `records`: lista de modelos Pydantic normalizados.
   - `errors`: lista de errores por línea/registro (no aborta el parseo completo).
   - `source`: ruta relativa al caso, SHA-256 del archivo, parser y versión.
4. **Conservar el valor original** en cada registro (`raw: dict[str, str]`) junto al valor normalizado.
5. **Sin efectos secundarios**: no escribe en la evidencia; abre SQLite en modo solo lectura.
6. **Probado** con fixtures sintéticos en `tests/fixtures/`.

## SQLite
- Abrir siempre sobre una **copia de trabajo** y en modo inmutable:
  `sqlite3.connect(f"file:{path.as_posix()}?mode=ro&immutable=1", uri=True)`.
- Validar cabecera `SQLite format 3\x00` (16 bytes).
- Comprobar existencia de tablas/columnas antes de consultar (`PRAGMA table_info`). Los esquemas cambian según versión de Android y fabricante.
- Considerar archivos `-wal` y `-journal`: si existen, copiarlos junto a la base de datos y documentarlo.

## XML
- Usar **defusedxml** siempre (`defusedxml.ElementTree`). Nunca `xml.etree` directo sobre evidencia.
- Detectar ABX (Android Binary XML, cabecera `ABX\x00`) en `packages.xml` de Android 12+: reportar como no soportado si no hay conversor, sin fallar.

## JSON
- `json.load` con validación Pydantic. AndroidQF `packages.json`: lista de paquetes con `name`, `files`, `installer`, `uid`, `disabled`, `system`, `third_party`, `timestamp`/`first_install_time` según versión: tolerar claves ausentes.

## Normalización
- **Fechas**: epoch ms → `datetime` aware en UTC. Guardar `timestamp_raw`. Valores 0 o negativos → `None` + aviso.
- **Teléfonos**: conservar original; normalizado = solo dígitos y `+` inicial. Comparar números por los últimos 8–10 dígitos para cruzar contactos (marcar como inferencia).
- **Tipos**: mapear códigos (ver skill `android-forensics`) a enumeraciones (`CallType.INCOMING`, `SmsDirection.SENT`...). Códigos desconocidos → `UNKNOWN` conservando el código.
- **Texto**: decodificar UTF-8 con `errors="replace"` y señalar si hubo reemplazos.

## Artefactos del Tema 5
| Artefacto | Modelos | Fuentes soportadas |
|---|---|---|
| Dispositivo | `DeviceInfo` | getprop (ADB/AndroidQF), settings, df |
| Contactos | `Contact`, `ContactNumber` | content query, contacts2.db, ALEAPP TSV |
| SMS | `SmsMessage` | content query, mmssms.db, backup SMS AndroidQF, ALEAPP TSV |
| Llamadas | `CallRecord` | content query, calllog.db / contacts2.db, ALEAPP TSV |
| Apps | `InstalledApp` | pm list, dumpsys package, packages.json |
| Sistema | `SystemInfo` | getprop, dumpsys battery, uptime |

## Análisis propio (valor agregado exigido por el enunciado)
- Estadísticas: llamadas por tipo, duración total, top contactos, SMS por dirección, actividad por hora/día.
- Cruce contactos ↔ llamadas/SMS: números no guardados en contactos.
- Apps: instaladas fuera de Play Store (`installer` nulo o distinto de `com.android.vending`), permisos sensibles, instalaciones recientes.
- Línea temporal unificada de todos los eventos con fecha.
- Detección de patrones: llamadas nocturnas, ráfagas de llamadas perdidas, SMS con códigos OTP/enlaces.

## Reglas
- Un parser por formato; no mezclar lógica de UI.
- Ningún parser decide hallazgos: eso es `analysis/`.
- Toda inferencia se etiqueta como tal en el modelo (`certainty: fact|inference|suspicion`).
