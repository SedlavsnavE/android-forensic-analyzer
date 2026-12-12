"""Adquisición: ADB lógica, AndroidQF o importación, con progreso, log en vivo y cancelar."""

from pathlib import Path
from typing import Any

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
)

from afa.core.case_service import CaseSession
from afa.core.errors import AFAError
from afa.core.models import CustodyAction
from afa.tools.androidqf import DEFAULT_MODULES, AndroidQF
from afa.tools.discovery import Tool, find_tool
from afa.ui.controller import AppController
from afa.ui.tasks import Task, TaskCancelledError, TaskContext
from afa.ui.views.devices import adb_client
from afa.ui.widgets import BaseView

MODOS = {
    "adb": "Adquisición lógica ADB (AFA)",
    "androidqf": "AndroidQF (herramienta externa)",
    "import": "Importar extracción existente (carpeta o ZIP)",
}


class AcquisitionView(BaseView):
    title = "Adquisición"
    subtitle = (
        "Las salidas se guardan crudas, se calcula su SHA-256, la carpeta queda en solo lectura "
        "y todo se registra en la cadena de custodia. Adquisición lógica: sin root no hay "
        "acceso a /data/data ni a datos borrados."
    )

    def __init__(self, controller: AppController) -> None:
        super().__init__(controller)
        grupo = QGroupBox("Modalidad")
        form = QFormLayout(grupo)
        self.modos = QButtonGroup(self)
        for i, (clave, texto) in enumerate(MODOS.items()):
            boton = QRadioButton(texto)
            boton.setProperty("modo", clave)
            boton.setChecked(i == 0)
            self.modos.addButton(boton, i)
            form.addRow(boton)
        self.serial = QLineEdit()
        self.serial.setPlaceholderText("Serie ADB (vacío = único dispositivo conectado)")
        controller.device_changed.connect(lambda s: self.serial.setText(s) if s else None)
        form.addRow("Dispositivo", self.serial)
        fila = QHBoxLayout()
        self.ruta = QLineEdit()
        self.ruta.setPlaceholderText("Carpeta o ZIP a importar")
        examinar = QPushButton("Examinar…")
        examinar.clicked.connect(self._examinar)
        fila.addWidget(self.ruta, 1)
        fila.addWidget(examinar)
        form.addRow("Origen", fila)
        self.sms_backup = QCheckBox("AndroidQF: backup de SMS (requiere confirmar en el teléfono)")
        form.addRow(self.sms_backup)
        self.layout_.addWidget(grupo)

        botones = QHBoxLayout()
        self.btn_iniciar = QPushButton("Iniciar")
        self.btn_iniciar.setObjectName("Primary")
        self.btn_iniciar.clicked.connect(self.iniciar)
        self.btn_cancelar = QPushButton("Cancelar")
        self.btn_cancelar.setObjectName("Danger")
        self.btn_cancelar.setEnabled(False)
        self.btn_cancelar.clicked.connect(self.cancelar)
        self.progreso = QProgressBar()
        self.progreso.setFormat("%v/%m")
        botones.addWidget(self.btn_iniciar)
        botones.addWidget(self.btn_cancelar)
        botones.addWidget(self.progreso, 1)
        self.layout_.addLayout(botones)
        self.log = QPlainTextEdit()
        self.log.setObjectName("Log")
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        self.layout_.addWidget(self.log, 1)
        self.tarea: Task | None = None

    @property
    def modo(self) -> str:
        boton = self.modos.checkedButton()
        return str(boton.property("modo")) if boton else "adb"

    def refresh(self) -> None:
        if self.require_case_banner():
            self.banner.hide()
        self.btn_iniciar.setEnabled(self.controller.session is not None and self.tarea is None)

    def _examinar(self) -> None:
        carpeta = QFileDialog.getExistingDirectory(self, "Extracción a importar")
        if carpeta:
            self.ruta.setText(carpeta)

    def iniciar(self) -> None:
        if self.controller.session is None:
            self.controller.error.emit("Abra o cree un caso antes de adquirir", "")
            return
        modo, serial, ruta = self.modo, self.serial.text().strip() or None, self.ruta.text()
        sms = self.sms_backup.isChecked()
        actor = self.controller.investigator
        if modo == "import" and not ruta:
            self.controller.error.emit("Indique la carpeta o ZIP a importar", "")
            return

        def trabajo(s: CaseSession, ctx: TaskContext) -> Any:
            try:
                return _adquirir(s, ctx, modo, serial, ruta, sms, actor)
            except TaskCancelledError:
                s.record(
                    actor,
                    CustodyAction.ACQUISITION_LIMITATION,
                    None,
                    {"mode": modo, "limitation": "adquisición cancelada por el usuario"},
                )
                raise

        self.log.clear()
        self.log.appendPlainText(f"Iniciando: {MODOS[modo]}")
        self.progreso.setRange(0, 0)
        self.tarea = self.controller.run_case_task(f"Adquisición ({modo})", trabajo, self._hecho)
        self.tarea.signals.progress.connect(self._progreso)
        self.tarea.signals.log.connect(self.log.appendPlainText)
        self.tarea.signals.failed.connect(lambda m, _t: self.log.appendPlainText(f"ERROR: {m}"))
        self.tarea.signals.cancelled.connect(lambda: self.log.appendPlainText("Cancelada."))
        self.tarea.signals.done.connect(self._fin)
        self.btn_iniciar.setEnabled(False)
        self.btn_cancelar.setEnabled(True)

    def cancelar(self) -> None:
        if self.tarea:
            self.tarea.context.cancel()
            self.log.appendPlainText("Cancelación solicitada: se detendrá tras el paso actual…")

    def _progreso(self, actual: int, total: int, texto: str) -> None:
        self.progreso.setRange(0, max(total, 1))
        self.progreso.setValue(actual)
        self.log.appendPlainText(f"[{actual}/{total}] {texto}")

    def _hecho(self, resumen: dict[str, Any]) -> None:
        for clave, valor in resumen.items():
            self.log.appendPlainText(f"{clave}: {valor}")
        self.banner.show_message(
            f"Evidencia registrada {resumen.get('evidence_id', '')}: integridad "
            f"{resumen.get('integrity')}",
            "ok" if resumen.get("integrity") == "OK" else "error",
        )

    def _fin(self) -> None:
        self.tarea = None
        self.progreso.setRange(0, 1)
        self.progreso.setValue(1)
        self.btn_cancelar.setEnabled(False)
        self.btn_iniciar.setEnabled(self.controller.session is not None)


def _adquirir(
    s: CaseSession,
    ctx: TaskContext,
    modo: str,
    serial: str | None,
    ruta: str,
    sms: bool,
    actor: str,
) -> dict[str, Any]:
    if modo == "import":
        from afa.acquisition.importer import import_extraction

        ctx.progress(0, 1, "Copiando y verificando hashes…")
        res = import_extraction(s, Path(ruta), actor)
        ev = res.evidence
        extra: dict[str, Any] = {"kind": res.kind.value, "warnings": res.warnings}
    else:
        cliente = adb_client()
        disp = cliente.require_device(serial)
        if modo == "adb":
            from afa.acquisition.adb_acquisition import acquire_logical

            res_adb = acquire_logical(s, cliente, disp.serial, actor, ctx.progress)
            ev = res_adb.evidence
            extra = {"limitations": [p.limitation for p in res_adb.steps if p.limitation]}
        else:
            from afa.acquisition.androidqf_acquisition import acquire_androidqf

            binario = find_tool(Tool.ANDROIDQF)
            if binario is None:
                raise AFAError("No se encontró AndroidQF (configure AFA_ANDROIDQF_PATH)")
            aqf = AndroidQF(Path(binario), adb_path=Path(cliente.runner.adb_path))  # type: ignore[attr-defined]
            res_aqf = acquire_androidqf(
                s, aqf, disp.serial, actor, cliente, list(DEFAULT_MODULES), sms, ctx.progress
            )
            ev = res_aqf.evidence
            extra = {"modules": res_aqf.modules, "encrypted": list(res_aqf.encrypted)}
    verificacion = s.verify_evidence(ev.evidence_id, actor)
    return {
        "evidence_id": ev.evidence_id,
        "files": ev.file_count,
        "sha256": ev.sha256,
        "integrity": "OK" if verificacion.ok else "FAILED",
        **extra,
    }
