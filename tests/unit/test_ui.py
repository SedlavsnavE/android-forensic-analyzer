"""Interfaz (pytest-qt): arranque, navegación, casos, tablas, filtros y tareas.

Usa el caso sintético de ``scripts/generate_sample_case.py`` (datos inventados).
"""

import importlib.util
import os
import sys
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox
from pytestqt.qtbot import QtBot

from afa.core.case_service import CaseService
from afa.core.models import CustodyAction
from afa.ui.app import build_parser, create_window
from afa.ui.controller import AppController
from afa.ui.main_window import VIEWS, MainWindow
from afa.ui.models import Column, FilterProxy, RecordTableModel, display
from afa.ui.tasks import TaskCancelledError, TaskContext
from afa.ui.theme import stylesheet

RAIZ = Path(__file__).resolve().parents[2]
ACTOR = "Perito Demo"


def _generador() -> Any:
    spec = importlib.util.spec_from_file_location(
        "generate_sample_case", RAIZ / "scripts" / "generate_sample_case.py"
    )
    assert spec and spec.loader
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["generate_sample_case"] = modulo
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture(scope="module")
def caso_sintetico(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("ui")
    return Path(_generador().generar_caso(base / "cases", base / "datos"))


@pytest.fixture
def ventana(qtbot: QtBot, caso_sintetico: Path) -> tuple[MainWindow, AppController]:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    args = build_parser().parse_args(
        ["--cases-dir", str(caso_sintetico.parent), "--investigator", ACTOR]
    )
    win, ctrl = create_window(app, args)
    qtbot.addWidget(win)
    yield win, ctrl  # type: ignore[misc]
    ctrl.shutdown()


def _abrir(ctrl: AppController, caso: Path) -> None:
    ctrl.open_case(caso)


def test_tema_y_arranque_sin_caso(ventana: tuple[MainWindow, AppController]) -> None:
    win, ctrl = ventana
    assert "@" not in stylesheet()  # todos los marcadores sustituidos
    assert win.sidebar.count() == len(VIEWS) == 15
    assert ctrl.session is None
    assert "Sin caso" in win.lbl_caso.text()
    # Sin caso, todas las vistas se muestran sin errores
    for clave, _t, _c in VIEWS:
        win.show_view(clave)


def test_navegacion_por_las_15_vistas_con_caso(
    ventana: tuple[MainWindow, AppController], caso_sintetico: Path, qtbot: QtBot
) -> None:
    win, ctrl = ventana
    _abrir(ctrl, caso_sintetico)
    assert "AFA-DEMO" in win.lbl_caso.text()
    assert "OK" in win.lbl_integridad.text()
    for i, (clave, _t, _c) in enumerate(VIEWS):
        win.sidebar.setCurrentRow(i)
        assert win.stack.currentWidget() is win.views[clave]
    dash = win.views["dashboard"]
    win.show_view("dashboard")
    assert dash.cards["contacts"].valor.text() == "60"  # type: ignore[attr-defined]
    assert dash.cards["sms"].valor.text() == "300"  # type: ignore[attr-defined]


def test_caso_sintetico_en_tablas_y_busqueda(
    ventana: tuple[MainWindow, AppController], caso_sintetico: Path
) -> None:
    win, ctrl = ventana
    _abrir(ctrl, caso_sintetico)
    esperados = {"contacts": 60, "sms": 300, "calls": 149, "apps": 113}
    for clave, total in esperados.items():
        panel = win.show_view(clave).panel  # type: ignore[attr-defined]
        assert panel.model.rowCount() == total
        assert panel.proxy.rowCount() == total
    apps = win.views["apps"].panel  # type: ignore[attr-defined]
    apps.search.setText("rastreador")
    assert apps.proxy.rowCount() == 1
    apps.search.clear()
    apps.combo.setCurrentText("Fuera de Play Store")
    assert apps.proxy.rowCount() == 6
    # columna de fuente con el archivo de evidencia
    sms = win.show_view("sms").panel  # type: ignore[attr-defined]
    cabeceras = [c.header for c in sms.model.columns]
    fuente = sms.model.index(0, cabeceras.index("Fuente")).data()
    assert fuente == "sms.stdout"
    sms.combo.setCurrentText("Enviado")
    assert 0 < sms.proxy.rowCount() < 300

    hallazgos = win.show_view("findings")
    panel = hallazgos.panel  # type: ignore[attr-defined]
    assert panel.model.rowCount() == 50
    hallazgos.f_sev.setCurrentIndex(1)  # type: ignore[attr-defined]
    assert panel.proxy.rowCount() == 1  # una de severidad alta
    panel.search.setText("zzz-no-existe")
    assert panel.proxy.rowCount() == 0
    panel.search.clear()
    panel.table.selectRow(0)
    assert "Evidencia de soporte" in hallazgos.detalle.toHtml()  # type: ignore[attr-defined]

    linea = win.show_view("timeline")
    total = linea.panel.proxy.rowCount()  # type: ignore[attr-defined]
    assert total > 0
    for tipo, caja in linea.checks.items():  # type: ignore[attr-defined]
        caja.setChecked(tipo.value == "call")
    assert linea.panel.proxy.rowCount() == 149  # type: ignore[attr-defined]

    evidencias = win.show_view("evidence")
    assert evidencias.select_file("getprop.stdout")  # type: ignore[attr-defined]
    assert "AFA-Demo X1" in evidencias.visor.toPlainText()  # type: ignore[attr-defined]


def test_crear_caso_desde_la_vista(
    ventana: tuple[MainWindow, AppController], tmp_path: Path
) -> None:
    win, ctrl = ventana
    ctrl.service = CaseService(tmp_path / "otros")
    vista = win.show_view("cases")
    vista.numero.setText("AFA-UI-001")  # type: ignore[attr-defined]
    vista.nombre.setText("Caso creado desde la interfaz")  # type: ignore[attr-defined]
    vista.investigador.setText("Perito UI")  # type: ignore[attr-defined]
    vista.crear()  # type: ignore[attr-defined]
    assert ctrl.case is not None and ctrl.case.case_number == "AFA-UI-001"
    assert ctrl.session is not None
    assert ctrl.session.custody_events()[0].action is CustodyAction.CASE_CREATED
    vista.refresh()
    assert vista.tabla.model.rowCount() == 1  # type: ignore[attr-defined]
    # Datos inválidos: error mostrado, la aplicación sigue
    errores: list[str] = []
    ctrl.error.connect(lambda m, _d: errores.append(m))
    vista.numero.setText("")  # type: ignore[attr-defined]
    vista.crear()  # type: ignore[attr-defined]
    assert errores and "No se pudo crear" in errores[0]
    for caja in win.findChildren(QMessageBox):
        caja.close()


def test_vista_informes_genera_en_segundo_plano(
    ventana: tuple[MainWindow, AppController], caso_sintetico: Path, qtbot: QtBot
) -> None:
    win, ctrl = ventana
    _abrir(ctrl, caso_sintetico)
    vista = win.show_view("reports")
    assert vista.btn_both.isEnabled()  # type: ignore[attr-defined]
    antes = vista.panel.model.rowCount()  # type: ignore[attr-defined]
    with qtbot.waitSignal(ctrl.data_changed, timeout=120000):
        vista.generar("html")  # type: ignore[attr-defined]
    qtbot.waitUntil(lambda: not ctrl.tasks.active, timeout=10000)
    vista.refresh()
    panel = vista.panel  # type: ignore[attr-defined]
    assert panel.model.rowCount() == antes + 1
    fila = panel.model.rows[0]
    assert fila["format"] == "html" and fila["status"] == "OK"
    assert "SHA-256" in vista.resultado.text()  # type: ignore[attr-defined]
    assert Path(fila["path"]).is_file()
    acciones = [e.action for e in ctrl.require_session().custody_events()]
    assert acciones[-1] is CustodyAction.REPORT_GENERATED


def test_tarea_en_segundo_plano_termina_y_recarga(
    ventana: tuple[MainWindow, AppController], caso_sintetico: Path, qtbot: QtBot
) -> None:
    win, ctrl = ventana
    _abrir(ctrl, caso_sintetico)
    vista = win.show_view("integrity")
    abiertos = [e.action for e in ctrl.require_session().custody_events()].count(
        CustodyAction.CASE_OPENED
    )
    with qtbot.waitSignal(ctrl.data_changed, timeout=30000):
        vista.verificar()  # type: ignore[attr-defined]
    qtbot.waitUntil(lambda: not ctrl.tasks.active, timeout=10000)
    assert vista.panel.model.rowCount() > 40  # type: ignore[attr-defined]
    assert "coinciden" in vista.banner.text()
    assert ctrl.integrity_ok is True
    # La tarea usó su propia conexión sin registrar CASE_OPENED adicional
    acciones = [e.action for e in ctrl.require_session().custody_events()]
    assert acciones.count(CustodyAction.CASE_OPENED) == abiertos
    assert acciones[-1] is CustodyAction.INTEGRITY_VERIFIED


def test_tarea_con_error_y_cancelada(
    ventana: tuple[MainWindow, AppController], qtbot: QtBot
) -> None:
    _win, ctrl = ventana
    errores: list[str] = []
    ctrl.error.connect(lambda m, _d: errores.append(m))

    def falla(ctx: TaskContext) -> None:
        raise ValueError("fallo simulado")

    with qtbot.waitSignal(ctrl.error, timeout=10000):
        ctrl.run_task("Prueba", falla)
    assert "fallo simulado" in errores[0]

    def larga(ctx: TaskContext) -> None:
        ctx.cancel()
        ctx.progress(1, 2, "paso")

    # La señal del controlador se conecta antes de lanzar la tarea: sin carreras.
    with qtbot.waitSignal(ctrl.message, timeout=10000, check_params_cb=lambda m: "cancelada" in m):
        tarea = ctrl.run_task("Cancelable", larga)
    qtbot.waitUntil(lambda: not ctrl.tasks.active, timeout=10000)
    assert tarea.context.is_cancelled
    with pytest.raises(TaskCancelledError):
        tarea.context.check_cancelled()


def test_modelo_y_filtro_genericos() -> None:
    modelo = RecordTableModel([Column("A", lambda r: r[0]), Column("B", lambda r: r[1])])
    modelo.set_rows([("uno", 3), ("dos", 10), ("tres", None)])
    proxy = FilterProxy()
    proxy.setSourceModel(modelo)
    proxy.set_text("TR")
    assert proxy.rowCount() == 1
    proxy.set_text("")
    proxy.set_predicate(lambda r: r[1] is not None)
    assert proxy.rowCount() == 2
    proxy.sort(1)
    assert proxy.index(0, 1).data() == "3"  # orden numérico, no alfabético
    assert modelo.headerData(0, Qt.Orientation.Horizontal) == "A"
    assert display(True) == "sí" and display(("a", "b")) == "a, b" and display(None) == ""
