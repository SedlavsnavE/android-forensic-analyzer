# Salida de AndroidQF (referencia)

Carpeta `<UUID>/` (o `<UUID>.zip` / `.zip.age` si hay `key.txt`).

| Archivo | Contenido | Parser AFA previsto |
|---|---|---|
| acquisition.json | UUID, versión de androidqf, fechas inicio/fin, info del dispositivo | `androidqf_acquisition` |
| command.log | Comandos ejecutados | anexo del informe |
| hashes.csv | Hash de cada archivo generado | verificación en importación |
| getprop.txt | Propiedades del sistema | `getprop` (compartido con ADB) |
| settings_global/secure/system.txt | Ajustes | `settings` |
| packages.json | Paquetes instalados con metadatos | `androidqf_packages` |
| processes.txt/json | Procesos | `processes` |
| dumpsys.txt | Salida completa de dumpsys | extracción selectiva (battery, package) |
| logcat.txt, logs/ | Registros | línea temporal (opcional) |
| backup.ab | Backup SMS (si `-backup sms`) | `android_backup` (cabecera `ANDROID BACKUP`, zlib, puede ir cifrado) |
| files.json | Lista de archivos accesibles | explorador de evidencias |

Opción desatendida: `-n -backup none -download none -intrusion-logs no -serial <s> -output <dir>`.
Fuente: README oficial de mvt-project/androidqf.
