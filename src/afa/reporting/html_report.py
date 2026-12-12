"""Informe HTML autocontenido (Jinja2 con autoescape, CSS embebido y gráficos en base64)."""

from pathlib import Path

from jinja2 import Environment, PackageLoader, StrictUndefined, select_autoescape

from afa.analysis.findings import Severity
from afa.reporting.builder import SEVERITY_COLORS
from afa.reporting.charts import chart_svg_base64
from afa.reporting.context import ChartData, ReportContext


def _entorno() -> Environment:
    # autoescape siempre activo: los SMS y nombres pueden contener HTML/JS malicioso.
    return Environment(
        loader=PackageLoader("afa.reporting", "templates"),
        autoescape=select_autoescape(default=True, default_for_string=True),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def render_html(ctx: ReportContext) -> str:
    """Devuelve el HTML completo del informe."""
    svgs = {
        b.key: chart_svg_base64(b)
        for s in ctx.sections
        for b in s.blocks
        if isinstance(b, ChartData)
    }
    plantilla = _entorno().get_template("report.html.j2")
    return plantilla.render(
        ctx=ctx,
        svgs=svgs,
        sev_colors={s.value: c for s, c in SEVERITY_COLORS.items()}
        | {"": SEVERITY_COLORS[Severity.INFO]},
    )


def write_html(ctx: ReportContext, destino: Path) -> Path:
    destino.write_text(render_html(ctx), encoding="utf-8", newline="\n")
    return destino
