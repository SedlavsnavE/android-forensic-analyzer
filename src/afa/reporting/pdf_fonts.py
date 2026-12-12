"""Fuentes TrueType del PDF (con acentos y eñes).

Orden de búsqueda:

1. ``afa/reporting/fonts/DejaVuSans.ttf`` y ``DejaVuSans-Bold.ttf`` (y ``DejaVuSansMono.ttf``)
   si se han incluido en el paquete junto a su licencia (ver ``fonts/README.md``).
2. Bitstream Vera, distribuida con ReportLab (DejaVu deriva de ella y cubre el español).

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
    propias = _paquete()
    rl = Path(reportlab.__file__).parent / "fonts"
    if (propias / "DejaVuSans.ttf").is_file() and (propias / "DejaVuSans-Bold.ttf").is_file():
        regular = _registrar("AFASans", propias / "DejaVuSans.ttf")
        bold = _registrar("AFASans-Bold", propias / "DejaVuSans-Bold.ttf")
        origen = "DejaVu Sans (incluida en AFA)"
    else:
        regular = _registrar("AFASans", rl / "Vera.ttf")
        bold = _registrar("AFASans-Bold", rl / "VeraBd.ttf")
        origen = "Bitstream Vera (distribuida con ReportLab)"
    mono = (
        _registrar("AFAMono", propias / "DejaVuSansMono.ttf")
        if (propias / "DejaVuSansMono.ttf").is_file()
        else "Courier"
    )
    addMapping(regular, 0, 0, regular)
    addMapping(regular, 1, 0, bold)
    addMapping(regular, 0, 1, regular)
    addMapping(regular, 1, 1, bold)
    _REGISTRADAS = FontSet(regular, bold, mono, origen)
    return _REGISTRADAS
