# Comandos ADB de referencia para AFA

Todos los comandos se ejecutan con `adb -s <serial> ...` y mediante lista de argumentos
(`subprocess.run([...], shell=False)`), nunca con cadenas interpretadas por la shell del host.
Esto los hace idénticos en Windows y Linux.

| Propósito | Comando | Notas de parseo |
|---|---|---|
| Listar dispositivos | `adb devices -l` | Estados: `device`, `unauthorized`, `offline`, `no permissions` (Linux sin reglas udev) |
| Versión de ADB | `adb version` | Registrar en la cadena de custodia |
| Propiedades | `adb shell getprop` | Líneas `[clave]: [valor]` |
| Nombre | `adb shell settings get global device_name` | Puede devolver `null` |
| Almacenamiento | `adb shell df /data` | Columnas en bloques de 1K; algunas versiones no aceptan `-h` |
| Paquetes | `adb shell pm list packages -f -i -U --show-versioncode` | `package:<apk>=<pkg> versionCode:<n> uid:<n> installer=<x>` |
| Paquetes de terceros | `adb shell pm list packages -3` | |
| Detalle de paquete | `adb shell dumpsys package <pkg>` | `firstInstallTime=`, `lastUpdateTime=`, `versionName=` |
| Contactos | `adb shell content query --uri content://com.android.contacts/data/phones --projection display_name:number:contact_id` | `Row: N col=val, col=val` (valores pueden contener comas) |
| SMS | `adb shell content query --uri content://sms --projection _id:thread_id:address:date:date_sent:type:read:body` | `body` puede contener saltos de línea |
| Llamadas | `adb shell content query --uri content://call_log/calls --projection _id:number:date:duration:type:name` | |
| Batería | `adb shell dumpsys battery` | |
| Fecha del dispositivo | `adb shell date +%s` | Comparar con el reloj del host para calcular desfase |
| Uptime | `adb shell uptime` | |

## Advertencias de parseo de `content query`
- El formato `Row: 0 key=value, key=value` es ambiguo cuando un valor contiene `, `.
  Estrategia: conocer la proyección solicitada y partir buscando `, <col>=` en el orden esperado.
- Si no hay filas devuelve `No result found.`
- Un error de permisos devuelve una excepción Java en stderr (`SecurityException`).
