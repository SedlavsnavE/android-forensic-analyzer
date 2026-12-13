# Manual de instalación — AFA

AFA funciona en **Windows 11** y **Linux** (probado en Arch/CachyOS y Ubuntu) con **Python 3.12**.
Cada sistema operativo usa su propio entorno virtual: `.venv-win` en Windows y `.venv-linux` en
Linux. Las herramientas externas (ADB, AndroidQF y ALEAPP) **nunca** se instalan en ese entorno:
cada una vive en su propia carpeta.

## 1. Requisitos

| Componente | Versión | Obligatorio |
|---|---|---|
| Python | 3.12.x (no 3.13) | Sí |
| ADB (Android SDK Platform-Tools) | 35 o superior | Sí, para la modalidad A |
| AndroidQF | 1.8.3 o superior | No (adquisición alternativa) |
| ALEAPP | release reciente con su propio venv | No (modalidad B) |
| Git | cualquiera | Para clonar el repositorio |

Las dependencias de Python (PySide6, Pydantic, platformdirs, ReportLab, Jinja2, Pillow,
defusedxml y python-dateutil) se instalan solas con `pip install -e ".[dev]"`. La fuente DejaVu
Sans del PDF ya viene en el paquete.

## 2. Windows 11

1. Instalar Python 3.12 desde python.org y marcar **«Add python.exe to PATH»** y el lanzador `py`.
2. Clonar el repositorio y crear el entorno:
   ```powershell
   git clone https://github.com/SedlavsnavE/android-forensic-analyzer.git AFA
   cd AFA
   .\scripts\setup_env_windows.ps1
   .\.venv-win\Scripts\Activate.ps1
   ```
   Si PowerShell bloquea el script, ejecutar solo en esa ventana:
   `Set-ExecutionPolicy -Scope Process Bypass`.
3. Herramientas externas, dentro de `tools_external\`. Git ignora esa carpeta:
   - **ADB:** descargar `platform-tools-latest-windows.zip` de
     https://developer.android.com/tools/releases/platform-tools y descomprimirlo en
     `tools_external\platform-tools\`.
   - **AndroidQF:** descargar `androidqf_windows_amd64_<versión>.exe` de
     https://github.com/mvt-project/androidqf/releases, comprobar su SHA-256 con el
     `checksums.txt` de la release y guardarlo en `tools_external\androidqf\`.
   - **ALEAPP:** `git clone https://github.com/abrignoni/ALEAPP tools_external\ALEAPP`. Después,
     dentro de esa carpeta: `py -3.12 -m venv .venv-win` y
     `.venv-win\Scripts\pip install -r requirements.txt`.
4. Comprobar: `python scripts\check_tools.py` y `afa-cli tools`.

## 3. Linux

### Arch / CachyOS
```bash
sudo pacman -S --needed git android-tools android-udev
# Python 3.12: paquete python312 (AUR), pyenv o uv
yay -S python312                 # o bien: pyenv install 3.12  /  uv python install 3.12
sudo usermod -aG adbusers "$USER"  # volver a iniciar sesión después
```

### Ubuntu / Debian
```bash
sudo apt install git python3.12 python3.12-venv adb
# Qt necesita estas bibliotecas en instalaciones mínimas:
sudo apt install libegl1 libgl1 libxkbcommon-x11-0 libdbus-1-3 libfontconfig1
```
En Ubuntu, si `adb devices` muestra `no permissions`, instalar las reglas udev
(`sudo apt install android-sdk-platform-tools-common`) y volver a conectar el teléfono.

### Entorno de AFA
```bash
git clone https://github.com/SedlavsnavE/android-forensic-analyzer.git AFA && cd AFA
./scripts/setup_env_linux.sh          # usa python3.12; otro intérprete: PYTHON=/ruta/python ./scripts/...
source .venv-linux/bin/activate
python scripts/check_tools.py
```
En Linux, AFA usa el `adb` del sistema (está en el `PATH`). AndroidQF
(`androidqf_linux_amd64_<versión>`) va en `tools_external/androidqf/` y necesita permiso de
ejecución (`chmod +x`). ALEAPP va en `tools_external/ALEAPP/`, con su `.venv-linux`.

## 4. Variables de entorno

| Variable | Uso | Por defecto |
|---|---|---|
| `AFA_CASES_DIR` | Carpeta raíz de los casos. Debe ser una **ruta absoluta** fuera del repositorio. | `platformdirs.user_data_dir("AFA")/cases`: `%LOCALAPPDATA%\AFA\cases` en Windows y `~/.local/share/AFA/cases` en Linux |
| `AFA_ADB_PATH` | Ruta de `adb` | `tools_external/platform-tools/adb[.exe]` y luego el `PATH` |
| `AFA_ANDROIDQF_PATH` | Ruta del binario de AndroidQF | La versión más reciente en `tools_external/androidqf/` |
| `AFA_ALEAPP_PATH` | Ruta de `aleapp.py` o de su carpeta | `tools_external/ALEAPP/aleapp.py` |

Orden de búsqueda de cada herramienta: ruta indicada con una opción (`--adb`, `--androidqf`) →
variable `AFA_*` → `tools_external/` → `PATH`.

Para fijar la carpeta de casos de forma permanente:

```powershell
[Environment]::SetEnvironmentVariable("AFA_CASES_DIR", "$env:USERPROFILE\Documents\AFA\cases", "User")
```

```bash
echo 'export AFA_CASES_DIR="$HOME/AFA/cases"' >> ~/.bashrc   # o ~/.config/fish/config.fish con set -gx
```

AFA se niega a crear casos dentro de un repositorio Git, para que ninguna evidencia acabe
publicada.

## 5. Preparar el teléfono

1. **Ajustes › Acerca del teléfono** y pulsar 7 veces **Número de compilación** para activar
   las opciones de desarrollador.
2. **Ajustes › Sistema › Opciones de desarrollador** y activar **Depuración USB**.
3. Conectar el cable de datos y elegir el modo **Transferencia de archivos** si lo pide.
4. Aceptar en el teléfono el diálogo **«¿Permitir depuración USB?»**, marcando «Permitir siempre
   desde este ordenador» solo si el equipo es del laboratorio.
5. Comprobar con `afa-cli devices`: el estado debe ser `device`.

Al terminar la adquisición, se recomienda desactivar la depuración USB y revocar las
autorizaciones.

## 6. Comprobar la instalación

```bash
ruff check . && ruff format --check . && mypy src
pytest -m "not device"                 # 231 pruebas sin teléfono
pytest -m device                       # con el teléfono conectado y autorizado
python scripts/generate_sample_case.py # caso sintético de prueba
afa                                    # interfaz gráfica
```

## 7. Solución de problemas

| Síntoma | Causa | Solución |
|---|---|---|
| `adb devices` muestra `unauthorized` | No se aceptó el diálogo RSA en el teléfono | Desbloquear el teléfono y aceptar. Si no aparece: Opciones de desarrollador › *Revocar autorizaciones*, desconectar y volver a conectar. |
| `no permissions (missing udev rules?)` (Linux) | Faltan reglas udev o el usuario no está en el grupo | Arch: `android-udev` y grupo `adbusers`, luego cerrar sesión. Ubuntu: `android-sdk-platform-tools-common`. |
| La lista de dispositivos sale vacía | Cable solo de carga, modo USB «solo carga» o falta el driver | Probar otro cable o puerto y el modo Transferencia de archivos. En Windows, instalar el driver USB del fabricante o el *Google USB Driver*. |
| SmartScreen bloquea AndroidQF | El binario de Windows no está firmado (`_unsigned`) | Comprobar su SHA-256 con `checksums.txt` y luego *Más información › Ejecutar de todas formas*. |
| AndroidQF no genera `packages.json` | En la 1.8.3 el módulo `packages` es interactivo | Es una limitación conocida: AFA la registra y obtiene las apps con su adquisición ADB. |
| `qt.qpa.plugin: Could not load the Qt platform plugin "xcb"` (Linux) | Faltan bibliotecas de Qt | Instalar `libxkbcommon-x11-0`, `libegl1` y `libgl1` (Ubuntu), o `qt6-base` (Arch). |
| `No existe la base de datos del caso` | `--case-dir` apunta a una carpeta que no es un caso | Usar la carpeta que contiene `case.db`. |
| `AFA_CASES_DIR debe ser una ruta absoluta` | La variable tiene una ruta relativa | Usar una ruta completa. |
| `py -3.12` no encuentra Python | Python 3.12 no está instalado o no está en el lanzador | Instalar 3.12 desde python.org; `py -0` lista las versiones disponibles. |
