"""Informes HTML y PDF (Fase 10) sobre el caso sintético (datos inventados)."""

import importlib.util
import re
import shutil
import sqlite3
import sys
from pathlib import Path
from typing import Any

import pytest
from tests.conftest import make_writable

from afa.analysis.patterns import mask_text
from afa.cli import main as cli_main
from afa.core.case_service import DB_NAME, CaseService, CaseSession
from afa.core.errors import AFAError
from afa.core.models import CustodyAction, EvidenceType
from afa.reporting.builder import build_context, verify_before_report
from afa.reporting.charts import chart_drawing, chart_svg_base64
from afa.reporting.context import SECTION_TITLES, ChartData
from afa.reporting.html_report import render_html
from afa.reporting.pdf_report import txt, write_pdf
from afa.reporting.service import generate_report, list_reports, normalize_formats

RAIZ = Path(__file__).resolve().parents[2]
ACTOR = "Perito Demo"
TITULOS = [f"{i}. {t}" for i, (_k, t) in enumerate(SECTION_TITLES, start=1)]


def _generador() -> Any:
    spec = importlib.util.spec_from_file_location(
        "generate_sample_case", RAIZ / "scripts" / "generate_sample_case.py"
    )
    assert spec and spec.loader
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["generate_sample_case"] = modulo
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture(scope="module")
def caso_base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("informe")
    return Path(_generador().generar_caso(base / "cases", base / "datos"))


@pytest.fixture
def caso(caso_base: Path, tmp_path: Path) -> Path:
    """Copia propia del caso sintético para cada prueba (se puede manipular)."""
    destino = tmp_path / "cases" / caso_base.name
    shutil.copytree(caso_base, destino)
    make_writable(destino)
    return destino


def _abrir(caso: Path) -> CaseSession:
    return CaseService(caso.parent).open_case(caso, ACTOR)


def _custodia(caso: Path, accion: CustodyAction) -> list[dict[str, Any]]:
    with _abrir(caso) as s:
        return [e.details for e in s.custody_events() if e.action is accion]


def test_informe_completo_html_y_pdf(caso: Path) -> None:
    with _abrir(caso) as s:
        res = generate_report(s, ACTOR, "both")
        manifiesto = s.list_evidence()[0].manifest_sha256
    assert res.integrity_ok
    assert [f.format for f in res.files] == ["html", "pdf"]
    for f in res.files:
        assert f.path.parent == caso / "reports"
        assert re.fullmatch(r"AFA-DEMO-\d{14}_\d{8}T\d{6}Z\.(html|pdf)", f.path.name)

    html = res.path("html").read_text(encoding="utf-8")
    for i, (clave, titulo) in enumerate(SECTION_TITLES, start=1):
        assert f'id="s{i}-{clave}"' in html
        assert f"{i}. {titulo}" in html
    assert manifiesto in html  # hash agregado de la evidencia
    assert "raw/sms.stdout" in html  # tabla de archivos con hashes
    assert html.count("data:image/svg+xml;base64,") == 5  # gráficos embebidos
    assert "<script" not in html.lower().replace("&lt;script", "")  # sin JS propio
    assert "Integridad verificada antes de generar el informe" in html
    assert "ADVERTENCIA" not in html

    pdf = res.path("pdf").read_bytes()
    assert pdf.startswith(b"%PDF")
    assert res.files[1].pages is not None and res.files[1].pages > 1

    eventos = _custodia(caso, CustodyAction.REPORT_GENERATED)
    assert {e["format"] for e in eventos} == {"html", "pdf"}
    for f, e in zip(res.files, eventos, strict=True):
        assert e["sha256"] == f.sha256
        assert e["file"] == f"reports/{f.path.name}"
        assert e["integrity_ok"] is True and e["custody_chain_valid"] is True
    # la verificación previa quedó registrada antes del informe
    with _abrir(caso) as s:
        acciones = [e.action for e in s.custody_events()]
    i = acciones.index(CustodyAction.REPORT_GENERATED)
    assert acciones[i - 1] is CustodyAction.CUSTODY_VERIFIED
    assert acciones[i - 2] is CustodyAction.INTEGRITY_VERIFIED


def test_pdf_con_las_10_secciones(caso: Path, tmp_path: Path) -> None:
    with _abrir(caso) as s:
        ctx = build_context(s, verify_before_report(s, ACTOR), ACTOR)
    info = write_pdf(ctx, tmp_path / "x.pdf")
    assert info.headings == TITULOS
    assert info.pages > 10
    datos = (tmp_path / "x.pdf").read_bytes()
    assert datos.startswith(b"%PDF") and datos.rstrip().endswith(b"%%EOF")
    assert datos.count(b"/Type /Page\n") + datos.count(b"/Type /Page ") >= info.pages - 1


def test_mismo_contexto_en_ambos_formatos(caso: Path) -> None:
    with _abrir(caso) as s:
        ctx = build_context(s, verify_before_report(s, ACTOR), ACTOR)
    assert [s.title for s in ctx.sections] == [t for _k, t in SECTION_TITLES]
    html = render_html(ctx)
    hallazgos = [b for s in ctx.sections for b in s.blocks if b.type == "finding"]
    assert len(hallazgos) == 50
    for h in hallazgos:
        assert h.finding_id in html
    certezas = {h.certainty_label for h in hallazgos}
    assert certezas <= {"Hecho", "Inferencia", "Sospecha"}


def test_sms_malicioso_escapado(caso: Path) -> None:
    with _abrir(caso) as s:
        ctx = build_context(s, verify_before_report(s, ACTOR), ACTOR)
    html = render_html(ctx)
    assert "<script>alert" not in html
    assert "<img src=x" not in html
    assert (
        "&lt;script&gt;alert(&#39;AFA&#39;)&lt;/script&gt;&lt;img src=x onerror=alert(1)&gt;"
        in html
    )
    assert "Content-Security-Policy" in html
    # PDF: el texto se escapa antes de pasar a Paragraph
    assert txt("<b>x</b> & <script>") == "&lt;b&gt;x&lt;/b&gt; &amp; &lt;script&gt;"
    assert txt("a\nb\x00") == "a<br/>b?"


def test_otp_y_enlaces_enmascarados(caso: Path) -> None:
    with _abrir(caso) as s:
        ctx = build_context(s, verify_before_report(s, ACTOR), ACTOR)
    html = render_html(ctx)
    assert "[enlace: bit.ly]" in html
    assert "••••••" in html
    assert not re.search(r"bit\.ly/\w+", html)
    assert not re.search(r"(?i)c[oó]digo[^<]{0,40}\b\d{6}\b", html)


def test_mask_text() -> None:
    assert mask_text("Tu código es 123456") == "Tu código es ••••••"
    assert mask_text("Visita https://bit.ly/abc o www.example.com/x") == (
        "Visita [enlace: bit.ly] o [enlace: example.com]"
    )
    assert mask_text("Reunión a las 1830 en el portal 1234") == (
        "Reunión a las 1830 en el portal 1234"
    )
    assert mask_text("escribe a ana@example.com") == "escribe a ana@example.com"
    assert mask_text(None) == ""


def test_advertencia_si_falla_la_integridad(caso: Path) -> None:
    raw = next((caso / "evidence").iterdir()) / "raw" / "sms.stdout"
    raw.write_bytes(raw.read_bytes() + b"manipulado\n")
    with _abrir(caso) as s:
        res = generate_report(s, ACTOR, "both")
    assert not res.integrity_ok
    html = res.path("html").read_text(encoding="utf-8")
    assert "ADVERTENCIA DE INTEGRIDAD" in html
    assert "MODIFIED" in html
    assert res.path("pdf").read_bytes().startswith(b"%PDF")
    eventos = _custodia(caso, CustodyAction.REPORT_GENERATED)
    assert all(e["integrity_ok"] is False for e in eventos)
    assert _custodia(caso, CustodyAction.INTEGRITY_FAILED)


def test_advertencia_si_la_cadena_esta_rota(caso: Path) -> None:
    conn = sqlite3.connect(caso / DB_NAME)
    try:
        conn.execute("DROP TRIGGER custody_events_no_update")
        conn.execute("UPDATE custody_events SET actor = 'Impostor' WHERE seq = 2")
        conn.commit()
    finally:
        conn.close()
    with _abrir(caso) as s:
        res = generate_report(s, ACTOR, "html")
    assert res.check is not None and res.check.evidence_ok and not res.check.chain_ok
    html = res.path("html").read_text(encoding="utf-8")
    assert "ADVERTENCIA DE CUSTODIA" in html
    assert "ROTA en el evento 2" in html


def test_caso_sin_analisis_no_inventa(tmp_path: Path) -> None:
    servicio = CaseService(tmp_path / "cases")
    with servicio.create_case(
        case_number="AFA-VACIO-1",
        name="Caso vacío",
        investigator=ACTOR,
        evidence_type=EvidenceType.OTHER,
    ) as s:
        res = generate_report(s, ACTOR, "both")
    html = res.path("html").read_text(encoding="utf-8")
    for i, (clave, _t) in enumerate(SECTION_TITLES, start=1):
        assert f'id="s{i}-{clave}"' in html
    assert "No disponible" in html
    assert "El caso no tiene evidencias registradas." in html
    assert res.files[1].pages and res.files[1].pages > 1


def test_listado_detecta_informe_modificado(caso: Path) -> None:
    with _abrir(caso) as s:
        res = generate_report(s, ACTOR, "html")
        assert [r["status"] for r in list_reports(s)] == ["OK"]
        res.path("html").write_text("alterado", encoding="utf-8")
        assert [r["status"] for r in list_reports(s)] == ["MODIFICADO"]
        res.path("html").unlink()
        assert [r["status"] for r in list_reports(s)] == ["FALTA"]


def test_formatos() -> None:
    assert normalize_formats("both") == ("html", "pdf")
    assert normalize_formats(["pdf", "html", "pdf"]) == ("pdf", "html")
    with pytest.raises(AFAError):
        normalize_formats("docx")
    with pytest.raises(AFAError):
        normalize_formats([])


def test_graficos_sin_datos_y_con_datos() -> None:
    vacio = ChartData(key="x", title="Vacío", kind="bar", categories=[], series={"a": []})
    assert vacio.empty
    assert chart_drawing(vacio).contents
    pastel = ChartData(
        key="p", title="Origen", kind="pie", categories=["A", "B"], series={"n": [3.0, 0.0]}
    )
    assert chart_svg_base64(pastel)
    barras = ChartData(
        key="b",
        title="Horas",
        kind="bar",
        categories=[f"{h:02d}" for h in range(60)],
        series={"x": [float(h) for h in range(60)], "y": [1.0] * 60},
    )
    assert chart_svg_base64(barras)


def test_cli_report(caso: Path, capsys: pytest.CaptureFixture[str]) -> None:
    codigo = cli_main(["--json", "report", str(caso), "--investigator", ACTOR, "--format", "html"])
    assert codigo == 0
    salida = capsys.readouterr().out
    assert '"integrity": "OK"' in salida
    assert len(list((caso / "reports").glob("*.html"))) == 1


def test_pdf_celda_mas_alta_que_una_pagina(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from afa.reporting.context import ReportContext, Section, Table

    permisos = ", ".join(f"android.permission.PERMISO_{i}" for i in range(2500))
    secciones = [
        Section(
            number=i,
            key=k,
            title=t,
            blocks=[Table(headers=["Paquete", "Permisos"], rows=[["com.demo", permisos]])]
            if i == 10
            else [],
        )
        for i, (k, t) in enumerate(SECTION_TITLES, start=1)
    ]
    ctx = ReportContext(
        case_number="AFA-T-1",
        case_name="Prueba",
        investigator=ACTOR,
        generated_utc=datetime.now(UTC),
        generated_by=ACTOR,
        afa_version="0",
        device_timezone="UTC",
        integrity_ok=True,
        chain_valid=True,
        sections=secciones,
    )
    info = write_pdf(ctx, tmp_path / "alto.pdf")
    assert info.headings == TITULOS
    assert info.pages > 13


def test_pdf_resume_anexos_y_html_completo(caso: Path) -> None:
    from afa.reporting.context import ANNEX_SUMMARY_ROWS, summarize_annexes

    with _abrir(caso) as s:
        ctx = build_context(s, verify_before_report(s, ACTOR), ACTOR)
        resumen = summarize_annexes(ctx)
        largas = [
            (len(a.rows), len(b.rows), b.note)
            for a, b in zip(ctx.sections[9].blocks, resumen.sections[9].blocks, strict=True)
            if a.type == "table" and b.type == "table" and len(a.rows) > ANNEX_SUMMARY_ROWS
        ]
        assert largas  # SMS, llamadas, apps, contactos y línea temporal
        for total, mostradas, nota in largas:
            assert mostradas == ANNEX_SUMMARY_ROWS
            assert f"{ANNEX_SUMMARY_ROWS} de {total} filas" in nota
        assert resumen.sections[:9] == ctx.sections[:9]  # el cuerpo no cambia

        res = generate_report(s, ACTOR, "both")
        completo = generate_report(s, ACTOR, "pdf", annex="full")
        with pytest.raises(AFAError):
            generate_report(s, ACTOR, "pdf", annex="nada")
    html = res.path("html").read_text(encoding="utf-8")
    assert "Resumen: se muestran" not in html  # el HTML siempre es completo
    assert completo.files[0].pages is not None and res.files[1].pages is not None
    assert completo.files[0].pages > res.files[1].pages
    modos = [(e["format"], e["annex"]) for e in _custodia(caso, CustodyAction.REPORT_GENERATED)]
    assert modos == [("html", "full"), ("pdf", "summary"), ("pdf", "full")]


RAROS = "← ✓ € — Привет Ελληνικά"


def test_fuente_pdf_y_glifos_poco_comunes(tmp_path: Path) -> None:
    from afa.reporting.pdf_fonts import register_fonts

    fuentes = register_fonts()
    faltan = fuentes.missing_glyphs(RAROS)
    # Bitstream Vera no tiene flechas, ✓, cirílico ni griego; DejaVu Sans sí.
    if "DejaVu" in fuentes.origin:
        assert faltan == set()
    else:
        assert "←" in faltan and "П" in faltan
    assert "á" not in fuentes.missing_glyphs("áéíóúñÁÉÍÓÚÑ¿¡ü")


def test_pdf_avisa_de_glifos_que_faltan(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from afa.reporting.context import Para, ReportContext, Section

    ctx = ReportContext(
        case_number="AFA-T-2",
        case_name=f"Glifos {RAROS}",
        investigator=ACTOR,
        generated_utc=datetime.now(UTC),
        generated_by=ACTOR,
        afa_version="0",
        device_timezone="UTC",
        integrity_ok=True,
        chain_valid=True,
        sections=[
            Section(number=i, key=k, title=t, blocks=[Para(text=RAROS)])
            for i, (k, t) in enumerate(SECTION_TITLES, start=1)
        ],
    )
    info = write_pdf(ctx, tmp_path / "glifos.pdf")
    if "DejaVu" in info.font:
        assert info.missing_glyphs == 0
    else:
        assert info.missing_glyphs > 0
