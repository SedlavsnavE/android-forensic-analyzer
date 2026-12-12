"""Fixtures compartidos: solo datos sintéticos, nunca datos personales reales."""

import stat
from pathlib import Path

import pytest

from afa.core.case_service import CaseService, CaseSession
from afa.core.models import EvidenceType


def make_writable(path: Path) -> None:
    """Quita el solo lectura (solo en pruebas, para simular manipulaciones)."""
    for p in [path, *path.rglob("*")] if path.is_dir() else [path]:
        p.chmod(p.stat().st_mode | stat.S_IWUSR)


@pytest.fixture
def extraccion_sintetica(tmp_path: Path) -> Path:
    """Carpeta que imita una extracción lógica Android con datos inventados."""
    raiz = tmp_path / "originales" / "extraccion_demo"
    (raiz / "raw").mkdir(parents=True)
    (raiz / "raw" / "getprop.txt").write_text(
        "[ro.product.brand]: [DemoBrand]\n[ro.product.model]: [DemoPhone 1]\n", encoding="utf-8"
    )
    (raiz / "raw" / "packages.txt").write_text(
        "package:com.example.demo\npackage:org.example.notes\n", encoding="utf-8"
    )
    (raiz / "info.json").write_text('{"serial": "DEMO0001"}', encoding="utf-8")
    return raiz


@pytest.fixture
def archivo_sintetico(tmp_path: Path) -> Path:
    archivo = tmp_path / "originales" / "contacts_demo.vcf"
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_bytes(b"BEGIN:VCARD\nFN:Contacto Demo\nTEL:+00 000 000\nEND:VCARD\n")
    return archivo


@pytest.fixture
def servicio(tmp_path: Path) -> CaseService:
    return CaseService(tmp_path / "cases")


@pytest.fixture
def sesion(servicio: CaseService) -> CaseSession:
    s = servicio.create_case(
        case_number="AFA-2026-001",
        name="Caso de prueba",
        investigator="Investigador Demo",
        evidence_type=EvidenceType.ANDROID_ADB_LOGICAL,
        description="Caso sintético",
    )
    yield s  # type: ignore[misc]
    s.close()
