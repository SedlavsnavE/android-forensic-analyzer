# Limitaciones de adquisición observadas

Registro de limitaciones detectadas en pruebas reales. Solo se anotan recuentos y
hechos técnicos; nunca contenido personal ni identificadores del dispositivo.

## SMS: el proveedor de telefonía solo contiene mensajes recibidos (2026-12-12)

**Observación.** En el caso de prueba AFA-PRUEBA-001, `content://sms` devolvió 793 filas
y todas eran de tipo 1 (recibido).

**Comprobación.** Se descartó un error de AFA:

- La adquisición consulta `content://sms`, la tabla completa. No usa `content://sms/inbox`
  ni filtra por tipo.
- Se consultaron de nuevo en el teléfono, con proyección `_id:type` / `_id:msg_box` y sin
  leer contenido, las URI de solo lectura añadidas a la lista blanca:

| URI | Filas |
|---|---|
| `content://sms` | 793 (todas de tipo 1) |
| `content://sms/inbox` | 793 |
| `content://sms/sent` | 0 |
| `content://sms/draft` | 0 |
| `content://sms/outbox` | 0 |
| `content://mms`, `mms/inbox`, `mms/sent` | 0 |

- `settings get secure sms_default_application` = `com.google.android.apps.messaging`
  (Google Messages).

**Conclusión (inferencia).** La limitación es del dispositivo. Los mensajes enviados
desde Google Messages, en especial los de chat RCS, no se escriben en el proveedor de
telefonía. Quedan en la base de datos privada de la app, que no es accesible sin root.

**Tratamiento en AFA.**

- La regla `sms_sin_enviados_en_proveedor` genera un hallazgo informativo cuando todos
  los SMS son recibidos. Incluye la app de SMS predeterminada si se adquirió.
- La sección de limitaciones del informe debe recoger este hallazgo.
- Alternativas fuera del alcance sin root: `adb backup` (vacío en Android 12+), copia de
  seguridad de Google o adquisición física.
