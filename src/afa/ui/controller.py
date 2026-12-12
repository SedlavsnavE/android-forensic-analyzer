"""Controlador de la interfaz: caso activo, datos cargados y tareas.

La interfaz solo consume servicios de ``afa.core`` (y los modelos de ``afa.analysis``):
toda la lógica forense vive en el motor. Las tareas en segundo plano abren su propia
conexión al caso (SQLite no comparte conexiones entre hilos).
"""

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from afa.analysis.dataset import CaseDataset
from afa.core.analysis_service import latest_analysis_id, load_analysis_summary, load_dataset
from afa.core.case_service import CaseService, CaseSession
from afa.core.errors import AFAError
from afa.core.models import Case, EvidenceType
from afa.ui.tasks import Task, TaskContext, TaskManager

log = logging.getLogger(__name__)


class AppController(QObject):
    case_changed = Signal()
    data_changed = Signal()
    integrity_changed = Signal(bool, str)  # ok, texto
    device_changed = Signal(str)
    message = Signal(str)
    error = Signal(str, str)  # mensaje, detalle

    def __init__(
        self,
        cases_root: Path | None = None,
        investigator: str = "Investigador",
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.service = CaseService(cases_root)
        self.investigator = investigator
        self.session: CaseSession | None = None
        self.tasks = TaskManager(self)
        self._dataset: CaseDataset | None = None
        self._dataset_cargado = False
        self._analysis: dict[str, Any] | None = None
        self.integrity_ok: bool | None = None

    # --- caso activo -----------------------------------------------------------------
    @property
    def case(self) -> Case | None:
        return self.session.case if self.session else None

    @property
    def case_dir(self) -> Path | None:
        return self.session.case_dir if self.session else None

    def require_session(self) -> CaseSession:
        if self.session is None:
            raise AFAError("No hay ningún caso abierto")
        return self.session

    def create_case(self, **datos: Any) -> None:
        datos["evidence_type"] = EvidenceType(datos["evidence_type"])
        self._activar(self.service.create_case(**datos))
        self.message.emit(f"Caso creado: {self.case_dir.name if self.case_dir else ''}")

    def open_case(self, carpeta: Path) -> None:
        self._activar(self.service.open_case(carpeta, self.investigator))
        self.message.emit(f"Caso abierto: {carpeta.name}")

    def close_case(self) -> None:
        if self.session:
            self.session.close()
        self.session = None
        self._invalidar()
        self.integrity_ok = None
        self.case_changed.emit()

    def _activar(self, sesion: CaseSession) -> None:
        if self.session:
            self.session.close()
        self.session = sesion
        self._invalidar()
        self._estado_integridad()
        self.case_changed.emit()

    def _invalidar(self) -> None:
        self._dataset, self._dataset_cargado, self._analysis = None, False, None

    def reload(self) -> None:
        """Vuelve a leer el caso tras una tarea que lo modificó."""
        self._invalidar()
        self._estado_integridad()
        self.data_changed.emit()

    # --- datos -----------------------------------------------------------------------
    def dataset(self) -> CaseDataset | None:
        """Registros normalizados con su fuente, o ``None`` si aún no se parseó."""
        if self.session is None:
            return None
        if not self._dataset_cargado:
            try:
                self._dataset, _ = load_dataset(self.session)
            except AFAError:
                self._dataset = None
            self._dataset_cargado = True
        return self._dataset

    def analysis(self) -> dict[str, Any] | None:
        if self.session is None:
            return None
        if self._analysis is None and latest_analysis_id(self.session) is not None:
            self._analysis = load_analysis_summary(self.session)
        return self._analysis

    def _estado_integridad(self) -> None:
        """Estado según la última verificación registrada de cada evidencia."""
        if self.session is None:
            return
        evidencias = self.session.list_evidence()
        if not evidencias:
            self.integrity_ok = None
            self.integrity_changed.emit(True, "sin evidencias")
            return
        fallidas, sin_verificar = [], []
        for ev in evidencias:
            historial = self.session.integrity_history(ev.evidence_id)
            if not historial:
                sin_verificar.append(ev.evidence_id)
            elif historial[-1]["result"] != "OK":
                fallidas.append(ev.evidence_id)
        self.integrity_ok = not fallidas
        if fallidas:
            texto = f"INTEGRIDAD FALLIDA en {len(fallidas)} evidencia(s)"
        elif sin_verificar:
            texto = f"{len(sin_verificar)} evidencia(s) sin verificar"
        else:
            texto = f"Integridad OK ({len(evidencias)} evidencias)"
        self.integrity_changed.emit(not fallidas, texto)

    # --- tareas ----------------------------------------------------------------------
    def run_case_task(
        self,
        nombre: str,
        fn: Callable[[CaseSession, TaskContext], Any],
        on_done: Callable[[Any], None] | None = None,
        reload: bool = True,
    ) -> Task:
        """Ejecuta ``fn`` en segundo plano con una sesión propia del caso activo."""
        carpeta = self.require_session().case_dir

        def trabajo(ctx: TaskContext) -> Any:
            with self.service.open_case(carpeta, self.investigator, record_open=False) as s:
                return fn(s, ctx)

        def terminado(resultado: Any) -> None:
            if reload:
                self.reload()
            if on_done:
                on_done(resultado)

        return self.run_task(nombre, trabajo, terminado)

    def run_task(
        self,
        nombre: str,
        fn: Callable[[TaskContext], Any],
        on_done: Callable[[Any], None] | None = None,
    ) -> Task:
        def fallo(mensaje: str, traza: str) -> None:
            log.error("Tarea %s fallida: %s", nombre, mensaje)
            self.error.emit(f"{nombre}: {mensaje}", traza)

        tarea = self.tasks.start(nombre, fn, on_done, fallo)
        tarea.signals.cancelled.connect(lambda: self.message.emit(f"{nombre}: cancelada"))
        return tarea

    def shutdown(self) -> None:
        for tarea in list(self.tasks.active):
            tarea.context.cancel()
        self.tasks.wait(10000)
        if self.session:
            self.session.close()
            self.session = None
