---
name: forensic-acquisition
description: Procedimiento de adquisición forense Android con ADB y AndroidQF en AFA, identificación de dispositivos, preservación de evidencias y limitaciones de extracción. Úsala al implementar o modificar src/afa/acquisition/ o src/afa/tools/.
---

# Forensic Acquisition (AFA)

## Modalidades soportadas
- **A. Dispositivo conectado (ADB)**: adquisición lógica en vivo con el adaptador ADB propio de AFA.
- **A2. AndroidQF**: adquisición más amplia ejecutando el binario oficial de AndroidQF como proceso externo.
- **B. Importación**: carpeta o ZIP de una extracción existente (AndroidQF, salida ADB de AFA, TAR/ZIP de extracción completa para ALEAPP).

## Flujo obligatorio de adquisición (modalidad A)
1. **Detectar ADB**: ruta configurada → variable `AFA_ADB_PATH` → `PATH` (`shutil.which("adb")`) → `platform-tools` empaquetado. Registrar versión (`adb version`).
2. **Listar dispositivos** (`adb devices -l`). Manejar `unauthorized` (pedir aceptar la huella RSA), `offline`, `no permissions` (Linux: reglas udev / grupo `adbusers` en Arch/CachyOS: paquete `android-udev`).
3. **Identificar** el dispositivo (enunciado 5.2): marca, modelo, número de serie, versión de Android, nombre, capacidad de almacenamiento, aplicaciones instaladas, fecha y hora de adquisición. Registrar también el desfase reloj dispositivo/host.
4. **Crear carpeta de adquisición** dentro del caso: `<caso>/evidence/<AAAAMMDDTHHMMSSZ>_<serial>/raw/`.
5. **Ejecutar cada comando** y guardar su salida cruda (`stdout`, `stderr`, código de retorno, comando exacto, hora UTC inicio/fin) en archivos separados. Nunca parsear directamente desde memoria sin haber guardado antes.
6. **Hashear** cada archivo crudo (SHA-256) en cuanto se escribe y añadirlo al manifiesto (`evidence-integrity`).
7. **Marcar como solo lectura** la carpeta `raw/` al terminar (`os.chmod` con `stat.S_IREAD`; en Windows quita el atributo de escritura).
8. **Registrar en la cadena de custodia** la adquisición completa y cada limitación encontrada.

## AndroidQF (adaptador externo)
- Binario independiente (Go, incluye adb). Descargar desde las releases oficiales de `mvt-project/androidqf`; nunca incluirlo en el entorno virtual de Python.
- Ruta configurable o variable `AFA_ANDROIDQF_PATH`. Nombres: `androidqf_windows_amd64.exe`, `androidqf_linux_amd64`.
- Ejecución desatendida recomendada:
  `androidqf -n -backup none -download none -intrusion-logs no -serial <serial> -output <carpeta>`
  (`-backup sms` requiere confirmación en el teléfono; ofrecerlo como opción explícita).
- **AndroidQF 1.8.3 no admite esas opciones**: AFA detecta las capacidades con `-h` y, si faltan,
  ejecuta un módulo seguro por vez (`-m <módulo>`) con stdin cerrado. Ver `docs/herramientas_externas.md`.
- Archivos de salida a reconocer: `acquisition.json`, `command.log`, `hashes.csv`, `getprop.txt`, `settings_*.txt`, `packages.json`, `processes.txt|json`, `dumpsys.txt`, `logcat.txt`, `files.json`, `backup.ab`, `bugreport.zip`.
- Si existe `key.txt` produce `<UUID>.zip.age` cifrado: AFA debe advertirlo y no intentar descifrarlo sin clave.
- **No** cerrar ADB de AFA mientras AndroidQF corre: ambos usan el servidor adb en el puerto 5037; detener el servidor de AFA o usar el mismo binario para evitar conflictos de versión.

## Modalidad B: importación
1. Validar que la ruta existe y detectar el tipo (carpeta AndroidQF por `acquisition.json`, salida AFA por `afa_manifest.json`, ZIP, TAR).
2. **Copiar** a la carpeta del caso (no trabajar sobre el original) y verificar hash origen = hash copia.
3. Si la fuente traía `hashes.csv` (AndroidQF) verificar contra él y reportar discrepancias.

## Limitaciones que siempre se documentan
- Adquisición lógica, no física; sin root no hay `/data/data`.
- `content query` puede ser denegado por el fabricante.
- Datos eliminados no son recuperables por esta vía.
- El dispositivo está encendido: estados volátiles cambian durante la adquisición.
- `adb backup` puede devolver archivos vacíos (Android 12+).

## Reglas
- Ejecutar procesos con `subprocess.run([...], shell=False, timeout=...)`; capturar en bytes y decodificar con `errors="replace"` conservando el original.
- Nunca enviar comandos que escriban en el dispositivo (`rm`, `pm uninstall`, `settings put`, `input`...). Lista blanca de comandos en `acquisition/adb_commands.py`.
- Todo timeout o error se registra y la adquisición continúa con el siguiente artefacto.
