"""Gráficos del informe con ``reportlab.graphics`` (sin depender de la interfaz).

El mismo :class:`Drawing` se inserta como vector en el PDF y se exporta a SVG (en
base64) para el HTML.
"""

import base64

from reportlab.graphics import renderSVG
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors

from afa.reporting.context import ChartData

ANCHO = 480
ALTO = 230
_FUENTE = "Helvetica"


def _color(valor: str) -> colors.Color:
    return colors.HexColor(valor)


def chart_drawing(chart: ChartData, width: float = ANCHO, height: float = ALTO) -> Drawing:
    """Dibuja ``chart``; si no tiene datos, devuelve un rótulo «Sin datos»."""
    d = Drawing(width, height)
    d.add(
        String(
            width / 2, height - 14, chart.title, textAnchor="middle", fontName=_FUENTE, fontSize=11
        )
    )
    if chart.empty or not chart.categories:
        d.add(
            String(
                width / 2,
                height / 2,
                "Sin datos",
                textAnchor="middle",
                fontName=_FUENTE,
                fontSize=10,
            )
        )
        return d
    paleta = [_color(c) for c in chart.colors] or [colors.HexColor("#3d85c6")]
    if chart.kind == "pie":
        _pie(d, chart, paleta, width, height)
    else:
        _barras(d, chart, paleta, width, height)
    return d


def _pie(
    d: Drawing, chart: ChartData, paleta: list[colors.Color], width: float, height: float
) -> None:
    valores = next(iter(chart.series.values()))
    pares = [(c, v) for c, v in zip(chart.categories, valores, strict=False) if v > 0]
    tam = min(height - 50, width / 2 - 20)
    pie = Pie()
    pie.x, pie.y = 30, (height - 24 - tam) / 2
    pie.width = pie.height = tam
    pie.data = [v for _, v in pares]
    pie.labels = None
    pie.simpleLabels = 1
    pie.slices.strokeColor = colors.white
    pie.slices.strokeWidth = 1
    indices = [chart.categories.index(c) for c, _ in pares]
    for i, original in enumerate(indices):
        pie.slices[i].fillColor = paleta[original % len(paleta)]
    d.add(pie)
    leyenda = Legend()
    leyenda.x, leyenda.y = pie.x + tam + 30, height / 2 + 10 * len(chart.categories) / 2
    leyenda.fontName = _FUENTE
    leyenda.fontSize = 9
    leyenda.alignment = "right"
    leyenda.colorNamePairs = [
        (paleta[i % len(paleta)], f"{c} ({int(v)})")
        for i, (c, v) in enumerate(zip(chart.categories, valores, strict=False))
    ]
    d.add(leyenda)


def _barras(
    d: Drawing, chart: ChartData, paleta: list[colors.Color], width: float, height: float
) -> None:
    n = len(chart.categories)
    rotar = n > 12
    abajo = 50 if rotar else 30
    bc = VerticalBarChart()
    bc.x, bc.y = 40, abajo
    bc.width = width - 60
    bc.height = height - abajo - (44 if len(chart.series) > 1 else 30)
    bc.data = [list(v) for v in chart.series.values()]
    bc.categoryAxis.categoryNames = list(chart.categories)
    bc.categoryAxis.labels.fontName = _FUENTE
    bc.categoryAxis.labels.fontSize = 6 if n > 30 else 7 if rotar else 8
    if rotar:
        bc.categoryAxis.labels.angle = 90
        bc.categoryAxis.labels.boxAnchor = "e"
        bc.categoryAxis.labels.dy = -2
    paso = max(1, n // 40)
    if paso > 1:
        bc.categoryAxis.categoryNames = [
            c if i % paso == 0 else "" for i, c in enumerate(chart.categories)
        ]
    bc.valueAxis.valueMin = 0
    maximo = max((v for s in chart.series.values() for v in s), default=1)
    bc.valueAxis.valueMax = max(1, maximo * 1.1)
    bc.valueAxis.labels.fontName = _FUENTE
    bc.valueAxis.labels.fontSize = 8
    bc.valueAxis.labelTextFormat = "%d"
    bc.valueAxis.visibleGrid = 1
    bc.valueAxis.gridStrokeColor = colors.HexColor("#dddddd")
    bc.barSpacing = 0.5
    bc.groupSpacing = 2 if n > 12 else 6
    for i in range(len(chart.series)):
        bc.bars[i].fillColor = paleta[i % len(paleta)]
        bc.bars[i].strokeColor = None
    d.add(bc)
    if len(chart.series) > 1:
        leyenda = Legend()
        leyenda.x, leyenda.y = 44, height - 26
        leyenda.fontName = _FUENTE
        leyenda.fontSize = 8
        leyenda.columnMaximum = 1
        leyenda.alignment = "right"
        leyenda.deltax = 70
        leyenda.colorNamePairs = [
            (paleta[i % len(paleta)], nombre) for i, nombre in enumerate(chart.series)
        ]
        d.add(leyenda)


def chart_svg_base64(chart: ChartData) -> str:
    """SVG del gráfico codificado en base64 (para ``data:image/svg+xml;base64,...``)."""
    svg = renderSVG.drawToString(chart_drawing(chart))
    datos = svg.encode("utf-8") if isinstance(svg, str) else svg
    return base64.b64encode(datos).decode("ascii")
