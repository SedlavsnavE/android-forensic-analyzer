"""Widgets comunes: vista base, aviso, tarjetas KPI, tabla filtrable y gráficos."""

from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCharts import (
    QBarCategoryAxis,
    QBarSeries,
    QBarSet,
    QChart,
    QChartView,
    QPieSeries,
    QValueAxis,
)
from PySide6.QtCore import QMargins, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from afa.ui.controller import AppController
from afa.ui.models import ROW_ROLE, Column, FilterProxy, RecordTableModel
from afa.ui.theme import CERTAINTY_COLORS, CERTAINTY_LABELS, CHART_SERIES, COLORS


class BaseView(QWidget):
    """Vista de la barra lateral. ``refresh`` se llama al cambiar el caso o sus datos."""

    title = ""
    subtitle = ""

    def __init__(self, controller: AppController) -> None:
        super().__init__()
        self.controller = controller
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(18, 14, 18, 14)
        self.layout_.setSpacing(10)
        titulo = QLabel(self.title)
        titulo.setObjectName("ViewTitle")
        self.layout_.addWidget(titulo)
        if self.subtitle:
            sub = QLabel(self.subtitle)
            sub.setObjectName("Subtitle")
            sub.setWordWrap(True)
            self.layout_.addWidget(sub)
        self.banner = Banner()
        self.layout_.addWidget(self.banner)

    def refresh(self) -> None:  # pragma: no cover - las subclases lo implementan
        pass

    def require_case_banner(self) -> bool:
        """Muestra un aviso si no hay caso y devuelve ``False``."""
        if self.controller.session is None:
            self.banner.show_message("Abra o cree un caso en «Investigaciones».", "info")
            return False
        self.banner.hide()
        return True


class Banner(QLabel):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Banner")
        self.setWordWrap(True)
        self.hide()

    def show_message(self, texto: str, nivel: str = "info") -> None:
        self.setText(texto)
        self.setProperty("level", nivel)
        self.style().unpolish(self)
        self.style().polish(self)
        self.show()


class KpiCard(QFrame):
    def __init__(self, etiqueta: str) -> None:
        super().__init__()
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        self.valor = QLabel("—")
        self.valor.setObjectName("CardValue")
        self.etiqueta = QLabel(etiqueta)
        self.etiqueta.setObjectName("CardLabel")
        lay.addWidget(self.valor)
        lay.addWidget(self.etiqueta)

    def set_value(self, valor: Any, color: str | None = None) -> None:
        self.valor.setText("—" if valor is None else str(valor))
        self.valor.setStyleSheet(f"color: {color};" if color else "")


def certainty_column(getter: Callable[[Any], Any]) -> Column:
    """Columna que distingue hecho / inferencia / sospecha (con color)."""
    return Column(
        "Certeza",
        lambda r: CERTAINTY_LABELS.get(getter(r), str(getter(r))),
        color=lambda r: CERTAINTY_COLORS.get(getter(r)),
    )


def source_column() -> Column:
    """Archivo de evidencia del que procede el registro (``Sourced.refs``)."""
    return Column(
        "Fuente",
        lambda s: s.refs[0].path.rsplit("/", 1)[-1] if s.refs else "",
        tooltip=lambda s: "\n".join(f"{r.path}\nSHA-256 {r.sha256}" for r in s.refs) or None,
    )


class TablePanel(QWidget):
    """Tabla con búsqueda, filtro por tipo opcional y contador de filas."""

    def __init__(
        self,
        columns: Sequence[Column],
        filters: dict[str, Callable[[Any], bool]] | None = None,
        placeholder: str = "Buscar…",
    ) -> None:
        super().__init__()
        self.model = RecordTableModel(columns, self)
        self.proxy = FilterProxy(self)
        self.proxy.setSourceModel(self.model)
        self.filters = filters or {}
        self.extra: Callable[[Any], bool] | None = None

        self.search = QLineEdit()
        self.search.setPlaceholderText(placeholder)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._actualizar)
        self.combo = QComboBox()
        self.combo.addItem("Todos")
        self.combo.addItems(list(self.filters))
        self.combo.currentTextChanged.connect(self._actualizar)
        self.combo.setVisible(bool(self.filters))
        self.count = QLabel()
        self.count.setObjectName("Muted")

        barra = QHBoxLayout()
        barra.addWidget(self.search, 1)
        barra.addWidget(self.combo)
        barra.addWidget(self.count)

        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        # Orden inicial = orden de los datos (p. ej. hallazgos por severidad); el usuario
        # puede ordenar por cualquier columna pulsando la cabecera.
        self.table.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.proxy.sort(-1)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(26)
        cabecera = self.table.horizontalHeader()
        cabecera.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        cabecera.setStretchLastSection(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(barra)
        lay.addWidget(self.table, 1)

    def set_rows(self, filas: Sequence[Any]) -> None:
        self.model.set_rows(filas)
        self.table.resizeColumnsToContents()
        for c in range(self.model.columnCount()):
            if self.table.columnWidth(c) > 420:
                self.table.setColumnWidth(c, 420)
        self._actualizar()

    def set_extra_filter(self, predicado: Callable[[Any], bool] | None) -> None:
        """Filtro adicional de la vista (se combina con el desplegable de tipo)."""
        self.extra = predicado
        self._actualizar()

    def _actualizar(self) -> None:
        tipo = self.filters.get(self.combo.currentText())
        extra = self.extra
        self.proxy.set_text(self.search.text())
        if tipo and extra:
            self.proxy.set_predicate(lambda r: tipo(r) and extra(r))
        else:
            self.proxy.set_predicate(tipo or extra)
        self.count.setText(f"{self.proxy.rowCount()} de {self.model.rowCount()}")

    def selected(self) -> Any:
        indices = self.table.selectionModel().selectedRows()
        return indices[0].data(ROW_ROLE) if indices else None


# --- gráficos ----------------------------------------------------------------------------
def _chart(titulo: str) -> QChart:
    chart = QChart()
    chart.setTitle(titulo)
    chart.setBackgroundBrush(QColor(COLORS["panel"]))
    chart.setTitleBrush(QColor(COLORS["text"]))
    chart.setMargins(QMargins(6, 6, 6, 6))
    chart.legend().setLabelColor(QColor(COLORS["muted"]))
    chart.setAnimationOptions(QChart.AnimationOption.NoAnimation)
    return chart


def _ejes(chart: QChart, series: QBarSeries, categorias: Sequence[str], maximo: float) -> None:
    eje_x = QBarCategoryAxis()
    eje_x.append(list(categorias))
    if len(categorias) > 12:
        fuente = eje_x.labelsFont()
        fuente.setPointSize(7)
        eje_x.setLabelsFont(fuente)
    if len(categorias) > 24:
        eje_x.setLabelsAngle(-90)
    eje_y = QValueAxis()
    eje_y.setRange(0, max(1.0, maximo * 1.1))
    eje_y.setLabelFormat("%d")
    for eje in (eje_x, eje_y):
        eje.setLabelsColor(QColor(COLORS["muted"]))
        eje.setGridLineColor(QColor(COLORS["border"]))
        eje.setLinePenColor(QColor(COLORS["border"]))
    chart.addAxis(eje_x, Qt.AlignmentFlag.AlignBottom)
    chart.addAxis(eje_y, Qt.AlignmentFlag.AlignLeft)
    series.attachAxis(eje_x)
    series.attachAxis(eje_y)


class ChartBox(QChartView):
    """Contenedor de gráfico que se puede redibujar con datos nuevos."""

    def __init__(self, titulo: str, alto: int = 240) -> None:
        super().__init__(_chart(titulo))
        self.titulo = titulo
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setMinimumHeight(alto)
        self.setStyleSheet(f"background: {COLORS['panel']}; border-radius: 6px;")

    def bars(
        self,
        categorias: Sequence[str],
        series: dict[str, Sequence[float]],
        colores: Sequence[str] | None = None,
    ) -> None:
        chart = _chart(self.titulo)
        barras = QBarSeries()
        maximo = 0.0
        for i, (nombre, valores) in enumerate(series.items()):
            conjunto = QBarSet(nombre)
            conjunto.append([float(v) for v in valores])
            color = (colores or CHART_SERIES)[i % len(colores or CHART_SERIES)]
            conjunto.setColor(QColor(color))
            conjunto.setBorderColor(QColor(color))
            barras.append(conjunto)
            maximo = max([maximo, *[float(v) for v in valores]])
        chart.addSeries(barras)
        _ejes(chart, barras, categorias, maximo)
        chart.legend().setVisible(len(series) > 1)
        self._poner(chart)

    def pie(self, datos: dict[str, float], colores: Sequence[str] | None = None) -> None:
        chart = _chart(self.titulo)
        serie = QPieSeries()
        serie.setHoleSize(0.45)
        for i, (nombre, valor) in enumerate(datos.items()):
            if valor <= 0:
                continue
            porcion = serie.append(f"{nombre} ({int(valor)})", float(valor))
            porcion.setColor(QColor((colores or CHART_SERIES)[i % len(colores or CHART_SERIES)]))
            porcion.setBorderColor(QColor(COLORS["panel"]))
        chart.addSeries(serie)
        chart.legend().setAlignment(Qt.AlignmentFlag.AlignRight)
        self._poner(chart)

    def empty(self, texto: str = "Sin datos") -> None:
        chart = _chart(f"{self.titulo} — {texto}")
        self._poner(chart)

    def _poner(self, chart: QChart) -> None:
        anterior = self.chart()
        self.setChart(chart)
        if anterior is not None:
            anterior.deleteLater()
