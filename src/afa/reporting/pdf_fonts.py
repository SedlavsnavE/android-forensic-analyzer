"""Fuentes TrueType del PDF (con acentos y eñes).

Orden de búsqueda:

1. ``afa/reporting/fonts/DejaVuSans.ttf`` y ``DejaVuSans-Bold.ttf`` (y ``DejaVuSansMono.ttf``)
   si se han incluido en el paquete junto a su licencia (ver ``fonts/README.md``).
2. DejaVu Sans instalada en el sistema (habitual en Linux).
3. Bitstream Vera, distribuida con ReportLab (DejaVu deriva de ella y cubre el español).

Las fuentes base de PDF (Helvetica) no se usan para texto de evidencia porque no
garantizan los caracteres fuera de Latin-1.
"""

from dataclasses import dataclass
from importlib import resources
from pathlib import Path

import reportlab
from reportlab.lib.fonts import addMapping
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont


@dataclass(frozen=True)
class FontSet:
    regular: str
    bold: str
    mono: str
    origin: str
    path: Path

    def missing_glyphs(self, texto: str) -> set[str]:
        """Caracteres de ``texto`` que la fuente principal no puede dibujar."""
        mapa = _cmap(self.path)
        return {c for c in set(texto) if ord(c) > 0x7F and c.isprintable() and ord(c) not in mapa}


_CMAPS: dict[Path, frozenset[int]] = {}


def _cmap(ruta: Path) -> frozenset[int]:
    if ruta not in _CMAPS:
        _CMAPS[ruta] = frozenset(TTFont("_cmap", str(ruta)).face.charToGlyph)
    return _CMAPS[ruta]


SISTEMA_DEJAVU = (
    Path("/usr/share/fonts/truetype/dejavu"),  # Debian/Ubuntu
    Path("/usr/share/fonts/TTF"),  # Arch/CachyOS (ttf-dejavu)
    Path("/usr/share/fonts/dejavu-sans-fonts"),  # Fedora
    Path("/usr/share/fonts/dejavu"),
)


def _dejavu() -> tuple[Path, str] | None:
    propias = _paquete()
    candidatos = [(propias, "DejaVu Sans (incluida en AFA)")]
    candidatos += [(d, f"DejaVu Sans del sistema ({d})") for d in SISTEMA_DEJAVU]
    for carpeta, origen in candidatos:
        if (carpeta / "DejaVuSans.ttf").is_file() and (carpeta / "DejaVuSans-Bold.ttf").is_file():
            return carpeta, origen
    return None


_REGISTRADAS: FontSet | None = None


def _paquete() -> Path:
    return Path(str(resources.files("afa.reporting").joinpath("fonts")))


def _registrar(nombre: str, ruta: Path) -> str:
    pdfmetrics.registerFont(TTFont(nombre, str(ruta)))
    return nombre


def register_fonts() -> FontSet:
    """Registra (una sola vez) y devuelve las fuentes del informe."""
    global _REGISTRADAS
    if _REGISTRADAS is not None:
        return _REGISTRADAS
    rl = Path(reportlab.__file__).parent / "fonts"
    dejavu = _dejavu()
    if dejavu:
        carpeta, origen = dejavu
        ruta = carpeta / "DejaVuSans.ttf"
        regular = _registrar("AFASans", ruta)
        bold = _registrar("AFASans-Bold", carpeta / "DejaVuSans-Bold.ttf")
        mono = (
            _registrar("AFAMono", carpeta / "DejaVuSansMono.ttf")
            if (carpeta / "DejaVuSansMono.ttf").is_file()
            else "Courier"
        )
    else:
        ruta = rl / "Vera.ttf"
        regular = _registrar("AFASans", ruta)
        bold = _registrar("AFASans-Bold", rl / "VeraBd.ttf")
        mono = "Courier"
        origen = "Bitstream Vera (distribuida con ReportLab)"
    addMapping(regular, 0, 0, regular)
    addMapping(regular, 1, 0, bold)
    addMapping(regular, 0, 1, regular)
    addMapping(regular, 1, 1, bold)
    _REGISTRADAS = FontSet(regular, bold, mono, origen, ruta)
    return _REGISTRADAS
