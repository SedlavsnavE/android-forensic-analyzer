"""Dashboard: KPIs del caso y gráficos (llamadas, actividad, apps, hallazgos)."""

from PySide6.QtWidgets import QGridLayout, QHBoxLayout

from afa.analysis.findings import Severity
from afa.ui.controller import AppController
from afa.ui.theme import SEVERITY_COLORS, SEVERITY_LABELS
from afa.ui.widgets import BaseView, ChartBox, KpiCard

TIPOS_LLAMADA = {
    "INCOMING": "Entrantes",
    "OUTGOING": "Salientes",
    "MISSED": "Perdidas",
    "REJECTED": "Rechazadas",
    "BLOCKED": "Bloqueadas",
    "VOICEMAIL": "Buzón",
    "ANSWERED_EXTERNALLY": "Otro disp.",
    "UNKNOWN": "Desconocido",
}
ORIGENES = {
    "play_store": "Play Store",
    "other_installer": "Otro instalador",
    "unknown_installer": "Sin instalador",
    "system": "Sistema",
}


class DashboardView(BaseView):
    title = "Dashboard"
    subtitle = "Resumen del caso activo. Los datos proceden del último parseo y análisis."

    def __init__(self, controller: AppController) -> None:
        super().__init__(controller)
        self.cards = {
            k: KpiCard(t)
            for k, t in (
                ("contacts", "Contactos"),
                ("sms", "SMS"),
                ("calls", "Llamadas"),
                ("apps", "Aplicaciones"),
                ("findings", "Hallazgos"),
                ("high", "Severidad alta/media"),
            )
        }
        fila = QHBoxLayout()
        for c in self.cards.values():
            fila.addWidget(c)
        self.layout_.addLayout(fila)
        self.ch_llamadas = ChartBox("Llamadas por tipo")
        self.ch_horas = ChartBox("Actividad por hora (hora del dispositivo)")
        self.ch_apps = ChartBox("Aplicaciones por origen")
        self.ch_hallazgos = ChartBox("Hallazgos por severidad")
        rejilla = QGridLayout()
        rejilla.addWidget(self.ch_llamadas, 0, 0)
        rejilla.addWidget(self.ch_horas, 0, 1)
        rejilla.addWidget(self.ch_apps, 1, 0)
        rejilla.addWidget(self.ch_hallazgos, 1, 1)
        self.layout_.addLayout(rejilla, 1)

    def refresh(self) -> None:
        if not self.require_case_banner():
            for c in self.cards.values():
                c.set_value(None)
            for ch in (self.ch_llamadas, self.ch_horas, self.ch_apps, self.ch_hallazgos):
                ch.empty("sin caso")
            return
        if self.controller.integrity_ok is False:
            self.banner.show_message(
                "Atención: la última verificación de integridad NO es correcta. Los resultados "
                "no deben usarse hasta revisar la evidencia en «Integridad».",
                "error",
            )
        analisis = self.controller.analysis()
        if analisis is None:
            if self.controller.integrity_ok is not False:
                self.banner.show_message(
                    "El caso aún no tiene análisis: ejecútelo desde «Análisis».", "warn"
                )
            for c in self.cards.values():
                c.set_value(None)
            for ch in (self.ch_llamadas, self.ch_horas, self.ch_apps, self.ch_hallazgos):
                ch.empty("sin análisis")
            return
        st, resumen = analisis["statistics"], analisis["summary"]
        totales = st["totals"]
        for k in ("contacts", "sms", "calls", "apps"):
            self.cards[k].set_value(totales.get(k, 0))
        sev = resumen["by_severity"]
        self.cards["findings"].set_value(resumen["findings"])
        graves = sev.get("alto", 0) + sev.get("medio", 0)
        self.cards["high"].set_value(graves, SEVERITY_COLORS[Severity.HIGH] if graves else None)

        tipos = st["calls_by_type"]
        if tipos:
            self.ch_llamadas.bars(
                [TIPOS_LLAMADA.get(k, k) for k in tipos], {"Llamadas": list(tipos.values())}
            )
        else:
            self.ch_llamadas.empty()
        horas = st["activity_by_hour"]
        self.ch_horas.bars(
            [f"{h:02d}" for h in range(24)],
            {"Llamadas": horas["calls"], "SMS": horas["sms"]},
        )
        self.ch_apps.pie({ORIGENES[k]: v for k, v in st["apps_by_origin"].items()})
        orden = [Severity.HIGH, Severity.MEDIUM, Severity.LOW, Severity.INFO]
        self.ch_hallazgos.pie(
            {SEVERITY_LABELS[s]: sev.get(s.value, 0) for s in orden},
            [SEVERITY_COLORS[s] for s in orden],
        )
        if st.get("timezone_assumed"):
            self.banner.show_message(
                "Zona horaria del dispositivo desconocida: las horas se muestran en UTC "
                "(inferencia).",
                "warn",
            )
        elif self.controller.integrity_ok is not False:
            self.banner.show_message(
                f"Zona horaria del dispositivo: {st['timezone']}. "
                f"Cruces de números = inferencia (últimos dígitos).",
                "ok",
            )
