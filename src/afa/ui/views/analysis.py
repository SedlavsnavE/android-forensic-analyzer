"""Análisis: ejecutar parseo y análisis en segundo plano; estadísticas y cruces."""

from typing import Any

from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from afa.core.case_service import CaseSession
from afa.core.models import Certainty
from afa.ui.controller import AppController
from afa.ui.models import Column
from afa.ui.tasks import TaskContext
from afa.ui.theme import CERTAINTY_COLORS, CERTAINTY_LABELS
from afa.ui.widgets import BaseView, TablePanel

DIAS = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")
NOMBRES = {
    "SENT": "enviados",
    "RECEIVED": "recibidos",
    "DRAFT": "borradores",
    "OUTBOX": "salientes",
    "FAILED": "fallidos",
    "QUEUED": "en cola",
    "INCOMING": "entrantes",
    "OUTGOING": "salientes",
    "MISSED": "perdidas",
    "REJECTED": "rechazadas",
    "BLOCKED": "bloqueadas",
    "VOICEMAIL": "buzón",
    "ANSWERED_EXTERNALLY": "otro dispositivo",
    "UNKNOWN": "desconocido",
    "play_store": "Play Store",
    "other_installer": "otro instalador",
    "unknown_installer": "sin instalador",
    "system": "sistema",
}


def desglose(datos: dict[str, int]) -> str:
    """``{"SENT": 3}`` → ``"enviados 3"`` (desglose legible)."""
    return " · ".join(f"{NOMBRES.get(k, k)} {v}" for k, v in datos.items())


def parse_all(s: CaseSession, ctx: TaskContext, actor: str) -> dict[str, Any]:
    from afa.core.parse_service import parse_evidence

    evidencias = s.list_evidence()
    salida: dict[str, Any] = {}
    for i, ev in enumerate(evidencias, start=1):
        ctx.progress(i - 1, len(evidencias), f"Parseando {ev.label}")
        r = parse_evidence(s, ev.evidence_id, actor)
        salida[ev.evidence_id] = {"counts": r.counts, "errors": r.errors, "warnings": r.warnings}
    ctx.progress(len(evidencias), len(evidencias), "Parseo terminado")
    return salida


def analyze_case(s: CaseSession, ctx: TaskContext, actor: str) -> dict[str, Any]:
    from afa.core.analysis_service import run_analysis

    ctx.progress(0, 1, "Verificando integridad y analizando")
    r = run_analysis(s, actor)
    ctx.progress(1, 1, "Análisis terminado")
    return {"analysis_id": r.analysis_id, "by_severity": r.result.by_severity()}


class AnalysisView(BaseView):
    title = "Análisis"
    subtitle = (
        "El parseo y el análisis verifican antes la integridad de las evidencias y se bloquean "
        "si no es correcta. Cada ejecución queda en la cadena de custodia."
    )

    def __init__(self, controller: AppController) -> None:
        super().__init__(controller)
        barra = QHBoxLayout()
        self.btn_parse = QPushButton("1. Parsear evidencias")
        self.btn_parse.clicked.connect(lambda: self._lanzar("Parseo", parse_all))
        self.btn_analizar = QPushButton("2. Ejecutar análisis")
        self.btn_analizar.clicked.connect(lambda: self._lanzar("Análisis", analyze_case))
        self.btn_todo = QPushButton("Parsear y analizar")
        self.btn_todo.setObjectName("Primary")
        self.btn_todo.clicked.connect(self._todo)
        self.progreso = QProgressBar()
        for w in (self.btn_parse, self.btn_analizar, self.btn_todo):
            barra.addWidget(w)
        barra.addWidget(self.progreso, 1)
        self.layout_.addLayout(barra)

        cuerpo = QHBoxLayout()
        izquierda = QVBoxLayout()
        self.g_totales = QGroupBox("Totales y llamadas")
        self.f_totales = QFormLayout(self.g_totales)
        izquierda.addWidget(self.g_totales)
        cert = Certainty.INFERENCE
        self.g_cruces = QGroupBox(f"Cruces ({CERTAINTY_LABELS[cert]}: últimos dígitos)")
        self.g_cruces.setStyleSheet(f"QGroupBox::title {{ color: {CERTAINTY_COLORS[cert]}; }}")
        self.f_cruces = QFormLayout(self.g_cruces)
        izquierda.addWidget(self.g_cruces)
        izquierda.addStretch(1)
        cuerpo.addLayout(izquierda, 2)

        derecha = QVBoxLayout()
        columnas = [
            Column("Contacto / número", lambda t: t["label"]),
            Column("En contactos", lambda t: "sí" if t["in_contacts"] else "no (inferencia)"),
            Column("Total", lambda t: t["count"]),
        ]
        self.top_llamadas = TablePanel(columnas, placeholder="Filtrar…")
        self.top_sms = TablePanel(columnas, placeholder="Filtrar…")
        derecha.addWidget(QLabel("Más llamadas"))
        derecha.addWidget(self.top_llamadas, 1)
        derecha.addWidget(QLabel("Más SMS"))
        derecha.addWidget(self.top_sms, 1)
        cuerpo.addLayout(derecha, 3)
        self.layout_.addLayout(cuerpo, 1)

    def _botones(self, activos: bool) -> None:
        for b in (self.btn_parse, self.btn_analizar, self.btn_todo):
            b.setEnabled(activos and self.controller.session is not None)

    def _lanzar(self, nombre: str, fn: Any, despues: Any = None) -> None:
        self._botones(False)
        actor = self.controller.investigator
        tarea = self.controller.run_case_task(nombre, lambda s, ctx: fn(s, ctx, actor), despues)
        tarea.signals.progress.connect(self._progreso)
        tarea.signals.done.connect(lambda: self._botones(True))

    def _todo(self) -> None:
        self._lanzar("Parseo", parse_all, lambda _r: self._lanzar("Análisis", analyze_case))

    def _progreso(self, actual: int, total: int, texto: str) -> None:
        self.progreso.setRange(0, max(total, 1))
        self.progreso.setValue(actual)
        self.progreso.setFormat(texto)

    @staticmethod
    def _rellenar(form: QFormLayout, filas: list[tuple[str, Any]]) -> None:
        while form.rowCount():
            form.removeRow(0)
        for etiqueta, valor in filas:
            form.addRow(etiqueta, QLabel(str(valor)))

    def refresh(self) -> None:
        self._botones(not self.controller.tasks.active)
        if not self.require_case_banner():
            return
        analisis = self.controller.analysis()
        if analisis is None:
            datos = self.controller.dataset()
            self.banner.show_message(
                "Hay datos parseados; falta ejecutar el análisis."
                if datos
                else "Ejecute primero el parseo de las evidencias.",
                "warn",
            )
            self._rellenar(self.f_totales, [])
            self._rellenar(self.f_cruces, [])
            self.top_llamadas.set_rows([])
            self.top_sms.set_rows([])
            return
        st, res = analisis["statistics"], analisis["summary"]
        t = st["totals"]
        media = st["call_duration_mean_seconds"]
        dias = st["activity_by_weekday"]
        dia_max = max(range(7), key=lambda i: dias["calls"][i] + dias["sms"][i])
        self._rellenar(
            self.f_totales,
            [
                ("Contactos / números", f"{t['contacts']} / {t['contact_numbers']}"),
                ("SMS", f"{t['sms']}  ({desglose(st['sms_by_direction'])})"),
                ("Llamadas", f"{t['calls']}  ({desglose(st['calls_by_type'])})"),
                ("Duración total", f"{st['call_duration_total_seconds'] // 60} min"),
                ("Duración media", f"{media:.0f} s" if media else "no disponible"),
                ("Día con más actividad", DIAS[dia_max]),
                ("Aplicaciones", f"{t['apps']}  ({desglose(st['apps_by_origin'])})"),
                ("Eventos sin fecha", st["events_without_timestamp"]),
                (
                    "Zona horaria",
                    st["timezone"] + (" (supuesta)" if st["timezone_assumed"] else ""),
                ),
                ("Línea temporal", f"{res['timeline_events']} eventos"),
            ],
        )
        c = st["crossref"]
        self._rellenar(
            self.f_cruces,
            [
                ("Números con actividad", c["numbers_with_activity"]),
                ("No guardados en contactos", c["unknown_numbers"]),
                ("Contactos sin actividad", c["contacts_without_activity"]),
                ("Remitentes de servicio", c["service_senders"]),
            ],
        )
        self.top_llamadas.set_rows(st["top_by_calls"])
        self.top_sms.set_rows(st["top_by_sms"])
        self.banner.show_message(
            f"Último análisis: {res['findings']} hallazgos. Referencia temporal: "
            f"{res.get('reference_time_utc') or 'no disponible'}.",
            "ok",
        )
