---
name: evidence-integrity
description: Hashing SHA-256, cadena de custodia, manifiestos de evidencia, verificación de integridad y trazabilidad en AFA. Úsala al tocar src/afa/integrity/, al registrar cualquier operación sobre evidencias o al generar la sección de integridad del informe.
---

# Evidence Integrity (AFA)

Requisito 5.3 del enunciado: toda evidencia se valida **antes** del análisis calculando al menos
MD5, SHA-1 o SHA-256, y el resultado se incorpora automáticamente al informe.
AFA calcula **SHA-256 obligatorio** y MD5 + SHA-1 como complementarios (compatibilidad con otras herramientas).

## Hashing
- Lectura por bloques (1 MiB) para archivos grandes; `hashlib.sha256()`, `hashlib.md5(usedforsecurity=False)`, `hashlib.sha1(usedforsecurity=False)` en una sola pasada.
- Rutas en el manifiesto: relativas a la raíz del caso, con `/` (`PurePosixPath`), para que el manifiesto sea idéntico en Windows y Linux.
- Hash de carpeta = hash del manifiesto ordenado (ruta, tamaño, sha256).

## Manifiesto de evidencia (`afa_manifest.json`)
```json
{
  "schema_version": "1.0",
  "case_id": "...",
  "evidence_id": "...",
  "created_utc": "2026-12-12T05:00:00Z",
  "tool": {"name": "AFA", "version": "0.1.0"},
  "host": {"os": "Windows-11", "python": "3.12.x", "user": "..."},
  "files": [
    {"path": "raw/getprop.txt", "size": 12345, "sha256": "...", "md5": "...", "sha1": "...",
     "acquired_utc": "...", "source_command": "adb shell getprop"}
  ],
  "manifest_sha256": "hash de la lista files serializada canónicamente"
}
```

## Verificación
- **Antes de cada análisis** y **antes de generar el informe**: recalcular y comparar. Estados: `OK`, `MODIFIED`, `MISSING`, `UNEXPECTED` (archivo nuevo no listado).
- Cualquier estado distinto de `OK` bloquea el análisis hasta que el investigador lo reconozca explícitamente, y queda registrado.

## Cadena de custodia
- Tabla `custody_events` en SQLite **append-only** (sin UPDATE/DELETE; triggers que lo impiden).
- Cada evento: `id`, `timestamp_utc`, `actor` (investigador), `action` (`CASE_CREATED`, `EVIDENCE_ACQUIRED`, `EVIDENCE_IMPORTED`, `HASH_COMPUTED`, `INTEGRITY_VERIFIED`, `ANALYSIS_RUN`, `FINDING_CREATED`, `REPORT_GENERATED`, `EXPORT`...), `evidence_id`, `details` (JSON), `prev_hash`, `entry_hash`.
- **Encadenamiento**: `entry_hash = SHA-256(prev_hash + json canónico del evento)`. Verificar la cadena detecta manipulación del registro.

## Registro de operaciones
- `logging` estándar con archivo por caso `<caso>/logs/afa.log` (UTC, ISO-8601) más el log de aplicación en `platformdirs.user_log_dir("AFA")`.
- Registrar: comando externo + argumentos, códigos de retorno, rutas, hashes, errores de parseo.

## Reglas
- Nunca abrir evidencia original en modo escritura. Trabajar sobre copias verificadas.
- La carpeta `raw/` queda en solo lectura tras la adquisición.
- No reutilizar un hash calculado sobre otra copia sin verificarlo.
- El informe muestra: algoritmo, valor, fecha de cálculo, fecha de verificación y resultado.
