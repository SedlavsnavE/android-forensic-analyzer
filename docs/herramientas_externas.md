# Herramientas externas instaladas (Windows 11)

Todas viven en `tools_external\` (ignorado por Git), cada una en su propia carpeta.
No se modificó el PATH ni ninguna configuración global. AFA las localiza mediante
variables de entorno (`AFA_ADB_PATH`, `AFA_ANDROIDQF_PATH`, `AFA_ALEAPP_PATH`) o rutas por defecto.

Fecha de instalación: 2026-12-12.

| Herramienta | Versión | Origen | Ruta |
|---|---|---|---|
| Android SDK Platform-Tools | 37.0.3-16887417 (ADB 1.0.41) | https://dl.google.com/android/repository/platform-tools-latest-windows.zip | `tools_external\platform-tools\adb.exe` |
| AndroidQF | v1.8.3 (release 2026-05-12) | https://github.com/mvt-project/androidqf/releases/tag/v1.8.3 | `tools_external\androidqf\androidqf_windows_amd64_1.8.3_unsigned.exe` |
| ALEAPP | v2026.5.1-dev, commit `979d2a9f1a2881f83f5d37c4ba370df52c1a002c` | https://github.com/abrignoni/ALEAPP (clon `--depth 1`) | `tools_external\ALEAPP\aleapp.py` |

## Hashes SHA-256

| Archivo | SHA-256 |
|---|---|
| `platform-tools-latest-windows.zip` (8 188 601 bytes) | `89d108360a3bf2924d3bea837239edaccc22fd6ff5befd3787c4348a9fe4f09d` |
| `platform-tools\adb.exe` | `bae5ce98846b19caa74a34900850caa8b21d01976932b2ad83baeb5de5651aee` |
| `androidqf_windows_amd64_1.8.3_unsigned.exe` (10 819 072 bytes) | `2a5aa89b8aa2145d1246372ef3310ffd1e6d8a457c59b0a232c3de79892d4650` |

El hash de AndroidQF coincide con el publicado en `checksums.txt` de la release oficial
(entrada `androidqf_windows_amd64_1.8.3.exe`) y con el `digest` de la API de GitHub.
Google no publica checksum para el ZIP `latest` de Platform-Tools: se registra el hash calculado.

## Entorno de ALEAPP

- Entorno virtual propio: `tools_external\ALEAPP\.venv-win` (Python 3.14.7), con su `requirements.txt`.
- Nunca se instala en el venv de AFA. AFA lo invocará como proceso externo:
  `tools_external\ALEAPP\.venv-win\Scripts\python.exe tools_external\ALEAPP\aleapp.py -t <tipo> -i <entrada> -o <salida>`.
- Nota: el binario de AndroidQF para Windows no está firmado (`_unsigned`); SmartScreen puede avisar.

## Verificación

- `adb version` → Android Debug Bridge 1.0.41, versión 37.0.3-16887417.
- `androidqf -h` → muestra banner y ayuda (opciones `-o`, `-s`, `-m`, `-l`, `-version`...).
- `aleapp.py --help` → `ALEAPP v2026.5.1-dev`.

## Integración en AFA (Fase 6)

- AFA localiza las herramientas con `afa-cli tools`, en este orden: ruta indicada → `AFA_ADB_PATH` /
  `AFA_ANDROIDQF_PATH` / `AFA_ALEAPP_PATH` → `tools_external\` → `PATH` (`src/afa/tools/discovery.py`).
- **AndroidQF 1.8.3 no tiene opciones desatendidas** (`-n`, `-backup`, `-download`, `-intrusion-logs`
  no existen en esta versión; solo `-s`, `-o`, `-m`, `-l`, `-f`, `-c`, `-v`, `-version`). Sin `-m` ejecuta
  todos los módulos, incluido `backup` (que requiere interacción en el teléfono), y al final espera
  "Press Enter to finish". AFA detecta las opciones leyendo `-h`:
  - si existen, usa una ejecución `-n -backup none -download none -intrusion-logs no`;
  - si no (1.8.3), ejecuta un módulo seguro por vez (`-m getprop`, `settings`, `environment`, `selinux`,
    `mounts`, `root_binaries`, `processes`, `services`, `dumpsys`) en subcarpetas separadas, con la
    entrada estándar cerrada. El backup de SMS no es desatendido en 1.8.3 y AFA lo rechaza.
  - `packages` no se ejecuta por defecto: en 1.8.3 pregunta si descargar los APK y, sin terminal, falla
    con código 0 sin generar `packages.json` (comprobado el 12/12/2026). AFA detecta las líneas `ERROR:`
    de la consola y lo registra como limitación. Las apps se obtienen con la adquisición ADB de AFA.
- AndroidQF busca `adb` en el `PATH`: AFA antepone la carpeta de su `adb` solo en el entorno del proceso
  hijo (no toca el `PATH` global). Al terminar cada ejecución AndroidQF detiene el servidor adb.
- `hashes.csv` de AndroidQF guarda rutas absolutas; el hash de `command.log` se calcula antes de terminar
  de escribirlo y el de `hashes.csv` con el archivo vacío. AFA trata esas dos discrepancias como esperadas.

## Fuente del informe PDF: DejaVu Sans (incluida en AFA)

Descarga aprobada por el usuario el 2026-12-12. A diferencia de las herramientas anteriores,
la fuente **sí se versiona** en `src/afa/reporting/fonts/` junto a su licencia, porque forma
parte del paquete de AFA. La licencia de DejaVu (derivada de Bitstream Vera) permite
redistribuirla.

| Elemento | Valor |
|---|---|
| Versión | DejaVu Fonts 2.37 |
| Origen | https://github.com/dejavu-fonts/dejavu-fonts/releases/download/version_2_37/dejavu-fonts-ttf-2.37.zip |
| ZIP (5 522 795 bytes) | SHA-256 `7576310b219e04159d35ff61dd4a4ec4cdba4f35c00e002a136f00e96a908b0a` |
| `DejaVuSans.ttf` (757 076 bytes) | `7da195a74c55bef988d0d48f9508bd5d849425c1770dba5d7bfc6ce9ed848954` |
| `DejaVuSans-Bold.ttf` (705 684 bytes) | `e6476c1b80502924294eed40894c5b18e06c181444ca953e5334262df9c27724` |
| `DejaVuSansMono.ttf` (340 712 bytes) | `b4a6c3e4faab8773f4ff761d56451646409f29abedd68f05d38c2df667d3c582` |
| `LICENSE-DejaVu.txt` | `7a083b136e64d064794c3419751e5c7dd10d2f64c108fe5ba161eae5e5958a93` |

Verificación:
- `register_fonts()` devuelve «DejaVu Sans (incluida en AFA)».
- `missing_glyphs("← ✓ € — Привет αβγ ñ")` devuelve un conjunto vacío.
- Las pruebas `test_fuente_pdf_y_glifos_poco_comunes` y `test_pdf_avisa_de_glifos_que_faltan` se superan.
- Se regeneraron el informe de ejemplo (`reports/ejemplo_sintetico/`) y el informe del caso real en su carpeta de casos. La integridad previa y la cadena de custodia dieron OK.
