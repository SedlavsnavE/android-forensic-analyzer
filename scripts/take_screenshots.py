"""Capturas de la interfaz con un CASO SINTÉTICO (nunca con evidencias reales).

Genera un caso con ``generate_sample_case.py`` en una carpeta temporal (o usa ``--case``),
lo abre en la interfaz y guarda una imagen PNG por vista en ``docs/screenshots/``.

Uso::

    python scripts/take_screenshots.py [--case <caso sintético>] [--out docs/screenshots]
"""

import argparse
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.path.insert(0, str(RAIZ / "scripts"))

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

VISTAS = (
    "dashboard",
    "cases",
    "evidence",
    "contacts",
    "sms",
    "calls",
    "apps",
    "analysis",
    "timeline",
    "findings",
    "integrity",
    "custody",
    "acquisition",
    "devices",
    "reports",
)


def esperar(ms: int) -> None:
    bucle = QEventLoop()
    QTimer.singleShot(ms, bucle.quit)
    bucle.exec()


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--case", type=Path, help="Caso sintético ya generado")
    p.add_argument("--out", type=Path, default=RAIZ / "docs" / "screenshots")
    p.add_argument("--width", type=int, default=1440)
    p.add_argument("--height", type=int, default=900)
    args = p.parse_args(argv)

    from afa.core.case_service import CaseService

    temporal = None
    if args.case:
        caso = args.case
        cases_dir = caso.parent
        if "sintético" not in CaseService.peek_case(caso).name.lower():
            print("Solo se capturan casos sintéticos (nombre «Caso sintético…»).")
            return 2
    else:
        from generate_sample_case import generar_caso

        temporal = tempfile.TemporaryDirectory(prefix="afa_demo_")
        cases_dir = Path(temporal.name)
        caso = generar_caso(cases_dir)

    from afa.ui.app import build_parser, create_window

    app = QApplication.instance() or QApplication(sys.argv[:1])
    assert isinstance(app, QApplication)  # noqa: S101
    ventana, controlador = create_window(
        app,
        build_parser().parse_args(
            ["--case", str(caso), "--cases-dir", str(cases_dir), "--investigator", "Perito Demo"]
        ),
    )
    ventana.resize(args.width, args.height)
    ventana.show()
    args.out.mkdir(parents=True, exist_ok=True)
    esperar(400)
    for i, clave in enumerate(VISTAS, start=1):
        vista = ventana.show_view(clave)
        if clave == "integrity":
            vista.verificar()
            controlador.tasks.wait(30000)
        if clave == "reports":
            vista.generar("both")
            controlador.tasks.wait(180000)
            esperar(300)
            vista.refresh()
            vista.panel.table.selectRow(0)
        if clave == "evidence":
            vista.select_file("getprop.stdout")
        if clave == "findings":
            panel = vista.panel
            panel.table.selectRow(0)
        if clave == "apps":
            panel = vista.panel
            panel.combo.setCurrentText("Fuera de Play Store")
            panel.table.selectRow(0)
        esperar(500)
        QCoreApplication.processEvents()
        destino = args.out / f"{i:02d}_{clave}.png"
        ventana.grab().save(str(destino))
        print(destino.relative_to(RAIZ) if destino.is_relative_to(RAIZ) else destino)
    controlador.shutdown()
    ventana.close()
    if temporal is not None:
        _hacer_borrable(Path(temporal.name))
        temporal.cleanup()
    return 0


def _hacer_borrable(raiz: Path) -> None:
    import stat

    for ruta in raiz.rglob("*"):
        ruta.chmod(ruta.stat().st_mode | stat.S_IWUSR)


if __name__ == "__main__":
    raise SystemExit(main())
