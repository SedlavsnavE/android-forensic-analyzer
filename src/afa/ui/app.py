"""Punto de entrada de la interfaz gráfica: ``afa`` (``afa.ui.app:main``).

Uso::

    afa [--case <carpeta del caso>] [--cases-dir <carpeta de casos>] [--investigator NOMBRE]
        [--view dashboard|cases|...]

La carpeta de casos por defecto es ``AFA_CASES_DIR`` (o la carpeta de datos del usuario).
"""

import argparse
import getpass
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from afa import __version__
from afa.ui.controller import AppController
from afa.ui.main_window import VIEWS, MainWindow
from afa.ui.theme import stylesheet


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="afa", description="Android Forensic Analyzer (interfaz)")
    p.add_argument("--case", type=Path, help="Abrir este caso al iniciar")
    p.add_argument("--cases-dir", type=Path, help="Carpeta de casos (por defecto AFA_CASES_DIR)")
    p.add_argument("--investigator", default=None, help="Nombre del perito para la custodia")
    p.add_argument("--view", choices=[v[0] for v in VIEWS], default="dashboard")
    return p


def create_window(app: QApplication, args: argparse.Namespace) -> tuple[MainWindow, AppController]:
    app.setApplicationName("AFA")
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI" if sys.platform == "win32" else "Noto Sans", 10))
    app.setStyleSheet(stylesheet())
    investigador = args.investigator or getpass.getuser() or "Investigador"
    controlador = AppController(args.cases_dir, investigador)
    ventana = MainWindow(controlador)
    if args.case:
        controlador.open_case(args.case)
    ventana.show_view(args.view)
    return ventana, controlador


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app = cast(QApplication, app)
    ventana, _ = create_window(app, args)
    ventana.show()
    return int(app.exec())


if __name__ == "__main__":
    raise SystemExit(main())
