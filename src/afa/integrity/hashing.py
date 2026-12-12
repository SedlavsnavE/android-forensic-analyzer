"""Cálculo de SHA-256, MD5 y SHA-1 en una sola pasada por bloques.

SHA-256 es el hash obligatorio de AFA; MD5 y SHA-1 se calculan como complementarios
para compatibilidad con otras herramientas forenses (requisito 5.3 del enunciado).
"""

import hashlib
from pathlib import Path

from afa.core.errors import IntegrityError
from afa.core.models import HashSet

CHUNK_SIZE = 1024 * 1024  # 1 MiB


def hash_file(path: Path, chunk_size: int = CHUNK_SIZE) -> HashSet:
    """Calcula los hashes de ``path`` abriéndolo solo en lectura binaria."""
    sha256 = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    sha1 = hashlib.sha1(usedforsecurity=False)
    size = 0
    try:
        with path.open("rb") as fh:
            while bloque := fh.read(chunk_size):
                sha256.update(bloque)
                md5.update(bloque)
                sha1.update(bloque)
                size += len(bloque)
    except OSError as exc:
        raise IntegrityError(f"No se pudo leer {path} para calcular su hash: {exc}") from exc
    return HashSet(sha256=sha256.hexdigest(), md5=md5.hexdigest(), sha1=sha1.hexdigest(), size=size)


def sha256_bytes(data: bytes) -> str:
    """SHA-256 en hexadecimal de un bloque de bytes."""
    return hashlib.sha256(data).hexdigest()
