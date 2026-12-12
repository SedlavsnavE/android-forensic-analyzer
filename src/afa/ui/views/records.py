"""Tablas de artefactos: contactos, SMS, llamadas y aplicaciones (con columna de fuente)."""

from collections.abc import Callable
from typing import Any

from PySide6.QtWidgets import QLabel, QTextBrowser

from afa.analysis.config import AnalysisConfig
from afa.analysis.dataset import CaseDataset, Sourced
from afa.analysis.rules import permission_groups
from afa.analysis.statistics import app_origin
from afa.parsers.models import CallType, SmsDirection
from afa.ui.controller import AppController
from afa.ui.models import Column, display
from afa.ui.theme import COLORS
from afa.ui.widgets import BaseView, TablePanel, certainty_column, source_column

LLAMADAS = {
    CallType.INCOMING: "Entrante",
    CallType.OUTGOING: "Saliente",
    CallType.MISSED: "Perdida",
    CallType.REJECTED: "Rechazada",
    CallType.BLOCKED: "Bloqueada",
    CallType.VOICEMAIL: "Buzón de voz",
    CallType.ANSWERED_EXTERNALLY: "Otro dispositivo",
    CallType.UNKNOWN: "Desconocido",
}
SMS = {
    SmsDirection.RECEIVED: "Recibido",
    SmsDirection.SENT: "Enviado",
    SmsDirection.DRAFT: "Borrador",
    SmsDirection.OUTBOX: "Saliente",
    SmsDirection.FAILED: "Fallido",
    SmsDirection.QUEUED: "En cola",
    SmsDirection.UNKNOWN: "Desconocido",
}
ORIGEN = {
    "play_store": "Play Store",
    "other_installer": "Otro instalador",
    "unknown_installer": "Sin instalador",
    "system": "Sistema",
}


def _r(s: Sourced[Any]) -> Any:
    return s.record


def _por_direccion(d: SmsDirection) -> Callable[[Any], bool]:
    return lambda s: bool(_r(s).direction is d)


def _por_tipo(t: CallType) -> Callable[[Any], bool]:
    return lambda s: bool(_r(s).call_type is t)


class _RecordsView(BaseView):
    """Base: carga una lista del ``CaseDataset`` en un :class:`TablePanel`."""

    def __init__(self, controller: AppController, panel: TablePanel) -> None:
        super().__init__(controller)
        self.panel = panel
        self.layout_.addWidget(panel, 1)

    def rows(self, ds: CaseDataset) -> list[Any]:  # pragma: no cover - abstracto
        raise NotImplementedError

    def refresh(self) -> None:
        if not self.require_case_banner():
            self.panel.set_rows([])
            return
        ds = self.controller.dataset()
        if ds is None:
            self.banner.show_message(
                "Sin datos parseados: ejecute «Parsear evidencias» en «Análisis».", "warn"
            )
            self.panel.set_rows([])
            return
        self.panel.set_rows(self.rows(ds))


class ContactsView(_RecordsView):
    title = "Contactos"
    subtitle = "Contactos con número de teléfono (content://com.android.contacts o contacts2.db)."

    def __init__(self, controller: AppController) -> None:
        panel = TablePanel(
            [
                Column("ID", lambda s: _r(s).contact_id),
                Column("Nombre", lambda s: _r(s).display_name),
                Column("Números", lambda s: [n.number_raw for n in _r(s).numbers]),
                Column("Normalizados", lambda s: [n.number_normalized for n in _r(s).numbers]),
                Column("Cantidad", lambda s: len(_r(s).numbers)),
                certainty_column(lambda s: _r(s).certainty),
                source_column(),
            ],
            {
                "Con varios números": lambda s: len(_r(s).numbers) > 1,
                "Sin nombre": lambda s: not _r(s).display_name,
            },
            "Buscar por nombre o número…",
        )
        super().__init__(controller, panel)

    def rows(self, ds: CaseDataset) -> list[Any]:
        return ds.contacts


class SmsView(_RecordsView):
    title = "SMS"
    subtitle = (
        "Mensajes del proveedor de telefonía. Las apps de chat (RCS, mensajería) guardan sus "
        "mensajes en bases privadas no accesibles sin root."
    )

    def __init__(self, controller: AppController) -> None:
        filtros = {SMS[d]: _por_direccion(d) for d in SMS}
        panel = TablePanel(
            [
                Column("Fecha (UTC)", lambda s: _r(s).timestamp_utc),
                Column("Dirección", lambda s: SMS.get(_r(s).direction, "?")),
                Column("Número / remitente", lambda s: _r(s).address_raw),
                Column("Leído", lambda s: _r(s).read),
                Column("Hilo", lambda s: _r(s).thread_id),
                Column("Texto", lambda s: (_r(s).body or "").replace("\n", " ")),
                certainty_column(lambda s: _r(s).certainty),
                source_column(),
            ],
            filtros,
            "Buscar en número o texto…",
        )
        super().__init__(controller, panel)

    def rows(self, ds: CaseDataset) -> list[Any]:
        return sorted(
            ds.sms, key=lambda s: (s.record.timestamp_utc is None, s.record.timestamp_utc)
        )


class CallsView(_RecordsView):
    title = "Llamadas"
    subtitle = "Registro de llamadas (content://call_log/calls o calllog.db)."

    def __init__(self, controller: AppController) -> None:
        filtros = {LLAMADAS[t]: _por_tipo(t) for t in LLAMADAS if t is not CallType.UNKNOWN}
        panel = TablePanel(
            [
                Column("Fecha (UTC)", lambda s: _r(s).timestamp_utc),
                Column(
                    "Tipo",
                    lambda s: LLAMADAS.get(_r(s).call_type, "?"),
                    color=lambda s: COLORS["error"] if _r(s).call_type is CallType.MISSED else None,
                ),
                Column("Número", lambda s: _r(s).number_raw),
                Column("Nombre", lambda s: _r(s).name),
                Column("Duración (s)", lambda s: _r(s).duration_seconds),
                certainty_column(lambda s: _r(s).certainty),
                source_column(),
            ],
            filtros,
            "Buscar por número o nombre…",
        )
        super().__init__(controller, panel)

    def rows(self, ds: CaseDataset) -> list[Any]:
        return sorted(
            ds.calls, key=lambda s: (s.record.timestamp_utc is None, s.record.timestamp_utc)
        )


class AppsView(_RecordsView):
    title = "Aplicaciones"
    subtitle = (
        "Aplicaciones instaladas consolidadas de pm list, dumpsys package y AndroidQF. "
        "«Fuentes» indica de dónde procede cada dato."
    )

    def __init__(self, controller: AppController) -> None:
        cfg = AnalysisConfig()
        self.cfg = cfg
        filtros = {
            "Terceros": lambda s: _r(s).is_system is False,
            "Sistema": lambda s: bool(_r(s).is_system),
            "Fuera de Play Store": lambda s: (
                app_origin(_r(s), cfg) in {"other_installer", "unknown_installer"}
            ),
            "Con permisos sensibles": lambda s: bool(
                permission_groups(_r(s).granted_permissions or _r(s).requested_permissions)
            ),
        }
        panel = TablePanel(
            [
                Column("Paquete", lambda s: _r(s).package),
                Column("Versión", lambda s: _r(s).version_name),
                Column(
                    "Origen",
                    lambda s: ORIGEN[app_origin(_r(s), cfg)],
                    color=lambda s: (
                        COLORS["warn"]
                        if app_origin(_r(s), cfg) in {"other_installer", "unknown_installer"}
                        else None
                    ),
                ),
                Column("Instalador", lambda s: _r(s).installer),
                Column("Instalada (UTC)", lambda s: _r(s).first_install_utc),
                Column("Actualizada (UTC)", lambda s: _r(s).last_update_utc),
                Column(
                    "Permisos sensibles",
                    lambda s: sorted(permission_groups(_r(s).granted_permissions)),
                ),
                Column("Fuentes", lambda s: _r(s).sources),
                certainty_column(lambda s: _r(s).certainty),
            ],
            filtros,
            "Buscar paquete o instalador…",
        )
        super().__init__(controller, panel)
        self.detalle = QTextBrowser()
        self.detalle.setMaximumHeight(170)
        panel.table.selectionModel().selectionChanged.connect(self._detalle)
        self.layout_.addWidget(QLabel("Permisos de la aplicación seleccionada"))
        self.layout_.addWidget(self.detalle)

    def rows(self, ds: CaseDataset) -> list[Any]:
        return sorted(ds.apps, key=lambda s: s.record.package)

    def _detalle(self) -> None:
        s = self.panel.selected()
        if s is None:
            self.detalle.clear()
            return
        app = s.record
        concedidos = set(app.granted_permissions)
        lineas = [f"<b>{app.package}</b> — UID {display(app.uid)} — {display(app.apk_path)}"]
        for p in sorted(set(app.requested_permissions) | concedidos):
            marca = "concedido" if p in concedidos else "solicitado"
            lineas.append(f"{p} <span style='color:{COLORS['muted']}'>({marca})</span>")
        if len(lineas) == 1:
            lineas.append("Sin permisos registrados en las fuentes disponibles.")
        self.detalle.setHtml("<br>".join(lineas))
