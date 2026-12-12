"""Línea temporal: tabla filtrable por tipo y rango y gráfico de densidad por día."""

from collections import Counter
from datetime import UTC, datetime

from PySide6.QtCore import QDateTime, QTimeZone
from PySide6.QtWidgets import QCheckBox, QDateTimeEdit, QHBoxLayout, QLabel, QPushButton

from afa.analysis.timeline import TimelineEvent, TimelineKind, filter_timeline
from afa.core.analysis_service import latest_analysis_id, load_timeline
from afa.ui.controller import AppController
from afa.ui.models import Column
from afa.ui.widgets import BaseView, ChartBox, TablePanel, certainty_column

TIPOS = {
    TimelineKind.CALL: "Llamadas",
    TimelineKind.SMS: "SMS",
    TimelineKind.APP_INSTALL: "Instalaciones",
    TimelineKind.APP_UPDATE: "Actualizaciones",
    TimelineKind.ACQUISITION: "Adquisiciones",
    TimelineKind.CUSTODY: "Custodia",
}


def _qdt(dt: datetime) -> QDateTime:
    return QDateTime.fromSecsSinceEpoch(int(dt.timestamp()))


def _py(q: QDateTime) -> datetime:
    return datetime.fromtimestamp(q.toSecsSinceEpoch(), tz=UTC)


class TimelineView(BaseView):
    title = "Línea temporal"
    subtitle = (
        "Eventos con fecha de todas las fuentes, en UTC. Los SMS aparecen sin texto; se "
        "consultan en la vista «SMS»."
    )

    def __init__(self, controller: AppController) -> None:
        super().__init__(controller)
        filtros = QHBoxLayout()
        self.checks: dict[TimelineKind, QCheckBox] = {}
        for tipo, texto in TIPOS.items():
            caja = QCheckBox(texto)
            caja.setChecked(tipo is not TimelineKind.CUSTODY)
            caja.toggled.connect(self._aplicar)
            self.checks[tipo] = caja
            filtros.addWidget(caja)
        filtros.addStretch(1)
        self.layout_.addLayout(filtros)
        rango = QHBoxLayout()
        self.usar_rango = QCheckBox("Rango (UTC)")
        self.usar_rango.toggled.connect(self._aplicar)
        self.desde = QDateTimeEdit()
        self.hasta = QDateTimeEdit()
        for w in (self.desde, self.hasta):
            w.setDisplayFormat("yyyy-MM-dd HH:mm")
            w.setCalendarPopup(True)
            w.setTimeZone(QTimeZone.utc())
            w.dateTimeChanged.connect(self._aplicar)
        reiniciar = QPushButton("Todo el periodo")
        reiniciar.clicked.connect(self._reiniciar_rango)
        rango.addWidget(self.usar_rango)
        rango.addWidget(QLabel("desde"))
        rango.addWidget(self.desde)
        rango.addWidget(QLabel("hasta"))
        rango.addWidget(self.hasta)
        rango.addWidget(reiniciar)
        rango.addStretch(1)
        self.layout_.addLayout(rango)
        self.grafico = ChartBox("Densidad de eventos por día", alto=190)
        self.layout_.addWidget(self.grafico)
        self.panel = TablePanel(
            [
                Column("Fecha (UTC)", lambda e: e.timestamp_utc),
                Column("Tipo", lambda e: TIPOS.get(e.kind, e.kind.value)),
                Column("Evento", lambda e: e.title),
                Column("Descripción", lambda e: e.description),
                certainty_column(lambda e: e.certainty),
                Column("Fuente", lambda e: (e.source_path or "").rsplit("/", 1)[-1]),
                Column("SHA-256", lambda e: e.source_sha256),
            ],
            placeholder="Buscar en la línea temporal…",
        )
        self.layout_.addWidget(self.panel, 1)
        self.eventos: list[TimelineEvent] = []

    def refresh(self) -> None:
        self.eventos = []
        if self.require_case_banner():
            sesion = self.controller.require_session()
            if latest_analysis_id(sesion) is None:
                self.banner.show_message("Ejecute el análisis para construir la línea temporal.")
            else:
                self.eventos = load_timeline(sesion)
        self._reiniciar_rango()
        self._aplicar()

    def _reiniciar_rango(self) -> None:
        if self.eventos:
            for w, dt in (
                (self.desde, self.eventos[0].timestamp_utc),
                (self.hasta, self.eventos[-1].timestamp_utc),
            ):
                w.blockSignals(True)
                w.setDateTime(_qdt(dt))
                w.blockSignals(False)
        self._aplicar()

    def filtered(self) -> list[TimelineEvent]:
        tipos = [t for t, c in self.checks.items() if c.isChecked()]
        if self.usar_rango.isChecked():
            return filter_timeline(
                self.eventos, tipos, _py(self.desde.dateTime()), _py(self.hasta.dateTime())
            )
        return filter_timeline(self.eventos, tipos)

    def _aplicar(self) -> None:
        eventos = self.filtered()
        self.panel.set_rows(eventos)
        if not eventos:
            self.grafico.empty()
            return
        por_dia = Counter(e.timestamp_utc.date() for e in eventos)
        dias = sorted(por_dia)
        if len(dias) > 120:  # agrupar por semana para que sea legible
            semanas: Counter[str] = Counter()
            for d in dias:
                semanas[f"{d.isocalendar()[0]}-S{d.isocalendar()[1]:02d}"] += por_dia[d]
            etiquetas = sorted(semanas)
            self.grafico.titulo = "Densidad de eventos por semana"
            self.grafico.bars(etiquetas, {"Eventos": [semanas[k] for k in etiquetas]})
        else:
            self.grafico.titulo = "Densidad de eventos por día"
            self.grafico.bars(
                [d.strftime("%m-%d") for d in dias], {"Eventos": [por_dia[d] for d in dias]}
            )
