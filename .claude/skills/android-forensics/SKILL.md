---
name: android-forensics
description: Conocimiento de arquitectura Android, ADB, restricciones de seguridad y artefactos forenses. Úsala al diseñar o revisar cualquier funcionalidad de AFA que interactúe con un dispositivo Android o interprete sus datos.
---

# Android Forensics (AFA)

Skill de referencia sobre la plataforma Android para el proyecto Android Forensic Analyzer.
Objetivo académico: Tema 5 del enunciado (información general del dispositivo, contactos,
SMS, llamadas entrantes/salientes/perdidas, aplicaciones instaladas e información básica del sistema).

## Cuándo usarla
- Antes de escribir un comando ADB o un adaptador de adquisición.
- Al decidir qué artefacto se puede obtener y con qué fiabilidad.
- Al redactar limitaciones de adquisición en informes y documentación.

## Arquitectura Android relevante
- **Capas**: kernel Linux → HAL → ART/bibliotecas nativas → framework Java → aplicaciones.
- **Sandbox por UID**: cada app tiene su UID y su directorio `/data/data/<paquete>/` (o `/data/user/<n>/<paquete>/`). Sin root, el usuario `shell` de ADB **no** puede leerlo.
- **Content Providers**: el sistema expone datos mediante URIs `content://`. Los que interesan a AFA:
  - Contactos: `content://com.android.contacts/data/phones`, `content://com.android.contacts/contacts`, `content://com.android.contacts/raw_contacts`.
  - SMS: `content://sms` (subrutas `inbox`, `sent`, `draft`). Columna `type`: 1 recibido, 2 enviado, 3 borrador, 4 bandeja de salida, 5 fallido, 6 en cola.
  - Llamadas: `content://call_log/calls`. Columna `type`: 1 entrante, 2 saliente, 3 perdida, 4 buzón de voz, 5 rechazada, 6 bloqueada, 7 respondida externamente.
- **Bases de datos típicas** (solo accesibles con root o en extracciones completas):
  - `/data/data/com.android.providers.contacts/databases/contacts2.db` (tablas `raw_contacts`, `data`, `mimetypes`, `calls` en versiones antiguas).
  - `/data/data/com.android.providers.contacts/databases/calllog.db` (Android 7+).
  - `/data/data/com.android.providers.telephony/databases/mmssms.db` (tablas `sms`, `threads`, `pdu`).
  - `/data/system/packages.xml` (puede estar en formato ABX binario desde Android 12).
- **Tiempos**: SMS y llamadas guardan epoch en **milisegundos UTC**. Convertir siempre a UTC y mostrar la zona horaria; conservar el valor original.

## ADB: comandos de referencia (sin root)
Ver `references/adb_commands.md` para la lista completa con salida esperada.
- Identificación: `adb devices -l`, `adb -s <serial> shell getprop`.
- Propiedades clave: `ro.product.manufacturer`, `ro.product.brand`, `ro.product.model`, `ro.product.device`, `ro.serialno` (puede estar vacío sin root), `ro.build.version.release`, `ro.build.version.sdk`, `ro.build.version.security_patch`, `ro.build.fingerprint`, `persist.sys.timezone`.
- Nombre del dispositivo: `settings get global device_name`.
- Almacenamiento: `df -h /data` o `df /data` (parsear con cuidado: formato distinto según toybox).
- Aplicaciones: `pm list packages -f -i -U --show-versioncode`, `pm list packages -3` (terceros), `pm list packages -s` (sistema), `dumpsys package <pkg>` (firstInstallTime, lastUpdateTime, permisos).
- Contactos / SMS / llamadas: `content query --uri <uri> [--projection col1:col2]`.
- Sistema: `dumpsys battery`, `uptime`, `date`, `getprop persist.sys.timezone`, `dumpsys wifi` (limitado).

## Restricciones de Android (documentar siempre)
1. Se requiere **depuración USB activada** y autorizar la huella RSA del equipo en el teléfono.
2. **Sin root** no hay acceso a `/data/data`. AFA **no asume root** jamás.
3. `content query` sobre SMS/llamadas puede estar bloqueado según versión, fabricante (MIUI, One UI, etc.) o políticas: tratar el fallo como limitación documentada, no como error fatal.
4. `adb backup` está obsoleto desde Android 12 y muchas apps lo desactivan (`allowBackup=false`).
5. Desde Android 10 los identificadores (IMEI, serie de hardware) están restringidos a apps privilegiadas; usar el serial de ADB y dejar constancia.
6. Android 11+ con almacenamiento particionado (scoped storage) limita lo accesible en `/sdcard/Android/data`.
7. La adquisición mediante ADB es **lógica** y **en vivo**: el dispositivo cambia mientras se adquiere. Registrar hora de inicio y fin.

## Artefactos y su valor investigativo
| Artefacto | Fuente sin root | Valor |
|---|---|---|
| Info del dispositivo | getprop, settings | Identificación de la evidencia (5.2 del enunciado) |
| Contactos | content provider | Relaciones, nombres asociados a números |
| SMS | content provider / backup | Comunicaciones, cronología |
| Llamadas | content provider | Patrones de comunicación, perdidas |
| Apps instaladas | pm, dumpsys package, packages.json (AndroidQF) | Software sospechoso, fechas de instalación |
| Sistema | getprop, dumpsys | Parche de seguridad, zona horaria, uptime |

## Reglas
- Nunca inventes un valor que el dispositivo no devolvió: usa `None` y registra el motivo.
- Diferencia **hecho** (valor leído), **inferencia** (deducido) y **sospecha** (indicio a verificar).
- Toda salida cruda de ADB se guarda en disco y se hashea antes de parsearla.

## Referencias
- `references/adb_commands.md`
- `references/android_versions.md`
