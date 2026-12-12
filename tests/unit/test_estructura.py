"""Fase 4: valida la estructura del proyecto y la independencia entre capas."""

import importlib
from pathlib import Path

import pytest

import afa

ROOT = Path(__file__).resolve().parents[2]
PAQUETES = [
    "core",
    "acquisition",
    "parsers",
    "analysis",
    "integrity",
    "database",
    "reporting",
    "ui",
    "tools",
]
SKILLS = [
    "android-forensics",
    "forensic-acquisition",
    "artifact-analysis",
    "evidence-integrity",
    "forensic-reporting",
    "python-quality",
]


def test_version() -> None:
    assert afa.__version__ == "0.1.0"


@pytest.mark.parametrize("nombre", PAQUETES)
def test_paquete_importable(nombre: str) -> None:
    assert importlib.import_module(f"afa.{nombre}").__doc__


@pytest.mark.parametrize("skill", SKILLS)
def test_skill_tiene_frontmatter(skill: str) -> None:
    texto = (ROOT / ".claude" / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    assert texto.startswith("---\n")
    assert f"name: {skill}\n" in texto
    assert "\ndescription: " in texto


@pytest.mark.parametrize(
    "archivo", ["README.md", "CLAUDE.md", "pyproject.toml", ".gitignore", "LICENSE"]
)
def test_archivos_raiz(archivo: str) -> None:
    assert (ROOT / archivo).is_file()


def test_evidencias_fuera_de_git() -> None:
    reglas = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "cases/" in reglas
    assert "evidence/" in reglas


def test_motor_no_importa_qt() -> None:
    """Regla de CLAUDE.md: solo afa.ui puede importar PySide6."""
    for py in (ROOT / "src" / "afa").rglob("*.py"):
        if "ui" in py.relative_to(ROOT / "src" / "afa").parts:
            continue
        assert "PySide6" not in py.read_text(encoding="utf-8"), py
