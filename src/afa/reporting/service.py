"""Servicio de informes: verificación previa, generación HTML/PDF, hash y custodia."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from afa.core.case_service import CaseSession, safe_name
from afa.core.errors import AFAError
from afa.core.models import CustodyAction
from afa.integrity.hashing import hash_file
from afa.reporting.builder import PreReportCheck, build_context, verify_before_report
from afa.reporting.context import ANNEX_MODES, ReportContext, summarize_annexes
from afa.reporting.html_report import write_html
from afa.reporting.pdf_report import write_pdf

FORMATS = ("html", "pdf")
Progress = Callable[[int, int, str], None]


@dataclass(frozen=True)
class ReportFile:
    format: str
    path: Path
    sha256: str
    size: int
    pages: int | None = None


@dataclass
class ReportResult:
    files: list[ReportFile] = field(default_factory=list)
    check: PreReportCheck | None = None
    context: ReportContext | None = None

    @property
    def integrity_ok(self) -> bool:
        return self.check is not None and self.check.ok

    def path(self, formato: str) -> Path:
        return next(f.path for f in self.files if f.format == formato)


def normalize_formats(formato: str | Iterable[str]) -> tuple[str, ...]:
    """``"both"`` → ``("html", "pdf")``; valida los formatos pedidos."""
    pedidos = [formato] if isinstance(formato, str) else list(formato)
    salida: list[str] = []
    for f in pedidos:
        for x in FORMATS if f == "both" else (f,):
            if x not in FORMATS:
                raise AFAError(f"Formato de informe no soportado: {x}")
            if x not in salida:
                salida.append(x)
    if not salida:
        raise AFAError("Indique al menos un formato de informe")
    return tuple(salida)


def generate_report(
    session: CaseSession,
    actor: str,
    formats: str | Iterable[str] = "both",
    progress: Progress | None = None,
    annex: str = "summary",
) -> ReportResult:
    """Genera el informe del caso en ``<caso>/reports/<número>_<AAAAMMDDTHHMMSSZ>.<ext>``.

    Antes de generar se re-verifican las evidencias y la cadena de custodia; si algo no
    es correcto el informe se genera igualmente con una advertencia destacada. El
    SHA-256 de cada archivo se registra en la custodia como ``REPORT_GENERATED``.
    """
    formatos = normalize_formats(formats)
    if annex not in ANNEX_MODES:
        raise AFAError(f"Modo de anexos no soportado: {annex} (use summary o full)")
    total = len(formatos) + 2

    def paso(i: int, texto: str) -> None:
        if progress:
            progress(i, total, texto)

    paso(0, "verificando integridad y cadena de custodia")
    check = verify_before_report(session, actor)
    generado = datetime.now(UTC).replace(microsecond=0)
    paso(1, "preparando el contenido del informe")
    ctx = build_context(session, check, actor, generado)
    carpeta = session.case_dir / "reports"
    carpeta.mkdir(exist_ok=True)
    base = f"{safe_name(session.case.case_number)}_{generado.strftime('%Y%m%dT%H%M%SZ')}"
    resultado = ReportResult(check=check, context=ctx)
    for i, formato in enumerate(formatos, start=2):
        paso(i, f"generando informe {formato.upper()}")
        destino = carpeta / f"{base}.{formato}"
        if destino.exists():
            raise AFAError(f"Ya existe el informe {destino.name}; no se sobrescribe")
        paginas: int | None = None
        if formato == "html":
            write_html(ctx, destino)
        else:
            # El PDF resume los anexos por defecto; el HTML siempre los lleva completos.
            contenido_pdf = summarize_annexes(ctx) if annex == "summary" else ctx
            paginas = write_pdf(contenido_pdf, destino).pages
        hashes = hash_file(destino)
        archivo = ReportFile(formato, destino, hashes.sha256, hashes.size, paginas)
        resultado.files.append(archivo)
        session.record(
            actor,
            CustodyAction.REPORT_GENERATED,
            None,
            {
                "format": formato,
                "file": destino.relative_to(session.case_dir).as_posix(),
                "sha256": hashes.sha256,
                "md5": hashes.md5,
                "sha1": hashes.sha1,
                "size": hashes.size,
                "pages": paginas,
                "annex": "full" if formato == "html" else annex,
                "generated_utc": generado.isoformat().replace("+00:00", "Z"),
                "integrity_ok": check.evidence_ok,
                "custody_chain_valid": check.chain_ok,
                "sections": len(ctx.sections),
            },
        )
        session.log.info(
            "Informe %s generado: %s (SHA-256 %s)", formato, destino.name, hashes.sha256
        )
    paso(total, "informe generado")
    return resultado


def list_reports(session: CaseSession) -> list[dict[str, object]]:
    """Informes registrados en la custodia (más recientes primero), con su estado actual."""
    salida: list[dict[str, object]] = []
    for e in session.custody_events():
        if e.action is not CustodyAction.REPORT_GENERATED:
            continue
        ruta = session.case_dir / str(e.details.get("file", ""))
        actual = hash_file(ruta).sha256 if ruta.is_file() else None
        salida.append(
            {
                "seq": e.seq,
                "timestamp_utc": e.timestamp_utc,
                "actor": e.actor,
                "format": e.details.get("format"),
                "path": ruta,
                "sha256": e.details.get("sha256"),
                "size": e.details.get("size"),
                "integrity_ok": e.details.get("integrity_ok"),
                "status": "OK"
                if actual == e.details.get("sha256")
                else ("FALTA" if actual is None else "MODIFICADO"),
            }
        )
    salida.reverse()
    return salida
