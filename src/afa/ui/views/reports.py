"""Informes: generación HTML/PDF en segundo plano y listado de informes registrados."""

from pathlib import Path
from typing import Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPushButton

from afa.core.case_service import CaseSession
from afa.reporting.service import ReportResult, generate_report, list_reports
from afa.ui.controller import AppController
from afa.ui.models import Column
from afa.ui.tasks import TaskContext
from afa.ui.theme import COLORS
from afa.ui.widgets import BaseView, TablePanel

COLOR_ESTADO = {"OK": COLORS["ok"], "FALTA": COLORS["error"], "MODIFICADO": COLORS["error"]}


def make_report(formato: str, actor: str, annex: str = "summary") -> Any:
    """Tarea de fondo: genera el informe con la sesión propia del hilo."""

    def trabajo(s: CaseSession, ctx: TaskContext) -> ReportResult:
        ctx.log(f"Generando informe ({formato}); se re-verifica la integridad antes.")
        return generate_report(s, actor, formato, progress=ctx.progress, annex=annex)

    return trabajo


class ReportsView(BaseView):
    title = "Informes"
    subtitle = (
        "Informe técnico con las 10 secciones del enunciado (HTML autocontenido y PDF). Antes "
        "de generarlo se re-verifican las evidencias y la cadena de custodia; el SHA-256 de "
        "cada informe se registra en la custodia (REPORT_GENERATED)."
    )

    def __init__(self, controller: AppController) -> None:
        super().__init__(controller)
        barra = QHBoxLayout()
        self.btn_html = QPushButton("Generar HTML")
        self.btn_pdf = QPushButton("Generar PDF")
        self.btn_both = QPushButton("Generar HTML y PDF")
        self.btn_both.setObjectName("Primary")
        self.btn_open = QPushButton("Abrir informe")
        self.btn_folder = QPushButton("Abrir carpeta")
        self.btn_html.clicked.connect(lambda: self.generar("html"))
        self.btn_pdf.clicked.connect(lambda: self.generar("pdf"))
        self.btn_both.clicked.connect(lambda: self.generar("both"))
        self.btn_open.clicked.connect(self.abrir_informe)
        self.btn_folder.clicked.connect(self.abrir_carpeta)
        for b in (self.btn_html, self.btn_pdf, self.btn_both, self.btn_open, self.btn_folder):
            barra.addWidget(b)
        self.chk_full = QCheckBox("Anexos completos en el PDF")
        self.chk_full.setToolTip(
            "Por defecto el PDF resume los anexos (primeras filas); el HTML siempre es completo."
        )
        barra.addWidget(self.chk_full)
        barra.addStretch(1)
        self.layout_.addLayout(barra)
        self.resultado = QLabel()
        self.resultado.setObjectName("Muted")
        self.resultado.setWordWrap(True)
        self.layout_.addWidget(self.resultado)
        self.panel = TablePanel(
            [
                Column("Fecha (UTC)", lambda r: r["timestamp_utc"]),
                Column("Formato", lambda r: str(r["format"]).upper()),
                Column("Archivo", lambda r: Path(r["path"]).name),
                Column("Perito", lambda r: r["actor"]),
                Column(
                    "Integridad previa",
                    lambda r: "OK" if r["integrity_ok"] else "CON DIFERENCIAS",
                    color=lambda r: COLORS["ok"] if r["integrity_ok"] else COLORS["error"],
                ),
                Column("SHA-256 registrado", lambda r: r["sha256"]),
                Column(
                    "Estado actual",
                    lambda r: r["status"],
                    color=lambda r: COLOR_ESTADO.get(str(r["status"]), COLORS["text"]),
                ),
            ],
            {"HTML": lambda r: r["format"] == "html", "PDF": lambda r: r["format"] == "pdf"},
            "Buscar informe…",
        )
        self.panel.table.doubleClicked.connect(lambda _i: self.abrir_informe())
        self.layout_.addWidget(self.panel, 1)
        self.controller.tasks.busy_changed.connect(lambda _b: self._botones())

    # --- acciones -----------------------------------------------------------------
    def generar(self, formato: str) -> None:
        if not self.require_case_banner():
            return
        self.resultado.setText("Generando informe…")
        self.controller.run_case_task(
            "Informe",
            make_report(
                formato,
                self.controller.investigator,
                "full" if self.chk_full.isChecked() else "summary",
            ),
            self._terminado,
        )

    def _terminado(self, res: ReportResult) -> None:
        lineas = [f"{f.format.upper()}: {f.path.name} · SHA-256 {f.sha256}" for f in res.files]
        self.resultado.setText("\n".join(lineas))
        if res.integrity_ok:
            self.banner.show_message(
                "Informe generado. Integridad verificada antes de generarlo.", "ok"
            )
        else:
            self.banner.show_message(
                "Informe generado CON ADVERTENCIA: la verificación de integridad o de la cadena "
                "de custodia no fue correcta (ver sección 3 del informe).",
                "error",
            )
        self.controller.message.emit("Informe generado")

    def seleccionado(self) -> Path | None:
        fila = self.panel.selected()
        if fila is not None:
            return Path(fila["path"])
        filas = self.panel.model.rows
        return Path(filas[0]["path"]) if filas else None

    def abrir_informe(self) -> None:
        ruta = self.seleccionado()
        if ruta is None or not ruta.is_file():
            self.banner.show_message("No hay ningún informe que abrir.", "warn")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(ruta)))

    def abrir_carpeta(self) -> None:
        if self.controller.session is None:
            return
        carpeta = self.controller.session.case_dir / "reports"
        carpeta.mkdir(exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(carpeta)))

    def _botones(self) -> None:
        hay_caso = self.controller.session is not None
        libre = not self.controller.tasks.active
        for b in (self.btn_html, self.btn_pdf, self.btn_both):
            b.setEnabled(hay_caso and libre)
        for b in (self.btn_open, self.btn_folder):
            b.setEnabled(hay_caso)

    def refresh(self) -> None:
        self._botones()
        if not self.require_case_banner():
            self.panel.set_rows([])
            return
        filas = list_reports(self.controller.require_session())
        self.panel.set_rows(filas)
        if not filas:
            self.banner.show_message("El caso aún no tiene informes generados.", "info")
