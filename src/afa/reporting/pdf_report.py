"""Informe PDF con ReportLab Platypus desde el mismo :class:`ReportContext` que el HTML."""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate,
    CondPageBreak,
    Flowable,
    Frame,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents

from afa.analysis.findings import Severity
from afa.reporting.builder import SEVERITY_COLORS
from afa.reporting.charts import chart_drawing
from afa.reporting.context import (
    Bullets,
    ChartData,
    FindingBlock,
    Heading,
    KeyValues,
    Para,
    ReportContext,
)
from afa.reporting.context import Table as TableBlock
from afa.reporting.pdf_fonts import FontSet, register_fonts

MARGEN = 18 * mm
TINTA = colors.HexColor("#1d2430")
SUAVE = colors.HexColor("#5b6474")
LINEA = colors.HexColor("#c9d0da")
CABECERA = colors.HexColor("#e9eef5")
ACENTO = colors.HexColor("#1f5f99")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def txt(valor: object) -> str:
    """Escapa texto de evidencia para ``Paragraph`` (y conserva los saltos de línea)."""
    texto = _CONTROL.sub("?", str(valor))
    return escape(texto).replace("\n", "<br/>")


@dataclass
class PdfInfo:
    pages: int
    headings: list[str] = field(default_factory=list)
    font: str = ""
    missing_glyphs: int = 0


class _Estilos:
    def __init__(self, f: FontSet) -> None:
        base = ParagraphStyle(
            "base", fontName=f.regular, fontSize=9.5, leading=12.5, textColor=TINTA
        )
        self.normal = base
        self.nota = ParagraphStyle("nota", parent=base, fontSize=8.5, leading=11, textColor=SUAVE)
        self.aviso = ParagraphStyle(
            "aviso",
            parent=base,
            fontName=f.bold,
            textColor=colors.HexColor("#5f1410"),
            backColor=colors.HexColor("#fdecea"),
            borderColor=colors.HexColor("#b3261e"),
            borderWidth=1,
            borderPadding=6,
            spaceBefore=6,
            spaceAfter=10,
        )
        self.ok = ParagraphStyle(
            "ok",
            parent=base,
            textColor=colors.HexColor("#18452b"),
            backColor=colors.HexColor("#e8f4ec"),
            borderColor=colors.HexColor("#2e7d4f"),
            borderWidth=1,
            borderPadding=6,
            spaceBefore=6,
            spaceAfter=10,
        )
        self.h1 = ParagraphStyle(
            "H1",
            parent=base,
            fontName=f.bold,
            fontSize=15,
            leading=19,
            textColor=ACENTO,
            spaceBefore=4,
            spaceAfter=8,
        )
        self.h2 = ParagraphStyle(
            "H2",
            parent=base,
            fontName=f.bold,
            fontSize=11.5,
            leading=15,
            spaceBefore=10,
            spaceAfter=4,
        )
        self.h3 = ParagraphStyle(
            "H3",
            parent=base,
            fontName=f.bold,
            fontSize=10,
            leading=13,
            spaceBefore=6,
            spaceAfter=3,
        )
        self.caption = ParagraphStyle(
            "cap",
            parent=base,
            fontName=f.bold,
            fontSize=9,
            spaceBefore=6,
            spaceAfter=3,
        )
        self.celda = ParagraphStyle("celda", parent=base, fontSize=7.6, leading=9.4)
        self.celda_cab = ParagraphStyle("celdah", parent=self.celda, fontName=f.bold)
        self.mono = ParagraphStyle(
            "mono", parent=self.celda, fontName=f.mono, fontSize=6.4, leading=8.2
        )
        self.bullet = ParagraphStyle(
            "bullet", parent=base, leftIndent=12, bulletIndent=2, spaceAfter=2
        )
        self.titulo = ParagraphStyle(
            "titulo",
            parent=base,
            fontName=f.bold,
            fontSize=22,
            leading=28,
            alignment=TA_CENTER,
            spaceAfter=14,
        )
        self.portada = ParagraphStyle(
            "portada", parent=base, fontSize=12, leading=17, alignment=TA_CENTER
        )


class _Documento(BaseDocTemplate):
    def __init__(self, destino: str, ctx: ReportContext, fuentes: FontSet, **kw: Any) -> None:
        super().__init__(destino, pagesize=A4, **kw)
        self.ctx = ctx
        self.fuentes = fuentes
        self.headings: list[str] = []
        marco = Frame(
            MARGEN, MARGEN + 4 * mm, A4[0] - 2 * MARGEN, A4[1] - 2 * MARGEN - 10 * mm, id="cuerpo"
        )
        self.addPageTemplates([PageTemplate(id="normal", frames=[marco])])

    def beforeDocument(self) -> None:  # noqa: N802 - API de ReportLab
        self.headings = []

    def afterFlowable(self, flowable: Flowable) -> None:  # noqa: N802 - API de ReportLab
        if isinstance(flowable, Paragraph) and flowable.style.name == "H1":
            texto = flowable.getPlainText()
            self.headings.append(texto)
            clave = f"h{len(self.headings)}"
            self.canv.bookmarkPage(clave)
            self.canv.addOutlineEntry(texto, clave, level=0)
            self.notify("TOCEntry", (0, texto, self.page, clave))


def _canvas(ctx: ReportContext, fuentes: FontSet) -> type[Canvas]:
    """Canvas que escribe encabezado y «Página X de Y» al conocer el total de páginas."""

    class _Numerado(Canvas):
        def __init__(self, *args: Any, **kw: Any) -> None:
            super().__init__(*args, **kw)
            self._paginas: list[dict[str, Any]] = []

        def showPage(self) -> None:  # noqa: N802 - API de ReportLab
            self._paginas.append(dict(self.__dict__))
            self._startPage()

        def save(self) -> None:
            total = len(self._paginas)
            for estado in self._paginas:
                self.__dict__.update(estado)
                self._decorar(total)
                super().showPage()
            super().save()

        def _decorar(self, total: int) -> None:
            n = self._pageNumber
            ancho, alto = A4
            self.saveState()
            self.setFont(fuentes.regular, 7.5)
            self.setFillColor(SUAVE)
            if n > 1:
                self.drawString(
                    MARGEN,
                    alto - MARGEN + 2 * mm,
                    f"AFA · Informe técnico forense · Caso {ctx.case_number}",
                )
                self.drawRightString(ancho - MARGEN, alto - MARGEN + 2 * mm, ctx.generated_text)
                self.setStrokeColor(LINEA)
                self.line(MARGEN, alto - MARGEN, ancho - MARGEN, alto - MARGEN)
            self.drawString(MARGEN, MARGEN - 2 * mm, f"Caso {ctx.case_number}")
            self.drawRightString(ancho - MARGEN, MARGEN - 2 * mm, f"Página {n} de {total}")
            self.restoreState()

    return _Numerado


class _Constructor:
    def __init__(self, ctx: ReportContext, fuentes: FontSet, ancho: float) -> None:
        self.ctx = ctx
        self.f = fuentes
        self.e = _Estilos(fuentes)
        self.ancho = ancho

    def p(self, texto: object, estilo: ParagraphStyle | None = None) -> Paragraph:
        return Paragraph(txt(texto), estilo or self.e.normal)

    def portada(self) -> list[Flowable]:
        c = self.ctx
        e = self.e
        historia: list[Flowable] = [
            Spacer(1, 45 * mm),
            Paragraph(txt(c.title), e.titulo),
            Paragraph(f"Caso <b>{txt(c.case_number)}</b>", e.portada),
            Paragraph(txt(c.case_name), e.portada),
            Spacer(1, 10 * mm),
            Paragraph(f"Investigador: {txt(c.investigator)}", e.portada),
            Paragraph(f"Generado: {txt(c.generated_text)} por {txt(c.generated_by)}", e.portada),
            Paragraph(f"Android Forensic Analyzer (AFA) {txt(c.afa_version)}", e.portada),
            Spacer(1, 12 * mm),
        ]
        if c.integrity_ok and c.chain_valid:
            historia.append(
                Paragraph(
                    "Integridad verificada antes de generar el informe: evidencias y cadena de "
                    "custodia correctas.",
                    e.ok,
                )
            )
        historia += [Paragraph(txt(a), e.aviso) for a in c.warnings]
        historia += [
            Spacer(1, 10 * mm),
            Paragraph(
                "Documento técnico confidencial. Su SHA-256 se registra en la cadena de "
                "custodia del caso (REPORT_GENERATED).",
                e.nota,
            ),
            PageBreak(),
        ]
        return historia

    def indice(self) -> list[Flowable]:
        toc = TableOfContents()
        toc.levelStyles = [
            ParagraphStyle("toc0", parent=self.e.normal, fontSize=10.5, leading=16, leftIndent=6)
        ]
        return [Paragraph("Contenido", self.e.h2), toc, PageBreak()]

    def tabla(self, t: TableBlock) -> list[Flowable]:
        e = self.e
        salida: list[Flowable] = []
        if t.title:
            salida += [CondPageBreak(30 * mm), Paragraph(txt(t.title), e.caption)]
        n = len(t.headers)
        pesos = t.widths if t.widths and len(t.widths) == n else [1.0] * n
        total = sum(pesos)
        anchos = [self.ancho * w / total for w in pesos]
        datos: list[list[Any]] = [[Paragraph(txt(h), e.celda_cab) for h in t.headers]]
        for fila in t.rows:
            datos.append(
                [Paragraph(txt(v), e.mono if i in t.mono else e.celda) for i, v in enumerate(fila)]
            )
        estilo = [
            ("GRID", (0, 0), (-1, -1), 0.4, LINEA),
            ("BACKGROUND", (0, 0), (-1, 0), CABECERA),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]
        if not t.rows:
            datos.append([Paragraph(txt(t.empty), e.celda)] + [""] * (n - 1))
            estilo.append(("SPAN", (0, 1), (-1, 1)))
        tabla = Table(datos, colWidths=anchos, repeatRows=1, splitByRow=1, splitInRow=1)
        tabla.setStyle(TableStyle(estilo))
        salida.append(tabla)
        if t.note:
            salida.append(Paragraph(txt(t.note), e.nota))
        salida.append(Spacer(1, 4))
        return salida

    def kv(self, filas: list[tuple[str, str]]) -> Table:
        e = self.e
        datos = [[Paragraph(txt(k), e.celda_cab), Paragraph(txt(v), e.celda)] for k, v in filas]
        tabla = Table(
            datos, colWidths=[self.ancho * 0.32, self.ancho * 0.68], splitByRow=1, splitInRow=1
        )
        tabla.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.4, LINEA),
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f3f5f9")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 2),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ]
            )
        )
        return tabla

    def hallazgo(self, h: FindingBlock) -> list[Flowable]:
        e = self.e
        color = SEVERITY_COLORS.get(Severity(h.severity), "#3d85c6")
        cabecera = (
            f'<font color="{color}"><b>Severidad {txt(h.severity_label)}</b></font> · '
            f"<b>{txt(h.certainty_label)}</b> · "
            f'<font color="#5b6474">regla {txt(h.rule_id)} · ID {txt(h.finding_id)}</font>'
        )
        titulo = txt(h.title) + (f" — {txt(h.subject)}" if h.subject else "")
        bloque: list[Flowable] = [
            Paragraph(titulo, e.h3),
            Paragraph(cabecera, e.normal),
            self.p(h.description),
            self.p(f"Fundamento: {h.rationale}", e.nota),
        ]
        if h.details:
            bloque.append(self.kv(h.details))
        cuerpo: list[Flowable] = [KeepTogether(bloque)]
        if h.support:
            cuerpo += self.tabla(
                TableBlock(
                    title=f"Evidencia de soporte ({len(h.support)} de {h.support_total})",
                    headers=[
                        "Evid.",
                        "Archivo fuente",
                        "SHA-256",
                        "Fecha (UTC)",
                        "Registro",
                        "Nota",
                    ],
                    rows=[
                        [
                            r.evidence_id,
                            r.source_path,
                            r.sha256,
                            r.timestamp_utc,
                            r.record_ref,
                            r.note,
                        ]
                        for r in h.support
                    ],
                    widths=[0.9, 3.4, 3.6, 1.6, 1.6, 1.5],
                    mono=[2],
                )
            )
        cuerpo.append(Spacer(1, 6))
        return cuerpo

    def historia(self) -> list[Flowable]:
        e = self.e
        historia = self.portada() + self.indice()
        for i, s in enumerate(self.ctx.sections):
            if i:
                historia.append(PageBreak())
            historia.append(Paragraph(f"{s.number}. {txt(s.title)}", e.h1))
            for b in s.blocks:
                if isinstance(b, Heading):
                    historia += [CondPageBreak(35 * mm), Paragraph(txt(b.text), e.h2)]
                elif isinstance(b, Para):
                    estilo = {"warning": e.aviso, "note": e.nota, "ok": e.ok}.get(b.style, e.normal)
                    historia.append(self.p(b.text, estilo))
                elif isinstance(b, Bullets):
                    historia += [Paragraph(txt(x), e.bullet, bulletText="•") for x in b.items]
                elif isinstance(b, KeyValues):
                    historia += [self.kv(b.rows), Spacer(1, 6)]
                elif isinstance(b, TableBlock):
                    historia += self.tabla(b)
                elif isinstance(b, ChartData):
                    dibujo = chart_drawing(b, width=self.ancho, height=225)
                    piezas: list[Flowable] = [dibujo]
                    if b.note:
                        piezas.append(self.p(b.note, e.nota))
                    historia.append(KeepTogether([*piezas, Spacer(1, 8)]))
                elif isinstance(b, FindingBlock):
                    historia += self.hallazgo(b)
        return historia


def write_pdf(ctx: ReportContext, destino: Path) -> PdfInfo:
    """Genera el PDF del informe y devuelve su número de páginas y títulos de sección."""
    fuentes = register_fonts()
    doc = _Documento(
        str(destino),
        ctx,
        fuentes,
        leftMargin=MARGEN,
        rightMargin=MARGEN,
        topMargin=MARGEN,
        bottomMargin=MARGEN,
        title=f"{ctx.title} · {ctx.case_number}",
        author=ctx.generated_by,
        subject=ctx.case_name,
        creator=f"AFA {ctx.afa_version}",
    )
    constructor = _Constructor(ctx, fuentes, doc.width)
    historia = constructor.historia()
    faltan = fuentes.missing_glyphs(_texto(ctx))
    if faltan:
        muestra = " ".join(f"U+{ord(c):04X}" for c in sorted(faltan)[:20])
        historia.append(
            Paragraph(
                txt(
                    f"Nota tipográfica: {len(faltan)} caracteres distintos del contenido no "
                    f"existen en la fuente {fuentes.origin} y pueden verse como cuadros en este "
                    f"PDF ({muestra}{' …' if len(faltan) > 20 else ''}). El informe HTML y la "
                    "evidencia los conservan."
                ),
                constructor.e.nota,
            )
        )
    doc.multiBuild(historia, canvasmaker=_canvas(ctx, fuentes))
    return PdfInfo(
        pages=doc.page,
        headings=list(doc.headings),
        font=fuentes.origin,
        missing_glyphs=len(faltan),
    )


def _texto(ctx: ReportContext) -> str:
    """Todo el texto visible del contexto (para comprobar la cobertura de la fuente)."""
    return ctx.model_dump_json()
