"""Investigaciones: crear caso (campos del §5.1) y abrir casos existentes."""

from pathlib import Path

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from afa.core.errors import AFAError
from afa.core.models import Case, EvidenceType
from afa.ui.controller import AppController
from afa.ui.models import Column
from afa.ui.widgets import BaseView, TablePanel

TIPOS_EVIDENCIA = {
    EvidenceType.ANDROID_ADB_LOGICAL: "Adquisición lógica ADB",
    EvidenceType.ANDROIDQF_EXTRACTION: "Extracción AndroidQF",
    EvidenceType.FILESYSTEM_EXTRACTION: "Extracción de sistema de archivos",
    EvidenceType.ANDROID_BACKUP: "Copia de seguridad Android",
    EvidenceType.OTHER: "Otra",
}


class CasesView(BaseView):
    title = "Investigaciones"
    subtitle = (
        "Los casos se guardan fuera del repositorio, en la carpeta de casos (AFA_CASES_DIR). "
        "Toda operación queda en la cadena de custodia."
    )

    def __init__(self, controller: AppController) -> None:
        super().__init__(controller)
        cuerpo = QHBoxLayout()
        self.layout_.addLayout(cuerpo, 1)

        grupo = QGroupBox("Nuevo caso (§5.1)")
        form = QFormLayout(grupo)
        self.numero = QLineEdit()
        self.numero.setPlaceholderText("p. ej. AFA-2026-001")
        self.nombre = QLineEdit()
        self.investigador = QLineEdit(controller.investigator)
        self.fecha = QDateEdit(QDate.currentDate())
        self.fecha.setCalendarPopup(True)
        self.fecha.setDisplayFormat("yyyy-MM-dd")
        self.tipo = QComboBox()
        for tipo, texto in TIPOS_EVIDENCIA.items():
            self.tipo.addItem(texto, tipo.value)
        self.descripcion = QPlainTextEdit()
        self.descripcion.setFixedHeight(70)
        self.observaciones = QPlainTextEdit()
        self.observaciones.setFixedHeight(70)
        form.addRow("Número de caso", self.numero)
        form.addRow("Nombre", self.nombre)
        form.addRow("Investigador", self.investigador)
        form.addRow("Fecha de análisis", self.fecha)
        form.addRow("Tipo de evidencia", self.tipo)
        form.addRow("Descripción", self.descripcion)
        form.addRow("Observaciones", self.observaciones)
        self.btn_crear = QPushButton("Crear caso")
        self.btn_crear.setObjectName("Primary")
        self.btn_crear.clicked.connect(self.crear)
        form.addRow(self.btn_crear)
        cuerpo.addWidget(grupo, 2)

        derecha = QVBoxLayout()
        lista = QGroupBox("Casos en la carpeta de casos")
        lay = QVBoxLayout(lista)
        self.tabla = TablePanel(
            [
                Column("Número", lambda c: c[1].case_number if c[1] else "?"),
                Column("Nombre", lambda c: c[1].name if c[1] else "(ilegible)"),
                Column("Investigador", lambda c: c[1].investigator if c[1] else ""),
                Column("Fecha", lambda c: c[1].analysis_date if c[1] else ""),
                Column("Carpeta", lambda c: c[0].name),
            ],
            placeholder="Buscar caso…",
        )
        self.tabla.table.doubleClicked.connect(lambda _i: self.abrir_seleccionado())
        lay.addWidget(self.tabla)
        botones = QHBoxLayout()
        self.btn_abrir = QPushButton("Abrir seleccionado")
        self.btn_abrir.clicked.connect(self.abrir_seleccionado)
        self.btn_buscar = QPushButton("Abrir carpeta…")
        self.btn_buscar.clicked.connect(self.abrir_carpeta)
        self.btn_cerrar = QPushButton("Cerrar caso")
        self.btn_cerrar.clicked.connect(controller.close_case)
        for b in (self.btn_abrir, self.btn_buscar, self.btn_cerrar):
            botones.addWidget(b)
        lay.addLayout(botones)
        derecha.addWidget(lista)
        cuerpo.addLayout(derecha, 3)

    def refresh(self) -> None:
        filas: list[tuple[Path, Case | None]] = []
        for carpeta in self.controller.service.list_cases():
            try:
                filas.append((carpeta, self.controller.service.peek_case(carpeta)))
            except AFAError:
                filas.append((carpeta, None))
        self.tabla.set_rows(filas)
        caso = self.controller.case
        if caso:
            self.banner.show_message(
                f"Caso activo: {caso.case_number} — {caso.name}",
                "ok",
            )
        else:
            self.banner.show_message(
                f"Carpeta de casos: {self.controller.service.cases_root}", "info"
            )
        self.btn_cerrar.setEnabled(caso is not None)

    def crear(self) -> None:
        try:
            investigador = self.investigador.text().strip()
            self.controller.investigator = investigador or self.controller.investigator
            self.controller.create_case(
                case_number=self.numero.text().strip(),
                name=self.nombre.text().strip(),
                investigator=investigador,
                analysis_date=self.fecha.date().toPython(),
                evidence_type=self.tipo.currentData(),
                description=self.descripcion.toPlainText().strip(),
                observations=self.observaciones.toPlainText().strip(),
            )
        except (AFAError, ValueError) as exc:
            self.controller.error.emit(f"No se pudo crear el caso: {exc}", "")
            return
        self.numero.clear()
        self.nombre.clear()
        self.descripcion.clear()
        self.observaciones.clear()

    def abrir_seleccionado(self) -> None:
        fila = self.tabla.selected()
        if fila:
            self._abrir(fila[0])

    def abrir_carpeta(self) -> None:
        carpeta = QFileDialog.getExistingDirectory(
            self, "Carpeta del caso", str(self.controller.service.cases_root)
        )
        if carpeta:
            self._abrir(Path(carpeta))

    def _abrir(self, carpeta: Path) -> None:
        try:
            self.controller.open_case(carpeta)
        except AFAError as exc:
            self.controller.error.emit(f"No se pudo abrir el caso: {exc}", "")
