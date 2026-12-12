"""Informes: marcador de posición conectado a la Fase 10 (HTML con Jinja2 y PDF con ReportLab)."""

from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from afa.ui.controller import AppController
from afa.ui.widgets import BaseView


class ReportsView(BaseView):
    title = "Informes"
    subtitle = (
        "El informe técnico incluirá caso, evidencias con hashes, verificación de integridad, "
        "cadena de custodia, estadísticas, hallazgos (hecho/inferencia/sospecha), línea "
        "temporal y limitaciones de la adquisición."
    )

    def __init__(self, controller: AppController) -> None:
        super().__init__(controller)
        grupo = QGroupBox("Generación de informes")
        lay = QVBoxLayout(grupo)
        botones = QHBoxLayout()
        self.btn_html = QPushButton("Generar informe HTML")
        self.btn_pdf = QPushButton("Generar informe PDF")
        for b in (self.btn_html, self.btn_pdf):
            b.setEnabled(False)
            b.setToolTip("Disponible en la Fase 10")
            botones.addWidget(b)
        botones.addStretch(1)
        lay.addLayout(botones)
        aviso = QLabel("Fase 10: pendiente de implementar.")
        aviso.setObjectName("Muted")
        lay.addWidget(aviso)
        self.layout_.addWidget(grupo)
        self.layout_.addStretch(1)

    def refresh(self) -> None:
        self.banner.show_message("Fase 10: los informes HTML y PDF aún no están disponibles.")
