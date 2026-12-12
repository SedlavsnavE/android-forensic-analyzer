"""Marcado de evidencias como solo lectura (Windows y Linux).

En Windows ``p.chmod(stat.S_IREAD)`` activa el atributo *read-only* del archivo;
en Linux elimina los permisos de escritura. En Windows el atributo no protege las
carpetas, por eso se marcan los archivos uno a uno. Es una protección contra errores,
no contra un atacante con privilegios: la garantía real la dan los hashes.
"""

import os
import stat
from pathlib import Path

_SOLO_LECTURA_ARCHIVO = stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH
_SOLO_LECTURA_CARPETA = _SOLO_LECTURA_ARCHIVO | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH


def make_read_only(path: Path) -> int:
    """Marca ``path`` (archivo o árbol) como solo lectura. Devuelve los archivos marcados."""
    if path.is_file():
        path.chmod(_SOLO_LECTURA_ARCHIVO)
        return 1
    marcados = 0
    for item in sorted(path.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        if item.is_symlink():
            continue  # nunca seguir enlaces fuera de la evidencia
        if item.is_file():
            item.chmod(_SOLO_LECTURA_ARCHIVO)
            marcados += 1
        elif item.is_dir() and os.name != "nt":
            item.chmod(_SOLO_LECTURA_CARPETA)
    if os.name != "nt":
        path.chmod(_SOLO_LECTURA_CARPETA)
    return marcados


def is_read_only(path: Path) -> bool:
    """``True`` si el archivo no tiene ningún permiso de escritura."""
    modo = path.stat().st_mode
    return not modo & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
