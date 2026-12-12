"""Ventana principal: barra lateral de navegación, vistas y barra de estado."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from afa import __version__
from afa.ui.controller import AppController
from afa.ui.views.acquisition import AcquisitionView
from afa.ui.views.analysis import AnalysisView
from afa.ui.views.cases import CasesView
from afa.ui.views.dashboard import DashboardView
from afa.ui.views.devices import DevicesView
from afa.ui.views.evidence import EvidenceView
from afa.ui.views.findings import FindingsView
from afa.ui.views.integrity import CustodyView, IntegrityView
from afa.ui.views.records import AppsView, CallsView, ContactsView, SmsView
from afa.ui.views.reports import ReportsView
from afa.ui.views.timeline import TimelineView
from afa.ui.widgets import BaseView

# (clave, texto de la barra lateral, clase)
VIEWS: tuple[tuple[str, str, type[BaseView]], ...] = (
    ("dashboard", "▣  Dashboard", DashboardView),
    ("cases", "▤  Investigaciones", CasesView),
    ("devices", "▢  Dispositivos", DevicesView),
    ("acquisition", "⇩  Adquisición", AcquisitionView),
    ("evidence", "▦  Evidencias", EvidenceView),
    ("contacts", "☺  Contactos", ContactsView),
    ("sms", "✉  SMS", SmsView),
    ("calls", "☎  Llamadas", CallsView),
    ("apps", "◫  Aplicaciones", AppsView),
    ("analysis", "∑  Análisis", AnalysisView),
    ("timeline", "⧗  Línea temporal", TimelineView),
    ("findings", "⚑  Hallazgos", FindingsView),
    ("integrity", "✓  Integridad", IntegrityView),
    ("custody", "⛓  Cadena de custodia", CustodyView),
    ("reports", "▧  Informes", ReportsView),
)


class MainWindow(QMainWindow):
    def __init__(self, controller: AppController) -> None:
        super().__init__()
        self.controller = controller
        self.setWindowTitle(f"AFA — Android Forensic Analyzer {__version__}")
        self.resize(1400, 860)

        self.sidebar = QListWidget()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(220)
        self.stack = QStackedWidget()
        self.views: dict[str, BaseView] = {}
        for clave, texto, clase in VIEWS:
            vista = clase(controller)
            self.views[clave] = vista
            self.stack.addWidget(vista)
            item = QListWidgetItem(texto)
            item.setData(Qt.ItemDataRole.UserRole, clave)
            self.sidebar.addItem(item)
        self.sidebar.currentRowChanged.connect(self._cambiar)

        marca = QLabel("AFA  ·  Forense Android")
        marca.setObjectName("Brand")
        lateral = QVBoxLayout()
        lateral.setContentsMargins(0, 0, 0, 0)
        lateral.setSpacing(0)
        lateral.addWidget(marca)
        lateral.addWidget(self.sidebar, 1)
        panel_lateral = QWidget()
        panel_lateral.setLayout(lateral)
        panel_lateral.setFixedWidth(220)

        central = QWidget()
        lay = QHBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(panel_lateral)
        lay.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.lbl_caso = QLabel("Sin caso")
        self.lbl_dispositivo = QLabel("Dispositivo: —")
        self.lbl_integridad = QLabel("Integridad: —")
        self.lbl_tarea = QLabel("")
        self.barra_tarea = QProgressBar()
        self.barra_tarea.setRange(0, 0)
        self.barra_tarea.setFixedWidth(140)
        self.barra_tarea.hide()
        sb = self.statusBar()
        sb.addPermanentWidget(self.lbl_caso, 1)
        sb.addPermanentWidget(self.lbl_tarea)
        sb.addPermanentWidget(self.barra_tarea)
        sb.addPermanentWidget(self.lbl_dispositivo)
        sb.addPermanentWidget(self.lbl_integridad)

        controller.case_changed.connect(self._caso)
        controller.data_changed.connect(self._refrescar_actual)
        controller.integrity_changed.connect(self._integridad)
        controller.device_changed.connect(
            lambda s: self.lbl_dispositivo.setText(f"Dispositivo: {s or '—'}")
        )
        controller.message.connect(lambda m: self.statusBar().showMessage(m, 8000))
        controller.error.connect(self._error)
        controller.tasks.busy_changed.connect(self._ocupado)
        self.sidebar.setCurrentRow(0)
        self._caso()

    # --- navegación ------------------------------------------------------------------
    def show_view(self, clave: str) -> BaseView:
        indice = [v[0] for v in VIEWS].index(clave)
        self.sidebar.setCurrentRow(indice)
        return self.views[clave]

    def _cambiar(self, fila: int) -> None:
        self.stack.setCurrentIndex(fila)
        self._refrescar_actual()

    def _refrescar_actual(self) -> None:
        vista = self.stack.currentWidget()
        if isinstance(vista, BaseView):
            try:
                vista.refresh()
            except Exception as exc:
                self._error(f"Error al mostrar «{vista.title}»: {exc}", "")

    # --- barra de estado -------------------------------------------------------------
    def _caso(self) -> None:
        caso = self.controller.case
        if caso is None:
            self.lbl_caso.setText("Sin caso abierto")
            self.lbl_integridad.setText("Integridad: —")
            self.lbl_integridad.setObjectName("")
        else:
            self.lbl_caso.setText(f"Caso {caso.case_number} — {caso.name} · {caso.investigator}")
            serie = next(
                (
                    e.original_path.split("://", 1)[1]
                    for e in reversed(self.controller.require_session().list_evidence())
                    if "://" in e.original_path
                ),
                None,
            )
            if serie:
                self.lbl_dispositivo.setText(f"Dispositivo: {serie}")
        self._refrescar_actual()

    def _integridad(self, ok: bool, texto: str) -> None:
        self.lbl_integridad.setText(f"Integridad: {texto}")
        self.lbl_integridad.setObjectName("IntegrityOk" if ok else "IntegrityBad")
        self.lbl_integridad.style().unpolish(self.lbl_integridad)
        self.lbl_integridad.style().polish(self.lbl_integridad)

    def _ocupado(self, ocupado: bool, nombre: str) -> None:
        self.barra_tarea.setVisible(ocupado)
        self.lbl_tarea.setText(f"En curso: {nombre}" if ocupado else "")

    def _error(self, mensaje: str, detalle: str) -> None:
        self.statusBar().showMessage(mensaje, 15000)
        caja = QMessageBox(self)
        caja.setIcon(QMessageBox.Icon.Warning)
        caja.setWindowTitle("AFA")
        caja.setText(mensaje)
        if detalle:
            caja.setDetailedText(detalle)
        caja.setModal(False)
        caja.show()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self.controller.shutdown()
        event.accept()
