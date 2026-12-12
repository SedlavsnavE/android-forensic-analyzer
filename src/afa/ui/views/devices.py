"""Dispositivos: ``adb devices``, estados problemáticos e identificación (§5.2)."""

from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QFormLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton

from afa.core.errors import AFAError
from afa.tools.adb import STATE_HELP, AdbClient, AdbDevice, DeviceState, SubprocessAdbRunner
from afa.tools.discovery import Tool, find_tool
from afa.ui.controller import AppController
from afa.ui.models import Column, display
from afa.ui.tasks import TaskContext
from afa.ui.theme import COLORS
from afa.ui.widgets import BaseView, TablePanel

CAMPOS_52 = (
    ("manufacturer", "Fabricante"),
    ("brand", "Marca"),
    ("model", "Modelo"),
    ("serial", "Número de serie"),
    ("android_version", "Versión de Android"),
    ("sdk", "SDK"),
    ("device_name", "Nombre del dispositivo"),
    ("storage_total_bytes", "Almacenamiento total (bytes)"),
    ("storage_available_bytes", "Almacenamiento libre (bytes)"),
    ("installed_apps", "Aplicaciones instaladas"),
    ("acquired_utc", "Fecha y hora (UTC)"),
)


def adb_client() -> AdbClient:
    ruta = find_tool(Tool.ADB)
    if ruta is None:
        raise AFAError("No se encontró adb (configure AFA_ADB_PATH o tools_external/)")
    return AdbClient(SubprocessAdbRunner(Path(ruta)))


def _color_estado(d: AdbDevice) -> str:
    return COLORS["ok"] if d.state is DeviceState.DEVICE else COLORS["warn"]


class DevicesView(BaseView):
    title = "Dispositivos"
    subtitle = (
        "Dispositivos visibles por ADB. Solo se ejecutan comandos de lectura de la lista "
        "blanca; nada se escribe en el teléfono."
    )

    def __init__(self, controller: AppController) -> None:
        super().__init__(controller)
        barra = QHBoxLayout()
        self.btn_listar = QPushButton("Buscar dispositivos")
        self.btn_listar.setObjectName("Primary")
        self.btn_listar.clicked.connect(self.listar)
        self.btn_identificar = QPushButton("Identificar seleccionado (§5.2)")
        self.btn_identificar.clicked.connect(self.identificar)
        barra.addWidget(self.btn_listar)
        barra.addWidget(self.btn_identificar)
        barra.addStretch(1)
        self.layout_.addLayout(barra)
        self.tabla = TablePanel(
            [
                Column("Serie", lambda d: d.serial),
                Column("Estado", lambda d: d.state.value, color=_color_estado),
                Column("Modelo", lambda d: d.attributes.get("model", "")),
                Column("Producto", lambda d: d.attributes.get("product", "")),
                Column("Transporte", lambda d: d.attributes.get("usb", "")),
                Column("Ayuda", lambda d: STATE_HELP.get(d.state, "")),
            ]
        )
        self.tabla.table.selectionModel().selectionChanged.connect(self._ayuda)
        self.layout_.addWidget(self.tabla, 1)
        self.grupo = QGroupBox("Identificación del dispositivo")
        self.form = QFormLayout(self.grupo)
        self.etiquetas: dict[str, QLabel] = {}
        for clave, texto in CAMPOS_52:
            etiqueta = QLabel("—")
            etiqueta.setTextInteractionFlags(etiqueta.textInteractionFlags())
            self.etiquetas[clave] = etiqueta
            self.form.addRow(texto, etiqueta)
        self.layout_.addWidget(self.grupo)
        self.devices: list[AdbDevice] = []

    def refresh(self) -> None:
        if not self.devices:
            self.banner.show_message("Pulse «Buscar dispositivos» con el teléfono conectado.")

    def listar(self) -> None:
        self.btn_listar.setEnabled(False)

        def trabajo(ctx: TaskContext) -> list[AdbDevice]:
            return adb_client().devices()

        tarea = self.controller.run_task("Buscar dispositivos", trabajo, self._listados)
        tarea.signals.done.connect(lambda: self.btn_listar.setEnabled(True))

    def _listados(self, dispositivos: list[AdbDevice]) -> None:
        self.devices = dispositivos
        self.tabla.set_rows(dispositivos)
        if not dispositivos:
            self.banner.show_message(
                "No hay dispositivos. Active «Depuración USB» en Opciones de desarrollador y "
                "conecte el cable.",
                "warn",
            )
            return
        problemas = [d for d in dispositivos if d.state is not DeviceState.DEVICE]
        if problemas:
            self.banner.show_message(
                " · ".join(
                    f"{d.serial}: {STATE_HELP.get(d.state, d.state.value)}" for d in problemas
                ),
                "warn",
            )
        else:
            self.banner.show_message(f"{len(dispositivos)} dispositivo(s) listo(s).", "ok")
        listo = next((d for d in dispositivos if d.state is DeviceState.DEVICE), None)
        if listo:
            self.controller.device_changed.emit(listo.serial)

    def _ayuda(self) -> None:
        d = self.tabla.selected()
        if d is not None and d.state in STATE_HELP:
            self.banner.show_message(f"{d.serial}: {STATE_HELP[d.state]}", "warn")

    def identificar(self) -> None:
        d = self.tabla.selected() or next(
            (x for x in self.devices if x.state is DeviceState.DEVICE), None
        )
        if d is None:
            self.controller.error.emit("Seleccione un dispositivo listo (estado «device»)", "")
            return
        serial = d.serial

        def trabajo(ctx: TaskContext) -> Any:
            from afa.acquisition.device import identify_device

            cliente = adb_client()
            cliente.require_device(serial)
            return identify_device(cliente, serial)

        self.controller.run_task("Identificar dispositivo", trabajo, self._identificado)

    def _identificado(self, ident: Any) -> None:
        datos = ident.model_dump()
        for clave, etiqueta in self.etiquetas.items():
            valor = datos.get(clave)
            etiqueta.setText(display(valor) if valor not in (None, "") else "no disponible")
        self.controller.device_changed.emit(str(datos.get("serial") or ""))
        self.banner.show_message("Identificación completada (no se ha guardado evidencia).", "ok")
