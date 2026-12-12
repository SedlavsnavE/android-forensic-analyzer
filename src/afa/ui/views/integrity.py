"""Integridad (verificación de evidencias) y cadena de custodia."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton

from afa.core.case_service import CaseSession
from afa.core.models import ChainVerification, CustodyEvent, VerificationReport, VerificationStatus
from afa.ui.controller import AppController
from afa.ui.models import Column
from afa.ui.tasks import TaskContext
from afa.ui.theme import COLORS
from afa.ui.widgets import BaseView, TablePanel

COLOR_ESTADO = {
    VerificationStatus.OK: COLORS["ok"],
    VerificationStatus.MODIFIED: COLORS["error"],
    VerificationStatus.MISSING: COLORS["error"],
    VerificationStatus.UNEXPECTED: COLORS["warn"],
}


@dataclass(frozen=True)
class FileRow:
    evidence: str
    path: str
    status: VerificationStatus
    expected: str | None
    actual: str | None


def _por_estado(s: VerificationStatus) -> Callable[[Any], bool]:
    return lambda r: bool(r.status is s)


class IntegrityView(BaseView):
    title = "Integridad"
    subtitle = (
        "Recalcula el SHA-256 de cada archivo y lo compara con el manifiesto sellado. "
        "El parseo y el análisis también verifican antes de leer."
    )

    def __init__(self, controller: AppController) -> None:
        super().__init__(controller)
        barra = QHBoxLayout()
        self.btn = QPushButton("Verificar ahora")
        self.btn.setObjectName("Primary")
        self.btn.clicked.connect(self.verificar)
        self.resumen = QLabel()
        barra.addWidget(self.btn)
        barra.addWidget(self.resumen, 1)
        self.layout_.addLayout(barra)
        estados = {s.value: _por_estado(s) for s in VerificationStatus}
        self.panel = TablePanel(
            [
                Column("Evidencia", lambda r: r.evidence),
                Column("Archivo", lambda r: r.path),
                Column("Estado", lambda r: r.status.value, color=lambda r: COLOR_ESTADO[r.status]),
                Column("SHA-256 esperado", lambda r: r.expected),
                Column("SHA-256 actual", lambda r: r.actual),
            ],
            estados,
            "Buscar archivo…",
        )
        self.layout_.addWidget(self.panel, 1)
        self.layout_.addWidget(QLabel("Historial de verificaciones"))
        self.historial = TablePanel(
            [
                Column("Evidencia", lambda h: h["evidence_id"][:8]),
                Column("Fecha (UTC)", lambda h: h["verified_utc"]),
                Column("Perito", lambda h: h["actor"]),
                Column(
                    "Resultado",
                    lambda h: h["result"],
                    color=lambda h: COLORS["ok"] if h["result"] == "OK" else COLORS["error"],
                ),
                Column("Resumen", lambda h: h["summary"]),
            ],
            placeholder="Filtrar historial…",
        )
        self.historial.setMaximumHeight(200)
        self.layout_.addWidget(self.historial)

    def refresh(self) -> None:
        self.btn.setEnabled(self.controller.session is not None)
        if not self.require_case_banner():
            self.historial.set_rows([])
            return
        sesion = self.controller.require_session()
        filas: list[dict[str, Any]] = []
        for ev in sesion.list_evidence():
            for h in sesion.integrity_history(ev.evidence_id):
                filas.append({**h, "evidence_id": ev.evidence_id})
        filas.sort(key=lambda h: str(h["verified_utc"]), reverse=True)
        self.historial.set_rows(filas)
        if self.controller.integrity_ok is False:
            self.banner.show_message(
                "La última verificación registrada NO es correcta: revise los archivos marcados.",
                "error",
            )

    def verificar(self) -> None:
        actor = self.controller.investigator

        def trabajo(s: CaseSession, ctx: TaskContext) -> list[VerificationReport]:
            return s.verify_all_evidence(actor)

        self.btn.setEnabled(False)
        tarea = self.controller.run_case_task("Verificar integridad", trabajo, self._resultado)
        tarea.signals.done.connect(lambda: self.btn.setEnabled(True))

    def _resultado(self, reportes: list[VerificationReport]) -> None:
        filas = [
            FileRow(r.evidence_id[:8], f.path, f.status, f.expected_sha256, f.actual_sha256)
            for r in reportes
            for f in r.files
        ]
        self.panel.set_rows(filas)
        malos = [r for r in reportes if not r.ok]
        self.resumen.setText(
            f"{len(reportes)} evidencias · {len(filas)} archivos · "
            + " · ".join(
                f"{s.value}: {sum(1 for f in filas if f.status is s)}" for s in VerificationStatus
            )
        )
        if malos:
            self.banner.show_message(
                f"INTEGRIDAD FALLIDA en {len(malos)} evidencia(s). No use sus resultados.",
                "error",
            )
        elif reportes:
            self.banner.show_message("Todas las evidencias coinciden con su manifiesto.", "ok")


class CustodyView(BaseView):
    title = "Cadena de custodia"
    subtitle = (
        "Registro append-only de todas las operaciones. Cada evento incluye el hash del "
        "anterior: cualquier alteración rompe la cadena."
    )

    def __init__(self, controller: AppController) -> None:
        super().__init__(controller)
        barra = QHBoxLayout()
        self.btn = QPushButton("Verificar cadena")
        self.btn.setObjectName("Primary")
        self.btn.clicked.connect(self.verificar)
        barra.addWidget(self.btn)
        barra.addStretch(1)
        self.layout_.addLayout(barra)
        self.panel = TablePanel(
            [
                Column("#", lambda e: e.seq),
                Column("Fecha (UTC)", lambda e: e.timestamp_utc),
                Column("Perito", lambda e: e.actor),
                Column("Acción", lambda e: e.action.value),
                Column("Evidencia", lambda e: (e.evidence_id or "")[:8]),
                Column(
                    "Detalles",
                    lambda e: json.dumps(e.details, ensure_ascii=False, default=str)[:300],
                ),
                Column("Hash", lambda e: e.entry_hash),
            ],
            placeholder="Buscar acción, perito o detalle…",
        )
        self.layout_.addWidget(self.panel, 1)

    def refresh(self) -> None:
        self.btn.setEnabled(self.controller.session is not None)
        eventos: list[CustodyEvent] = []
        if self.require_case_banner():
            eventos = self.controller.require_session().custody_events()
        self.panel.set_rows(eventos)

    def verificar(self) -> None:
        actor = self.controller.investigator

        def trabajo(s: CaseSession, ctx: TaskContext) -> ChainVerification:
            return s.verify_custody(actor)

        self.controller.run_case_task("Verificar custodia", trabajo, self._resultado)

    def _resultado(self, r: ChainVerification) -> None:
        if r.valid:
            self.banner.show_message(f"Cadena íntegra: {r.event_count} eventos verificados.", "ok")
        else:
            self.banner.show_message(
                f"CADENA ROTA en el evento {r.first_invalid_seq}: {r.reason}", "error"
            )
