"""Modelo de datos del informe (:class:`ReportContext`).

El informe HTML y el PDF se generan desde el mismo contexto, de modo que contienen los
mismos datos. El contexto es una lista de secciones formadas por bloques genéricos
(párrafos, pares clave-valor, tablas, gráficos y hallazgos): cada formato solo decide
cómo dibujar cada tipo de bloque.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from afa.core.models import Certainty


class _Bloque(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Heading(_Bloque):
    type: Literal["heading"] = "heading"
    text: str


class Para(_Bloque):
    """Párrafo. ``style``: ``normal``, ``note`` (aclaración) o ``warning`` (destacado)."""

    type: Literal["para"] = "para"
    text: str
    style: Literal["normal", "note", "warning", "ok"] = "normal"


class Bullets(_Bloque):
    type: Literal["bullets"] = "bullets"
    items: list[str]


class KeyValues(_Bloque):
    type: Literal["kv"] = "kv"
    rows: list[tuple[str, str]]


class Table(_Bloque):
    """Tabla. ``widths``: anchos relativos (PDF); ``mono``: columnas de hashes."""

    type: Literal["table"] = "table"
    title: str = ""
    headers: list[str]
    rows: list[list[str]]
    widths: list[float] | None = None
    mono: list[int] = Field(default_factory=list)
    note: str = ""
    empty: str = "Sin datos."


class ChartData(_Bloque):
    """Datos de un gráfico (se dibuja con ReportLab, sin depender de la interfaz)."""

    type: Literal["chart"] = "chart"
    key: str
    title: str
    kind: Literal["bar", "pie"]
    categories: list[str]
    series: dict[str, list[float]]
    colors: list[str] = Field(default_factory=list)
    note: str = ""

    @property
    def empty(self) -> bool:
        return not any(v for valores in self.series.values() for v in valores)


class SupportRow(_Bloque):
    evidence_id: str
    source_path: str
    sha256: str
    timestamp_utc: str = ""
    record_ref: str = ""
    note: str = ""


class FindingBlock(_Bloque):
    type: Literal["finding"] = "finding"
    finding_id: str
    rule_id: str
    title: str
    subject: str = ""
    severity: str
    severity_label: str
    certainty: Certainty
    certainty_label: str
    description: str
    rationale: str
    details: list[tuple[str, str]] = Field(default_factory=list)
    support: list[SupportRow] = Field(default_factory=list)
    support_total: int = 0


Block = Annotated[
    Heading | Para | Bullets | KeyValues | Table | ChartData | FindingBlock,
    Field(discriminator="type"),
]


class Section(_Bloque):
    number: int
    key: str
    title: str
    blocks: list[Block] = Field(default_factory=list)

    @property
    def anchor(self) -> str:
        return f"s{self.number}-{self.key}"


class ReportContext(_Bloque):
    """Contenido completo del informe."""

    title: str = "Informe técnico forense de dispositivo Android"
    case_number: str
    case_name: str
    investigator: str
    generated_utc: datetime
    generated_by: str
    afa_version: str
    device_timezone: str
    integrity_ok: bool
    chain_valid: bool
    warnings: list[str] = Field(default_factory=list)
    sections: list[Section]

    @property
    def generated_text(self) -> str:
        return self.generated_utc.strftime("%Y-%m-%d %H:%M:%S UTC")


SECTION_TITLES: tuple[tuple[str, str], ...] = (
    ("caso", "Información general del caso"),
    ("evidencia", "Información de la evidencia"),
    ("integridad", "Validación de integridad"),
    ("metodologia", "Metodología utilizada"),
    ("herramientas", "Herramientas empleadas"),
    ("resultados", "Resultados del análisis"),
    ("hallazgos", "Hallazgos relevantes"),
    ("graficos", "Evidencia gráfica"),
    ("conclusiones", "Conclusiones técnicas"),
    ("anexos", "Anexos"),
)


ANNEX_MODES = ("summary", "full")
ANNEX_SUMMARY_ROWS = 50


def summarize_annexes(ctx: ReportContext, max_rows: int = ANNEX_SUMMARY_ROWS) -> ReportContext:
    """Copia de ``ctx`` con las tablas de los anexos limitadas a ``max_rows`` filas.

    Se usa para el PDF en modo ``summary``: cada tabla recortada indica cuántas filas
    se omiten y dónde está el listado completo (informe HTML y base de datos del caso).
    """
    secciones: list[Section] = []
    for s in ctx.sections:
        if s.key != "anexos":
            secciones.append(s)
            continue
        bloques: list[Block] = []
        for b in s.blocks:
            if isinstance(b, Table) and len(b.rows) > max_rows:
                aviso = (
                    f"Resumen: se muestran {max_rows} de {len(b.rows)} filas. El listado "
                    "completo está en el informe HTML (siempre completo) y en la base de "
                    "datos del caso; el PDF puede generarse con anexos completos (--annex full)."
                )
                b = b.model_copy(
                    update={
                        "rows": b.rows[:max_rows],
                        "note": f"{b.note} {aviso}".strip(),
                    }
                )
            bloques.append(b)
        secciones.append(s.model_copy(update={"blocks": bloques}))
    return ctx.model_copy(update={"sections": secciones})
