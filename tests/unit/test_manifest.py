"""Manifiesto de evidencia y verificación OK/MODIFIED/MISSING/UNEXPECTED."""

import json
from pathlib import Path

import pytest

from afa.core.errors import IntegrityError
from afa.core.models import VerificationStatus
from afa.integrity.manifest import (
    MANIFEST_NAME,
    build_manifest,
    manifest_digest,
    read_manifest,
    verify_tree,
    write_manifest,
)


def _estados(reporte: object) -> dict[str, VerificationStatus]:
    return {f.path: f.status for f in reporte.files}  # type: ignore[attr-defined]


def test_rutas_relativas_posix(extraccion_sintetica: Path) -> None:
    m = build_manifest(extraccion_sintetica, "caso", "ev")
    rutas = [f.path for f in m.files]
    assert rutas == ["info.json", "raw/getprop.txt", "raw/packages.txt"]
    assert all("\\" not in r for r in rutas)
    assert m.manifest_sha256 == manifest_digest(m.files)
    assert m.tool["name"] == "AFA"


def test_digest_independiente_del_orden(extraccion_sintetica: Path) -> None:
    m = build_manifest(extraccion_sintetica, "caso", "ev")
    assert manifest_digest(reversed(m.files)) == m.manifest_sha256


def test_escribir_y_leer(extraccion_sintetica: Path) -> None:
    m = build_manifest(extraccion_sintetica, "caso", "ev", {"raw/getprop.txt": "adb shell getprop"})
    ruta = write_manifest(m, extraccion_sintetica)
    assert ruta.name == MANIFEST_NAME
    leido = read_manifest(ruta)
    assert leido == m
    assert leido.files[1].source_command == "adb shell getprop"
    # El manifiesto no se incluye a sí mismo al volver a verificar
    assert verify_tree(extraccion_sintetica, leido).ok


def test_no_sobrescribe_manifiesto(extraccion_sintetica: Path) -> None:
    m = build_manifest(extraccion_sintetica, "caso", "ev")
    write_manifest(m, extraccion_sintetica)
    with pytest.raises(IntegrityError):
        write_manifest(m, extraccion_sintetica)


def test_detecta_modificado_ausente_e_inesperado(extraccion_sintetica: Path) -> None:
    m = build_manifest(extraccion_sintetica, "caso", "ev")
    (extraccion_sintetica / "raw" / "getprop.txt").write_text("alterado", encoding="utf-8")
    (extraccion_sintetica / "info.json").unlink()
    (extraccion_sintetica / "raw" / "nuevo.txt").write_text("extra", encoding="utf-8")

    reporte = verify_tree(extraccion_sintetica, m)
    assert not reporte.ok
    assert _estados(reporte) == {
        "info.json": VerificationStatus.MISSING,
        "raw/getprop.txt": VerificationStatus.MODIFIED,
        "raw/packages.txt": VerificationStatus.OK,
        "raw/nuevo.txt": VerificationStatus.UNEXPECTED,
    }
    assert reporte.count(VerificationStatus.OK) == 1


def test_detecta_manifiesto_manipulado(extraccion_sintetica: Path) -> None:
    m = build_manifest(extraccion_sintetica, "caso", "ev")
    ruta = write_manifest(m, extraccion_sintetica)
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos["files"][0]["sha256"] = "0" * 64
    ruta.write_text(json.dumps(datos), encoding="utf-8")

    manipulado = read_manifest(ruta)
    reporte = verify_tree(extraccion_sintetica, manipulado)
    assert not reporte.manifest_intact
    assert not reporte.ok


def test_detecta_manifiesto_regenerado_por_atacante(extraccion_sintetica: Path) -> None:
    """Si alguien altera un archivo y regenera el manifiesto, el digest de la BD lo delata."""
    original = build_manifest(extraccion_sintetica, "caso", "ev")
    (extraccion_sintetica / "info.json").write_text("{}", encoding="utf-8")
    regenerado = build_manifest(extraccion_sintetica, "caso", "ev")
    assert verify_tree(extraccion_sintetica, regenerado).ok
    reporte = verify_tree(extraccion_sintetica, regenerado, original.manifest_sha256)
    assert not reporte.manifest_intact


def test_manifiesto_invalido(tmp_path: Path) -> None:
    ruta = tmp_path / MANIFEST_NAME
    ruta.write_text("{no es json", encoding="utf-8")
    with pytest.raises(IntegrityError):
        read_manifest(ruta)
    with pytest.raises(IntegrityError):
        read_manifest(tmp_path / "no_existe.json")
