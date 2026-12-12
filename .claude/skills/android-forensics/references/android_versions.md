# Versiones de Android y su impacto forense

| Android | API | Cambios relevantes para la adquisición |
|---|---|---|
| 7 | 24-25 | Llamadas pasan a `calllog.db` separada |
| 8 | 26-27 | `ro.serialno` restringido para apps |
| 9 | 28 | Restricciones de llamadas a identificadores |
| 10 | 29 | IMEI y serie de hardware no accesibles sin privilegios; scoped storage opcional |
| 11 | 30 | Scoped storage obligatorio; `/sdcard/Android/data` restringido |
| 12 | 31-32 | `adb backup` obsoleto; `packages.xml` en formato ABX binario |
| 13 | 33 | Permisos de notificaciones; restricciones adicionales a `adb backup` |
| 14 | 34 | Restricciones a apps con targetSdk antiguo |
| 15-16 | 35-36 | Espacio privado, más restricciones a backups y logs |

Usar `ro.build.version.sdk` (entero) para decisiones, no la cadena de versión.
