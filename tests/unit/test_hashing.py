"""Hashing SHA-256/MD5/SHA-1 en una pasada."""

from pathlib import Path

import pytest

from afa.core.errors import IntegrityError
from afa.integrity.hashing import hash_file, sha256_bytes


def test_vectores_conocidos(tmp_path: Path) -> None:
    f = tmp_path / "abc.bin"
    f.write_bytes(b"abc")
    h = hash_file(f)
    assert h.sha256 == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert h.md5 == "900150983cd24fb0d6963f7d28e17f72"
    assert h.sha1 == "a9993e364706816aba3e25717850c26c9cd0d89d"
    assert h.size == 3


def test_por_bloques_igual_que_en_memoria(tmp_path: Path) -> None:
    datos = bytes(range(256)) * 5000  # ~1,2 MiB
    f = tmp_path / "grande.bin"
    f.write_bytes(datos)
    assert hash_file(f, chunk_size=4096).sha256 == sha256_bytes(datos)
    assert hash_file(f).size == len(datos)


def test_archivo_vacio(tmp_path: Path) -> None:
    f = tmp_path / "vacio"
    f.write_bytes(b"")
    assert hash_file(f).sha256 == sha256_bytes(b"")


def test_no_modifica_el_archivo(tmp_path: Path) -> None:
    f = tmp_path / "x.txt"
    f.write_bytes(b"contenido")
    antes = f.stat().st_mtime_ns
    hash_file(f)
    assert f.read_bytes() == b"contenido"
    assert f.stat().st_mtime_ns == antes


def test_archivo_inexistente(tmp_path: Path) -> None:
    with pytest.raises(IntegrityError):
        hash_file(tmp_path / "no_existe")
