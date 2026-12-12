"""Hallazgos: lista por severidad y certeza con detalle y evidencia de soporte."""

import html
import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QSplitter, QTextBrowser, QWidget

from afa.analysis.findings import Finding, Severity
from afa.core.analysis_service import latest_analysis_id, load_findings
from afa.core.models import Certainty
from afa.ui.controller import AppController
from afa.ui.models import Column
from afa.ui.theme import (
    CERTAINTY_COLORS,
    CERTAINTY_LABELS,
    COLORS,
    SEVERITY_COLORS,
    SEVERITY_LABELS,
)
from afa.ui.widgets import BaseView, TablePanel, certainty_column


def detail_html(h: Finding) -> str:
    """Ficha del hallazgo: descripción, fundamento, detalles y evidencias de soporte."""
    sev, cert = SEVERITY_COLORS[h.severity], CERTAINTY_COLORS[h.certainty]
    e = html.escape
    partes = [
        f"<h3 style='margin:0'>{e(h.title)}</h3>",
        f"<p><span style='color:{sev}'>■ Severidad {SEVERITY_LABELS[h.severity]}</span>"
        f" &nbsp; <span style='color:{cert}'>● {CERTAINTY_LABELS[h.certainty]}</span>"
        f" &nbsp; <span style='color:{COLORS['muted']}'>regla {e(h.rule_id)} · id "
        f"{e(h.finding_id)}</span></p>",
        f"<p>{e(h.description)}</p>",
        f"<p style='color:{COLORS['muted']}'><i>{e(h.rationale)}</i></p>",
    ]
    if h.details:
        partes.append(
            "<p><b>Detalles</b></p><pre>"
            + e(json.dumps(h.details, indent=2, ensure_ascii=False, default=str))
            + "</pre>"
        )
    partes.append(f"<p><b>Evidencia de soporte</b> ({h.support_total} referencias")
    if h.support_total > len(h.support):
        partes.append(f", se muestran {len(h.support)}")
    partes.append(")</p>")
    if not h.support:
        partes.append(
            "<p>Sin archivo de soporte: el hallazgo se deduce del tipo de adquisición.</p>"
        )
    else:
        filas = "".join(
            f"<tr><td>{e(s.record_ref or '')}</td><td>{e(str(s.timestamp_utc or ''))}</td>"
            f"<td>{e(s.note or '')}</td><td>{e(s.source_path)}</td>"
            f"<td><code>{e(s.sha256)}</code></td></tr>"
            for s in h.support
        )
        partes.append(
            "<table cellspacing='0' cellpadding='3' border='1' "
            f"style='border-color:{COLORS['border']}'><tr><th>Registro</th><th>Fecha UTC</th>"
            f"<th>Nota</th><th>Archivo</th><th>SHA-256</th></tr>{filas}</table>"
        )
    return "".join(partes)


class FindingsView(BaseView):
    title = "Hallazgos"
    subtitle = (
        "Patrones detectados por reglas declarativas. Hecho = leído en la evidencia; "
        "Inferencia = deducido; Sospecha = requiere valoración del perito."
    )

    def __init__(self, controller: AppController) -> None:
        super().__init__(controller)
        filtros = QHBoxLayout()
        self.f_sev = QComboBox()
        self.f_sev.addItem("Todas las severidades", None)
        for s in (Severity.HIGH, Severity.MEDIUM, Severity.LOW, Severity.INFO):
            self.f_sev.addItem(SEVERITY_LABELS[s], s)
        self.f_cert = QComboBox()
        self.f_cert.addItem("Todas las certezas", None)
        for c in Certainty:
            self.f_cert.addItem(CERTAINTY_LABELS[c], c)
        for combo in (self.f_sev, self.f_cert):
            combo.currentIndexChanged.connect(self._filtrar)
            filtros.addWidget(combo)
        self.resumen = QLabel()
        self.resumen.setObjectName("Muted")
        filtros.addWidget(self.resumen, 1)
        self.layout_.addLayout(filtros)

        self.panel = TablePanel(
            [
                Column(
                    "Severidad",
                    lambda h: SEVERITY_LABELS[h.severity],
                    color=lambda h: SEVERITY_COLORS[h.severity],
                ),
                certainty_column(lambda h: h.certainty),
                Column("Hallazgo", lambda h: h.title),
                Column("Sujeto", lambda h: h.subject),
                Column("Descripción", lambda h: h.description),
                Column("Soporte", lambda h: h.support_total),
            ],
            placeholder="Buscar hallazgo…",
        )
        self.detalle = QTextBrowser()
        self.detalle.setOpenLinks(False)
        divisor = QSplitter(Qt.Orientation.Vertical)
        contenedor = QWidget()
        lay = QHBoxLayout(contenedor)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.panel)
        divisor.addWidget(contenedor)
        divisor.addWidget(self.detalle)
        divisor.setSizes([380, 300])
        self.layout_.addWidget(divisor, 1)
        self.panel.table.selectionModel().selectionChanged.connect(self._detalle)

    def refresh(self) -> None:
        hallazgos: list[Finding] = []
        if self.require_case_banner():
            sesion = self.controller.require_session()
            if latest_analysis_id(sesion) is None:
                self.banner.show_message("Ejecute el análisis para generar hallazgos.", "info")
            else:
                hallazgos = load_findings(sesion)
        self.panel.set_rows(hallazgos)
        conteo = {s: sum(1 for h in hallazgos if h.severity is s) for s in Severity}
        self.resumen.setText(
            "  ".join(
                f"<span style='color:{SEVERITY_COLORS[s]}'>{SEVERITY_LABELS[s]}: {n}</span>"
                for s, n in conteo.items()
            )
        )
        self._filtrar()
        self.detalle.clear()

    def _filtrar(self) -> None:
        sev, cert = self.f_sev.currentData(), self.f_cert.currentData()
        self.panel.set_extra_filter(
            lambda h: (sev is None or h.severity == sev) and (cert is None or h.certainty == cert)
        )

    def _detalle(self) -> None:
        h = self.panel.selected()
        if h is not None:
            self.detalle.setHtml(detail_html(h))
