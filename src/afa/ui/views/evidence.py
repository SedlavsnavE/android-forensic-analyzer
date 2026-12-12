"""Explorador de evidencias: árbol de archivos con hash y tamaño y visor de solo lectura."""

from pathlib import Path, PurePosixPath

from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QSplitter,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from afa.core.errors import AFAError
from afa.integrity.manifest import MANIFEST_NAME, read_manifest
from afa.ui.controller import AppController
from afa.ui.widgets import BaseView

MAX_VISOR = 512 * 1024
RUTA_ROLE = Qt.ItemDataRole.UserRole + 1


def _tamano(n: int) -> str:
    for unidad in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidad == "GB":
            return f"{n:.0f} {unidad}" if unidad == "B" else f"{n:.1f} {unidad}"
        n /= 1024  # type: ignore[assignment]
    return str(n)


class EvidenceView(BaseView):
    title = "Explorador de evidencias"
    subtitle = (
        "Archivos sellados de cada evidencia según su manifiesto (SHA-256). El visor abre los "
        "archivos en solo lectura y no los modifica."
    )

    def __init__(self, controller: AppController) -> None:
        super().__init__(controller)
        self.modelo = QStandardItemModel(0, 3, self)
        self.modelo.setHorizontalHeaderLabels(["Archivo", "Tamaño", "SHA-256"])
        self.arbol = QTreeView()
        self.arbol.setModel(self.modelo)
        self.arbol.setAlternatingRowColors(True)
        self.arbol.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.arbol.selectionModel().currentChanged.connect(self._mostrar)
        self.info = QLabel()
        self.info.setObjectName("Muted")
        self.info.setWordWrap(True)
        self.visor = QPlainTextEdit()
        self.visor.setObjectName("Viewer")
        self.visor.setReadOnly(True)
        self.visor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        divisor = QSplitter(Qt.Orientation.Horizontal)
        divisor.addWidget(self.arbol)
        derecha = QWidget()
        lay = QVBoxLayout(derecha)
        lay.setContentsMargins(6, 0, 0, 0)
        lay.addWidget(self.info)
        lay.addWidget(self.visor, 1)
        divisor.addWidget(derecha)
        divisor.setSizes([520, 600])
        self.layout_.addWidget(divisor, 1)

    def refresh(self) -> None:
        self.modelo.removeRows(0, self.modelo.rowCount())
        self.visor.clear()
        self.info.clear()
        if not self.require_case_banner():
            return
        sesion = self.controller.require_session()
        for ev in sesion.list_evidence():
            raiz_ev = sesion.evidence_root(ev)
            nodo = QStandardItem(f"{ev.label}  [{ev.evidence_type.value}]")
            nodo.setEditable(False)
            fila = [nodo, QStandardItem(_tamano(ev.total_size)), QStandardItem(ev.sha256)]
            for item in fila[1:]:
                item.setEditable(False)
            self.modelo.appendRow(fila)
            try:
                manifiesto = read_manifest(raiz_ev / MANIFEST_NAME)
            except (AFAError, OSError, ValueError):
                nodo.appendRow([QStandardItem("(manifiesto ilegible)")])
                continue
            carpetas: dict[str, QStandardItem] = {}
            for f in manifiesto.files:
                partes = PurePosixPath(f.path).parts
                padre = nodo
                for i in range(len(partes) - 1):
                    clave = "/".join(partes[: i + 1])
                    if clave not in carpetas:
                        item = QStandardItem(partes[i])
                        item.setEditable(False)
                        padre.appendRow([item, QStandardItem(""), QStandardItem("")])
                        carpetas[clave] = item
                    padre = carpetas[clave]
                hoja = QStandardItem(partes[-1])
                hoja.setEditable(False)
                hoja.setData(str(raiz_ev.joinpath(*partes)), RUTA_ROLE)
                hoja.setToolTip(f.source_command or f.path)
                tam, sha = QStandardItem(_tamano(f.size)), QStandardItem(f.sha256)
                tam.setEditable(False)
                sha.setEditable(False)
                padre.appendRow([hoja, tam, sha])
        self.arbol.expandAll()
        if self.modelo.rowCount() == 0:
            self.banner.show_message("El caso no tiene evidencias todavía.", "info")

    def select_file(self, nombre: str) -> bool:
        """Selecciona el primer archivo con ese nombre (para pruebas y capturas)."""
        coincidencias = self.modelo.findItems(nombre, Qt.MatchFlag.MatchRecursive)
        if not coincidencias:
            return False
        self.arbol.setCurrentIndex(coincidencias[0].index())
        return True

    def _mostrar(self) -> None:
        indice = self.arbol.currentIndex().siblingAtColumn(0)
        ruta = indice.data(RUTA_ROLE)
        if not ruta:
            return
        p = Path(ruta)
        sha = indice.siblingAtColumn(2).data()
        try:
            with p.open("rb") as fh:  # solo lectura
                datos = fh.read(MAX_VISOR + 1)
        except OSError as exc:
            self.visor.setPlainText(f"No se pudo leer: {exc}")
            return
        truncado = len(datos) > MAX_VISOR
        self.info.setText(
            f"{p.name} · SHA-256 {sha}" + (" · vista truncada a 512 KB" if truncado else "")
        )
        if b"\x00" in datos[:4096]:
            self.visor.setPlainText("(archivo binario: no se muestra)")
            return
        self.visor.setPlainText(datos[:MAX_VISOR].decode("utf-8", errors="replace"))
