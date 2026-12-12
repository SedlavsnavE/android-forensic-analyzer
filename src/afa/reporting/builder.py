"""Construcción del :class:`ReportContext` a partir de la base de datos del caso.

Solo se usan datos registrados en el caso (base de datos, manifiestos y metadatos de
adquisición sellados). Lo que no se obtuvo se muestra como «No disponible» con su
motivo, y cada resultado indica su grado de certeza (hecho, inferencia o sospecha).
"""

import json
import platform
import shlex
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, tzinfo
from importlib import metadata
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import afa
from afa.analysis.dataset import CaseDataset
from afa.analysis.findings import SEVERITY_ORDER, Finding, Severity
from afa.analysis.patterns import mask_text
from afa.analysis.statistics import Statistics
from afa.analysis.timeline import TimelineEvent, TimelineKind
from afa.core.analysis_service import (
    latest_analysis_id,
    latest_parse_runs,
    load_analysis_summary,
    load_dataset,
    load_findings,
    load_timeline,
)
from afa.core.case_service import CaseSession
from afa.core.config import parse_iso_utc
from afa.core.errors import AFAError, IntegrityError
from afa.core.models import (
    Certainty,
    ChainVerification,
    CustodyAction,
    CustodyEvent,
    Evidence,
    EvidenceType,
    VerificationReport,
    VerificationStatus,
)
from afa.integrity.hashing import hash_file
from afa.integrity.manifest import MANIFEST_NAME, Manifest, read_manifest
from afa.parsers.models import CallType, DeviceInfo, InstalledApp
from afa.reporting.context import (
    SECTION_TITLES,
    Block,
    Bullets,
    ChartData,
    FindingBlock,
    Heading,
    KeyValues,
    Para,
    ReportContext,
    Section,
    SupportRow,
    Table,
)

# --- etiquetas ------------------------------------------------------------------------
SEVERITY_LABELS = {
    Severity.HIGH: "Alta",
    Severity.MEDIUM: "Media",
    Severity.LOW: "Baja",
    Severity.INFO: "Informativa",
}
SEVERITY_COLORS = {
    Severity.HIGH: "#c62f3b",
    Severity.MEDIUM: "#d98a1c",
    Severity.LOW: "#c9b52a",
    Severity.INFO: "#3d85c6",
}
CERTAINTY_LABELS = {
    Certainty.FACT: "Hecho",
    Certainty.INFERENCE: "Inferencia",
    Certainty.SUSPICION: "Sospecha",
}
EVIDENCE_TYPES = {
    EvidenceType.ANDROID_ADB_LOGICAL: "Adquisición lógica en vivo por ADB (AFA)",
    EvidenceType.ANDROIDQF_EXTRACTION: "Extracción AndroidQF",
    EvidenceType.FILESYSTEM_EXTRACTION: "Importación de extracción del sistema de archivos",
    EvidenceType.ANDROID_BACKUP: "Copia de seguridad de Android",
    EvidenceType.OTHER: "Otra / importación",
}
CALL_TYPES = {
    "INCOMING": "Entrantes",
    "OUTGOING": "Salientes",
    "MISSED": "Perdidas",
    "VOICEMAIL": "Buzón de voz",
    "REJECTED": "Rechazadas",
    "BLOCKED": "Bloqueadas",
    "ANSWERED_EXTERNALLY": "Atendidas en otro dispositivo",
    "UNKNOWN": "Desconocido",
}
SMS_DIRECTIONS = {
    "RECEIVED": "Recibidos",
    "SENT": "Enviados",
    "DRAFT": "Borradores",
    "OUTBOX": "Bandeja de salida",
    "FAILED": "Fallidos",
    "QUEUED": "En cola",
    "UNKNOWN": "Desconocido",
}
APP_ORIGINS = {
    "play_store": "Play Store",
    "other_installer": "Otro instalador",
    "unknown_installer": "Sin instalador registrado",
    "system": "Sistema",
}
TIMELINE_KINDS = {
    TimelineKind.CALL: "Llamada",
    TimelineKind.SMS: "SMS",
    TimelineKind.APP_INSTALL: "Instalación",
    TimelineKind.APP_UPDATE: "Actualización",
    TimelineKind.ACQUISITION: "Adquisición",
    TimelineKind.CUSTODY: "Custodia",
}
LIMITATION_RULES = frozenset({"sms_sin_enviados_en_proveedor"})
CHART_COLORS = ("#3d85c6", "#3c9d6e", "#d98a1c", "#9c5fb5", "#c62f3b", "#6b7280")
MAX_BODY = 1000
MAX_DETAILS = 400
NO_DISPONIBLE = "No disponible"


# --- verificación previa ----------------------------------------------------------------
@dataclass
class PreReportCheck:
    """Resultado de la verificación de integridad y custodia previa al informe."""

    verified_utc: datetime
    reports: dict[str, VerificationReport] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    chain: ChainVerification | None = None

    @property
    def evidence_ok(self) -> bool:
        return not self.errors and all(r.ok for r in self.reports.values())

    @property
    def chain_ok(self) -> bool:
        return self.chain is not None and self.chain.valid

    @property
    def ok(self) -> bool:
        return self.evidence_ok and self.chain_ok


def verify_before_report(session: CaseSession, actor: str) -> PreReportCheck:
    """Re-verifica todas las evidencias y la cadena de custodia (regla 2 de CLAUDE.md).

    Nunca lanza por un fallo de integridad: el informe se genera igualmente, con una
    advertencia destacada.
    """
    check = PreReportCheck(verified_utc=datetime.now(UTC))
    for ev in session.list_evidence():
        try:
            check.reports[ev.evidence_id] = session.verify_evidence(ev.evidence_id, actor)
        except (IntegrityError, OSError) as exc:
            check.errors[ev.evidence_id] = str(exc)
    check.chain = session.verify_custody(actor)
    return check


# --- utilidades -------------------------------------------------------------------------
def fmt_dt(valor: datetime | str | None) -> str:
    if valor is None or valor == "":
        return ""
    if isinstance(valor, str):
        try:
            momento = parse_iso_utc(valor)
        except ValueError:
            return valor
    else:
        momento = valor
    return momento.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


def fmt_size(n: int | None) -> str:
    if n is None:
        return NO_DISPONIBLE
    if n < 1024:
        return f"{n} B"
    tam = float(n)
    for unidad in ("KB", "MB", "GB", "TB"):
        tam /= 1024
        if tam < 1024 or unidad == "TB":
            return f"{tam:.1f} {unidad}"
    return f"{n} B"  # pragma: no cover


def fmt_duration(segundos: float | None) -> str:
    if segundos is None:
        return NO_DISPONIBLE
    s = int(segundos)
    h, resto = divmod(s, 3600)
    m, s = divmod(resto, 60)
    return f"{h} h {m:02d} min {s:02d} s" if h else f"{m} min {s:02d} s"


def cortar(texto: str, limite: int) -> str:
    if len(texto) <= limite:
        return texto
    return f"{texto[:limite]}… [recortado: {len(texto)} caracteres en total]"


def short(evidence_id: str | None) -> str:
    return (evidence_id or "")[:8]


def no_disponible(motivo: str) -> str:
    return f"{NO_DISPONIBLE} ({motivo})"


def _version(paquete: str) -> str:
    try:
        return metadata.version(paquete)
    except metadata.PackageNotFoundError:
        return NO_DISPONIBLE


def _detalle(valor: Any) -> str:
    if isinstance(valor, str):
        return valor
    return json.dumps(valor, ensure_ascii=False, sort_keys=True, default=str)


# --- datos crudos del caso --------------------------------------------------------------
@dataclass
class _EvidenciaDatos:
    evidence: Evidence
    root: Path
    manifest: Manifest | None
    manifest_error: str | None
    acquisition: dict[str, Any] | None
    metas: list[dict[str, Any]]
    manifest_file_sha256: str


def _leer_json(ruta: Path) -> dict[str, Any] | None:
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return datos if isinstance(datos, dict) else None


def _evidencias(session: CaseSession) -> list[_EvidenciaDatos]:
    salida: list[_EvidenciaDatos] = []
    for ev in session.list_evidence():
        raiz = session.evidence_root(ev)
        manifiesto: Manifest | None = None
        error: str | None = None
        try:
            manifiesto = read_manifest(raiz / MANIFEST_NAME)
        except (IntegrityError, OSError) as exc:
            error = str(exc)
        adquisicion: dict[str, Any] | None = None
        metas: list[dict[str, Any]] = []
        if manifiesto is not None:
            for f in manifiesto.files:
                nombre = f.path.rsplit("/", 1)[-1]
                if nombre == "acquisition.json" and adquisicion is None:
                    datos = _leer_json(raiz / f.path)
                    # Solo el metadato de AFA (schema_version + method); AndroidQF usa otro.
                    if datos and "method" in datos:
                        adquisicion = datos
                elif nombre.endswith(".meta.json"):
                    datos = _leer_json(raiz / f.path)
                    if datos and "command" in datos:
                        metas.append(datos)
        ruta_m = raiz / MANIFEST_NAME
        sha_m = hash_file(ruta_m).sha256 if ruta_m.is_file() else no_disponible("no existe")
        salida.append(_EvidenciaDatos(ev, raiz, manifiesto, error, adquisicion, metas, sha_m))
    return salida


def _device_info(session: CaseSession) -> DeviceInfo | None:
    """Combina los ``DeviceInfo`` de la última ejecución de parseo de cada evidencia."""
    runs = latest_parse_runs(session.db)
    if not runs:
        return None
    marcas = ",".join("?" * len(runs))
    registros = [
        DeviceInfo.model_validate_json(f[0])
        for f in session.db.execute(
            f"SELECT data FROM artifact_records WHERE kind = 'device_info' "  # noqa: S608
            f"AND run_id IN ({marcas}) ORDER BY record_id",
            list(runs.values()),
        )
    ]
    if not registros:
        return None
    combinado: dict[str, Any] = {}
    no_disp: dict[str, str] = {}
    for r in registros:
        for campo, valor in r.model_dump(exclude={"raw", "notes", "unavailable"}).items():
            if combinado.get(campo) in (None, "") and valor not in (None, ""):
                combinado[campo] = valor
        no_disp.update({k: v for k, v in r.unavailable.items() if k not in no_disp})
    no_disp = {k: v for k, v in no_disp.items() if combinado.get(k) in (None, "")}
    return DeviceInfo.model_validate({**combinado, "unavailable": no_disp})


@dataclass
class _Analisis:
    dataset: CaseDataset | None = None
    statistics: Statistics | None = None
    findings: list[Finding] = field(default_factory=list)
    timeline: list[TimelineEvent] = field(default_factory=list)
    analysis_id: int | None = None
    analysis_utc: str = ""
    missing: str = ""


def _analisis(session: CaseSession) -> _Analisis:
    datos = _Analisis()
    try:
        datos.dataset, _ = load_dataset(session)
    except AFAError as exc:
        datos.missing = str(exc)
        return datos
    datos.analysis_id = latest_analysis_id(session)
    if datos.analysis_id is None:
        datos.missing = "el caso no tiene análisis: ejecute 'afa-cli analyze'"
        return datos
    resumen = load_analysis_summary(session, datos.analysis_id)
    datos.statistics = Statistics.model_validate(resumen["statistics"])
    datos.findings = load_findings(session, datos.analysis_id)
    datos.timeline = load_timeline(session, analysis_id=datos.analysis_id)
    fila = session.db.execute(
        "SELECT finished_utc FROM analysis_runs WHERE analysis_id = ?", (datos.analysis_id,)
    ).fetchone()
    datos.analysis_utc = str(fila[0]) if fila and fila[0] else ""
    return datos


# --- constructor ------------------------------------------------------------------------
class _Constructor:
    def __init__(
        self, session: CaseSession, check: PreReportCheck, actor: str, generated: datetime
    ) -> None:
        self.s = session
        self.check = check
        self.actor = actor
        self.generated = generated
        self.case = session.case
        self.evs = _evidencias(session)
        self.custodia: list[CustodyEvent] = session.custody_events()
        self.device = _device_info(session)
        self.a = _analisis(session)
        self.tz_nombre = (
            self.a.dataset.timezone_name if self.a.dataset and self.a.dataset.timezone_name else ""
        )
        self.tz: tzinfo = UTC
        if self.tz_nombre:
            try:
                self.tz = ZoneInfo(self.tz_nombre)
            except (ZoneInfoNotFoundError, ValueError):
                self.tz_nombre = ""

    # utilidades dependientes del caso
    def local(self, valor: datetime | None) -> str:
        if valor is None:
            return ""
        return valor.astimezone(self.tz).strftime("%Y-%m-%d %H:%M:%S")

    @property
    def zona_texto(self) -> str:
        if self.tz_nombre:
            return self.tz_nombre
        return "UTC (zona del dispositivo no disponible; se supone UTC)"

    def sin_analisis(self) -> Para:
        return Para(
            text=f"{NO_DISPONIBLE}: {self.a.missing or 'sin datos de análisis'}.",
            style="warning",
        )

    # --- secciones ------------------------------------------------------------------
    def build(self) -> ReportContext:
        cuerpos = [
            self.s1_caso(),
            self.s2_evidencia(),
            self.s3_integridad(),
            self.s4_metodologia(),
            self.s5_herramientas(),
            self.s6_resultados(),
            self.s7_hallazgos(),
            self.s8_graficos(),
            self.s9_conclusiones(),
            self.s10_anexos(),
        ]
        secciones = [
            Section(number=i, key=clave, title=titulo, blocks=bloques)
            for i, ((clave, titulo), bloques) in enumerate(
                zip(SECTION_TITLES, cuerpos, strict=True), start=1
            )
        ]
        return ReportContext(
            case_number=self.case.case_number,
            case_name=self.case.name,
            investigator=self.case.investigator,
            generated_utc=self.generated,
            generated_by=self.actor,
            afa_version=afa.__version__,
            device_timezone=self.zona_texto,
            integrity_ok=self.check.evidence_ok,
            chain_valid=self.check.chain_ok,
            warnings=self.advertencias(),
            sections=secciones,
        )

    def advertencias(self) -> list[str]:
        avisos: list[str] = []
        if not self.check.evidence_ok:
            malas = [short(k) for k, r in self.check.reports.items() if not r.ok]
            malas += [short(k) for k in self.check.errors]
            avisos.append(
                "ADVERTENCIA DE INTEGRIDAD: la verificación previa al informe detectó "
                f"diferencias con el manifiesto sellado en la(s) evidencia(s) {', '.join(malas)}. "
                "Los resultados no pueden considerarse fiables hasta aclarar el motivo "
                "(ver sección 3)."
            )
        if not self.check.chain_ok:
            c = self.check.chain
            motivo = f" en el evento {c.first_invalid_seq}: {c.reason}" if c else ""
            avisos.append(
                "ADVERTENCIA DE CUSTODIA: la cadena de custodia encadenada por hash no es "
                f"válida{motivo}. El registro de operaciones puede haber sido alterado."
            )
        if not self.evs:
            avisos.append("El caso no tiene evidencias registradas.")
        if self.a.missing:
            avisos.append(f"Resultados incompletos: {self.a.missing}.")
        return avisos

    def s1_caso(self) -> list[Block]:
        c = self.case
        return [
            KeyValues(
                rows=[
                    ("Número de caso", c.case_number),
                    ("Nombre del caso", c.name),
                    ("Investigador", c.investigator),
                    ("Fecha del análisis", c.analysis_date.isoformat()),
                    ("Tipo de evidencia", EVIDENCE_TYPES.get(c.evidence_type, c.evidence_type)),
                    ("Descripción", c.description or "Sin descripción registrada."),
                    ("Observaciones", c.observations or "Sin observaciones registradas."),
                    ("Caso creado (UTC)", fmt_dt(c.created_utc)),
                    ("Informe generado (UTC)", fmt_dt(self.generated)),
                    ("Informe generado por", self.actor),
                    ("Zona horaria del dispositivo", self.zona_texto),
                ]
            ),
            Para(
                text="Todas las fechas del informe se expresan en UTC. Cuando se indica la "
                "hora local, corresponde a la zona horaria del dispositivo.",
                style="note",
            ),
        ]

    def s2_evidencia(self) -> list[Block]:
        d = self.device
        bloques: list[Block] = []
        filas: list[tuple[str, str]] = []

        def campo(etiqueta: str, valor: object, clave: str) -> None:
            if valor not in (None, ""):
                filas.append((etiqueta, str(valor)))
                return
            motivo = (d.unavailable.get(clave) if d else None) or "no obtenido en la adquisición"
            filas.append((etiqueta, no_disponible(motivo)))

        campo("Marca", d.brand if d else None, "brand")
        campo("Fabricante", d.manufacturer if d else None, "manufacturer")
        campo("Modelo", d.model if d else None, "model")
        campo("Dispositivo (código)", d.device if d else None, "device")
        campo("Número de serie (ADB)", d.serial if d else None, "serial")
        version = None
        if d and d.android_version:
            version = d.android_version + (f" (SDK {d.sdk})" if d.sdk else "")
        campo("Versión de Android", version, "android_version")
        campo("Nombre del dispositivo", d.device_name if d else None, "device_name")
        almacenamiento = None
        if d and d.storage_total_bytes:
            almacenamiento = f"{fmt_size(d.storage_total_bytes)} en /data"
            if d.storage_available_bytes is not None:
                almacenamiento += f" ({fmt_size(d.storage_available_bytes)} disponibles)"
        campo("Capacidad de almacenamiento", almacenamiento, "storage_total_bytes")
        apps = None
        if self.a.dataset and self.a.dataset.apps:
            todas = [a.record for a in self.a.dataset.apps]
            sistema = sum(1 for a in todas if a.is_system)
            apps = f"{len(todas)} ({sistema} del sistema, {len(todas) - sistema} de terceros)"
        elif d and d.installed_apps is not None:
            apps = str(d.installed_apps)
        campo("Aplicaciones instaladas", apps, "installed_apps")
        adq = [e for e in self.evs if e.acquisition]
        if adq:
            ident = adq[0].acquisition.get("identification", {}) if adq[0].acquisition else {}
            momento = adq[0].evidence.acquired_utc
            filas.append(
                (
                    "Fecha y hora de adquisición",
                    f"{fmt_dt(momento)} UTC ({self.local(momento)} local)",
                )
            )
            desfase = ident.get("clock_skew_seconds") if isinstance(ident, dict) else None
            if isinstance(desfase, int | float):
                filas.append(
                    (
                        "Desfase reloj dispositivo/equipo",
                        f"{desfase:+.0f} s ({fmt_duration(abs(desfase))})",
                    )
                )
        elif self.evs:
            momento = min(e.evidence.acquired_utc for e in self.evs)
            filas.append(("Fecha y hora de adquisición", f"{fmt_dt(momento)} UTC"))
        filas.append(
            (
                "Modalidad",
                "; ".join(
                    sorted({EVIDENCE_TYPES.get(e.evidence.evidence_type, "") for e in self.evs})
                )
                or NO_DISPONIBLE,
            )
        )
        bloques.append(KeyValues(rows=filas))
        if d is None:
            bloques.append(
                Para(
                    text="La identificación del dispositivo no está disponible porque las "
                    "evidencias no se han parseado.",
                    style="warning",
                )
            )
        bloques.append(
            Table(
                title="Evidencias registradas en el caso",
                headers=[
                    "ID",
                    "Etiqueta",
                    "Modalidad",
                    "Origen",
                    "Adquirida (UTC)",
                    "Archivos",
                    "Tamaño",
                ],
                rows=[
                    [
                        short(e.evidence.evidence_id),
                        e.evidence.label,
                        EVIDENCE_TYPES.get(e.evidence.evidence_type, e.evidence.evidence_type),
                        e.evidence.original_path,
                        fmt_dt(e.evidence.acquired_utc),
                        str(e.evidence.file_count),
                        fmt_size(e.evidence.total_size),
                    ]
                    for e in self.evs
                ],
                widths=[1, 3.2, 2.4, 2.2, 2, 1, 1.2],
                empty="El caso no tiene evidencias registradas.",
            )
        )
        return bloques

    def s3_integridad(self) -> list[Block]:
        ch = self.check
        bloques: list[Block] = []
        if ch.ok:
            bloques.append(
                Para(
                    text="Verificación previa al informe correcta: todos los archivos coinciden "
                    "con su manifiesto sellado y la cadena de custodia es válida.",
                    style="ok",
                )
            )
        else:
            bloques.extend(Para(text=a, style="warning") for a in self.advertencias()[:2])
        cadena = ch.chain
        if cadena is None:
            estado_cadena = NO_DISPONIBLE
        elif cadena.valid:
            estado_cadena = f"Válida ({cadena.event_count} eventos encadenados por SHA-256)"
        else:
            estado_cadena = f"ROTA en el evento {cadena.first_invalid_seq}: {cadena.reason}"
        bloques.append(
            KeyValues(
                rows=[
                    ("Verificación previa al informe (UTC)", fmt_dt(ch.verified_utc)),
                    ("Resultado de las evidencias", "OK" if ch.evidence_ok else "CON DIFERENCIAS"),
                    ("Cadena de custodia", estado_cadena),
                    ("Algoritmos", "SHA-256 (principal); MD5 y SHA-1 complementarios"),
                ]
            )
        )
        filas_ev: list[list[str]] = []
        for e in self.evs:
            rep = ch.reports.get(e.evidence.evidence_id)
            error = ch.errors.get(e.evidence.evidence_id)
            if rep:
                resultado = "OK" if rep.ok else "CON DIFERENCIAS"
                if not rep.manifest_intact:
                    resultado += " (manifiesto alterado)"
                conteo = " / ".join(str(rep.count(s)) for s in VerificationStatus)
                verificado = fmt_dt(rep.verified_utc)
            else:
                resultado, conteo, verificado = f"ERROR: {error}", "", ""
            filas_ev.append(
                [
                    short(e.evidence.evidence_id),
                    f"Agregado: {e.evidence.sha256}\n{MANIFEST_NAME}: {e.manifest_file_sha256}",
                    fmt_dt(e.evidence.hashed_utc),
                    verificado,
                    resultado,
                    conteo,
                ]
            )
        bloques.append(
            Table(
                title="Resultado por evidencia",
                headers=[
                    "Evidencia",
                    "SHA-256 (hash agregado y archivo del manifiesto)",
                    "Cálculo (UTC)",
                    "Verificación (UTC)",
                    "Resultado",
                    "OK / MODIFIED / MISSING / UNEXPECTED",
                ],
                rows=filas_ev,
                widths=[1.1, 5.6, 1.5, 1.5, 1.3, 1.5],
                mono=[1],
                empty="Sin evidencias.",
            )
        )
        filas: list[list[str]] = []
        for e in self.evs:
            rep = ch.reports.get(e.evidence.evidence_id)
            estados = {f.path: f for f in rep.files} if rep else {}
            if e.manifest is None:
                filas.append(
                    [
                        short(e.evidence.evidence_id),
                        MANIFEST_NAME,
                        "",
                        e.manifest_error or "",
                        "ERROR",
                    ]
                )
                continue
            for f in e.manifest.files:
                v = estados.get(f.path)
                estado = v.status.value if v else "SIN VERIFICAR"
                if v and v.status is VerificationStatus.MODIFIED and v.actual_sha256:
                    estado += f"\nactual: {v.actual_sha256}"
                filas.append(
                    [
                        short(e.evidence.evidence_id),
                        f.path,
                        fmt_size(f.size),
                        f"SHA-256 {f.sha256}\nMD5 {f.md5}\nSHA-1 {f.sha1}",
                        estado,
                    ]
                )
            for v in estados.values():
                if v.status is VerificationStatus.UNEXPECTED:
                    filas.append(
                        [
                            short(e.evidence.evidence_id),
                            v.path,
                            "",
                            f"SHA-256 {v.actual_sha256 or ''}",
                            "UNEXPECTED",
                        ]
                    )
        bloques.append(
            Table(
                title="Archivos de evidencia y sus hashes",
                headers=["Evidencia", "Archivo", "Tamaño", "Hashes", "Estado"],
                rows=filas,
                widths=[1.1, 2.5, 0.9, 6.5, 1.0],
                mono=[3],
                note="Rutas relativas a la carpeta de cada evidencia. Los hashes se calcularon "
                "al escribir cada archivo y se recalculan antes del parseo, del análisis y "
                "de este informe.",
            )
        )
        return bloques

    def s4_metodologia(self) -> list[Block]:
        tipos = {e.evidence.evidence_type for e in self.evs}
        adquisicion: list[str] = []
        if EvidenceType.ANDROID_ADB_LOGICAL in tipos:
            adquisicion.append(
                "adquisición lógica en vivo mediante ADB, con una lista blanca de comandos de "
                "solo lectura (getprop, settings get, pm list, dumpsys, content query, df)"
            )
        if EvidenceType.ANDROIDQF_EXTRACTION in tipos:
            adquisicion.append(
                "adquisición complementaria con AndroidQF ejecutado como proceso externo en "
                "modo desatendido, verificando su hashes.csv"
            )
        if tipos - {EvidenceType.ANDROID_ADB_LOGICAL, EvidenceType.ANDROIDQF_EXTRACTION}:
            adquisicion.append(
                "importación de una extracción existente, copiada a la carpeta del caso y "
                "verificada contra el origen"
            )
        texto = "; ".join(adquisicion) or "sin adquisiciones registradas"
        return [
            Para(
                text=f"Tipo de adquisición: {texto}. No se utilizó acceso root ni se "
                "modificó el dispositivo; la adquisición es lógica, no física."
            ),
            Heading(text="Etapas aplicadas"),
            Bullets(
                items=[
                    "1. Identificación y preparación: registro del caso (§5.1), detección de "
                    "ADB e identificación del dispositivo (§5.2).",
                    "2. Adquisición: ejecución de cada comando y almacenamiento de su salida "
                    "cruda (stdout, stderr, código de retorno, comando y horas UTC).",
                    "3. Preservación: cálculo de SHA-256, MD5 y SHA-1 al escribir cada "
                    "archivo, manifiesto sellado y carpeta raw/ en solo lectura.",
                    "4. Verificación: recálculo de hashes y comprobación de la cadena de "
                    "custodia antes del parseo, del análisis y del informe.",
                    "5. Análisis: parsers por formato con normalización (fechas en UTC, "
                    "teléfonos), estadísticas, cruces, reglas de hallazgos y línea temporal.",
                    "6. Documentación: registro de cada operación en la cadena de custodia "
                    "encadenada por hash e informe técnico cuyo SHA-256 se registra en ella.",
                ]
            ),
            Heading(text="Principios de preservación"),
            Bullets(
                items=[
                    "Se trabaja sobre copias verificadas dentro de la carpeta del caso; los "
                    "originales no se modifican.",
                    "Las bases de datos SQLite se abren en modo de solo lectura e inmutable.",
                    "No se envían al dispositivo comandos que escriban (rm, pm uninstall, "
                    "settings put, input…).",
                    "Los resultados distinguen hechos, inferencias y sospechas; lo que no se "
                    "obtuvo se indica como no disponible con su motivo.",
                ]
            ),
        ]

    def s5_herramientas(self) -> list[Block]:
        adb = sorted(
            {
                str(e.details["adb_version"][0])
                for e in self.custodia
                if e.action is CustodyAction.ACQUISITION_STARTED
                and isinstance(e.details.get("adb_version"), list)
                and e.details["adb_version"]
            }
        )
        androidqf = sorted(
            {
                str(e.details.get("version") or "versión no registrada")
                for e in self.custodia
                if e.action is CustodyAction.TOOL_EXECUTED and e.details.get("tool") == "androidqf"
            }
        )
        formatos = {
            str(f[0]) for f in self.s.db.execute("SELECT DISTINCT format FROM parsed_sources")
        }
        aleapp = any(f.startswith("aleapp") for f in formatos)
        filas = [
            [
                "AFA (Android Forensic Analyzer)",
                afa.__version__,
                "Gestión del caso, adquisición, integridad, parseo, análisis e informe.",
            ],
            [
                "ADB (Android Debug Bridge)",
                "; ".join(adb) if adb else "No utilizado en este caso",
                "Adquisición lógica en vivo (comandos de solo lectura)." if adb else "",
            ],
            [
                "AndroidQF",
                "; ".join(androidqf) if androidqf else "No utilizado en este caso",
                "Adquisición complementaria como proceso externo." if androidqf else "",
            ],
            [
                "ALEAPP",
                "Versión no registrada" if aleapp else "No utilizado en este caso",
                "Importación de su salida TSV." if aleapp else "",
            ],
            ["Python", platform.python_version(), "Entorno de ejecución de AFA."],
        ]
        librerias = [
            [nombre, _version(paquete), uso]
            for nombre, paquete, uso in (
                ("Pydantic", "pydantic", "Modelos de datos validados."),
                ("Jinja2", "Jinja2", "Informe HTML (autoescape)."),
                ("ReportLab", "reportlab", "Informe PDF y gráficos."),
                ("platformdirs", "platformdirs", "Rutas de datos multiplataforma."),
                ("defusedxml", "defusedxml", "Lectura segura de XML."),
            )
        ]
        librerias.append(["SQLite", sqlite3.sqlite_version, "Base de datos del caso."])
        return [
            Table(
                title="Herramientas",
                headers=["Herramienta", "Versión", "Uso en el caso"],
                rows=filas,
                widths=[2.5, 3.5, 4],
            ),
            Table(
                title="Bibliotecas principales",
                headers=["Biblioteca", "Versión", "Uso"],
                rows=librerias,
                widths=[2.5, 3.5, 4],
            ),
            Para(
                text="Las versiones de ADB y AndroidQF son las registradas en la cadena de "
                "custodia durante la adquisición. Sistema del equipo de análisis: "
                f"{platform.system()} {platform.release()}.",
                style="note",
            ),
        ]

    def s6_resultados(self) -> list[Block]:
        ds, st = self.a.dataset, self.a.statistics
        if ds is None or st is None:
            return [self.sin_analisis()]
        b: list[Block] = []
        b.append(Heading(text="Sistema"))

        def valor(campo: str, formato: Any = str) -> str:
            v, _ = ds.system_value(campo)
            return formato(v) if v not in (None, "") else no_disponible("no obtenido")

        def prop(ns: str, clave: str, texto: dict[str, str] | None = None) -> str:
            v = ds.prop_value(ns, clave)
            if v in (None, ""):
                return no_disponible("no obtenido")
            return f"{v} ({texto[v]})" if texto and v in texto else str(v)

        activo = {"1": "activado", "0": "desactivado"}
        b.append(
            KeyValues(
                rows=[
                    ("Parche de seguridad", valor("security_patch")),
                    ("Compilación", valor("build_id")),
                    ("Huella de compilación", valor("build_fingerprint")),
                    ("Zona horaria", valor("timezone")),
                    ("Idioma / región", valor("locale")),
                    ("SELinux", valor("kernel_selinux")),
                    ("Batería", valor("battery_level_percent", lambda v: f"{v} %")),
                    ("Tiempo encendido", valor("uptime_seconds", fmt_duration)),
                    ("Hora del dispositivo (UTC)", valor("device_time_utc", fmt_dt)),
                    (
                        "Depuración USB (adb_enabled)",
                        prop("settings_global", "adb_enabled", activo),
                    ),
                    (
                        "Opciones de desarrollador",
                        prop("settings_global", "development_settings_enabled", activo),
                    ),
                    (
                        "App de SMS predeterminada",
                        prop("settings_secure", "sms_default_application"),
                    ),
                ]
            )
        )
        t = st.totals
        b.append(Heading(text="Contactos"))
        b.append(
            KeyValues(
                rows=[
                    ("Contactos", str(t.get("contacts", 0))),
                    ("Números de teléfono", str(t.get("contact_numbers", 0))),
                    (
                        "Contactos sin actividad (inferencia)",
                        str(st.crossref.get("contacts_without_activity", 0)),
                    ),
                ]
            )
        )
        b.append(Para(text="Listado completo en el Anexo A.", style="note"))

        def tabla_top(titulo: str, filas: Sequence[Any]) -> Table:
            return Table(
                title=titulo,
                headers=["Contacto / número", "En contactos", "Total"],
                rows=[
                    [f.label, "sí" if f.in_contacts else "no (inferencia)", str(f.count)]
                    for f in filas
                ],
                widths=[5, 2, 1],
            )

        b.append(Heading(text="SMS"))
        b.append(
            Table(
                title="SMS por dirección",
                headers=["Dirección", "Mensajes"],
                rows=[[SMS_DIRECTIONS.get(k, k), str(v)] for k, v in st.sms_by_direction.items()]
                + [["Total", str(t.get("sms", 0))]],
                widths=[4, 1],
            )
        )
        b.append(tabla_top("Interlocutores con más SMS", st.top_by_sms))
        b.append(
            Para(
                text="Listado completo (con códigos y enlaces enmascarados) en el Anexo B.",
                style="note",
            )
        )
        b.append(Heading(text="Llamadas"))
        b.append(
            Table(
                title="Llamadas por tipo",
                headers=["Tipo", "Llamadas"],
                rows=[[CALL_TYPES.get(k, k), str(v)] for k, v in st.calls_by_type.items()]
                + [["Total", str(t.get("calls", 0))]],
                widths=[4, 1],
            )
        )
        b.append(
            KeyValues(
                rows=[
                    ("Duración total", fmt_duration(st.call_duration_total_seconds)),
                    (
                        "Duración media (llamadas con duración)",
                        fmt_duration(st.call_duration_mean_seconds),
                    ),
                    ("Llamadas con duración", str(st.calls_with_duration)),
                ]
            )
        )
        b.append(tabla_top("Interlocutores con más llamadas", st.top_by_calls))
        b.append(Para(text="Listado completo en el Anexo C.", style="note"))
        b.append(Heading(text="Aplicaciones"))
        b.append(
            Table(
                title="Aplicaciones por origen",
                headers=["Origen", "Aplicaciones"],
                rows=[[APP_ORIGINS.get(k, k), str(v)] for k, v in st.apps_by_origin.items()]
                + [["Total", str(t.get("apps", 0))]],
                widths=[4, 1],
            )
        )
        fuera = [
            a.record
            for a in ds.apps
            if not a.record.is_system and a.record.installer not in ("com.android.vending",)
        ]
        b.append(
            Table(
                title="Aplicaciones de terceros instaladas fuera de Play Store",
                headers=["Paquete", "Versión", "Instalador", "Instalada (UTC)"],
                rows=[
                    [
                        a.package,
                        a.version_name or "",
                        a.installer or "(sin instalador registrado)",
                        fmt_dt(a.first_install_utc),
                    ]
                    for a in sorted(fuera, key=lambda x: x.package)
                ],
                widths=[4, 1.5, 3.5, 2],
                empty="Ninguna.",
            )
        )
        b.append(Para(text="Listado completo con permisos en el Anexo D.", style="note"))
        b.append(Heading(text="Cruces entre contactos y comunicaciones (inferencia)"))
        cr = st.crossref
        b.append(
            KeyValues(
                rows=[
                    ("Números con actividad", str(cr.get("numbers_with_activity", 0))),
                    (
                        "Números con actividad no guardados en contactos",
                        str(cr.get("unknown_numbers", 0)),
                    ),
                    ("Contactos sin llamadas ni SMS", str(cr.get("contacts_without_activity", 0))),
                    ("Remitentes de servicio (alfanuméricos)", str(cr.get("service_senders", 0))),
                ]
            )
        )
        b.append(
            Para(
                text="Los números se comparan por sus últimos dígitos; la coincidencia es una "
                "inferencia, no una identificación segura.",
                style="note",
            )
        )
        return b

    def s7_hallazgos(self) -> list[Block]:
        if self.a.statistics is None:
            return [self.sin_analisis()]
        hallazgos = self.a.findings
        conteo = Counter(h.severity for h in hallazgos)
        b: list[Block] = [
            Para(
                text=f"El motor de reglas generó {len(hallazgos)} hallazgos (análisis "
                f"n.º {self.a.analysis_id}, {fmt_dt(self.a.analysis_utc)} UTC): "
                + ", ".join(f"{SEVERITY_LABELS[s].lower()} {conteo.get(s, 0)}" for s in _ORDEN)
                + ". Cada hallazgo describe un patrón observable; su valoración final "
                "corresponde al perito."
            ),
            Para(
                text="Certeza: «Hecho» = dato leído directamente de la evidencia; "
                "«Inferencia» = deducción a partir de datos (p. ej. coincidencia de números); "
                "«Sospecha» = indicio que requiere confirmación.",
                style="note",
            ),
        ]
        for sev in _ORDEN:
            grupo = [h for h in hallazgos if h.severity is sev]
            if not grupo:
                continue
            b.append(Heading(text=f"Severidad {SEVERITY_LABELS[sev].lower()} ({len(grupo)})"))
            b.extend(self.hallazgo(h) for h in grupo)
        if not hallazgos:
            b.append(Para(text="No se generaron hallazgos."))
        return b

    def hallazgo(self, h: Finding) -> FindingBlock:
        return FindingBlock(
            finding_id=h.finding_id,
            rule_id=h.rule_id,
            title=h.title,
            subject=h.subject or "",
            severity=h.severity.value,
            severity_label=SEVERITY_LABELS[h.severity],
            certainty=h.certainty,
            certainty_label=CERTAINTY_LABELS[h.certainty],
            description=h.description,
            rationale=h.rationale,
            details=[(k, cortar(_detalle(v), MAX_DETAILS)) for k, v in h.details.items()],
            support=[
                SupportRow(
                    evidence_id=short(s.evidence_id),
                    source_path=s.source_path,
                    sha256=s.sha256,
                    timestamp_utc=fmt_dt(s.timestamp_utc),
                    record_ref=s.record_ref or "",
                    note=s.note or "",
                )
                for s in h.support
            ],
            support_total=h.support_total,
        )

    def s8_graficos(self) -> list[Block]:
        st = self.a.statistics
        if st is None:
            return [self.sin_analisis()]
        conteo = Counter(h.severity for h in self.a.findings)
        horas = [f"{h:02d}" for h in range(24)]
        densidad, unidad = self.densidad()
        return [
            Para(
                text="Gráficos generados por AFA a partir de las estadísticas del análisis "
                f"(horas en la zona del dispositivo: {self.zona_texto}).",
                style="note",
            ),
            ChartData(
                key="calls_by_type",
                title="Llamadas por tipo",
                kind="bar",
                categories=[CALL_TYPES.get(k, k) for k in st.calls_by_type],
                series={"Llamadas": [float(v) for v in st.calls_by_type.values()]},
                colors=[CHART_COLORS[0]],
            ),
            ChartData(
                key="activity_by_hour",
                title="Actividad por hora del día",
                kind="bar",
                categories=horas,
                series={
                    "Llamadas": [float(v) for v in st.activity_by_hour.get("calls", [0] * 24)],
                    "SMS": [float(v) for v in st.activity_by_hour.get("sms", [0] * 24)],
                },
                colors=[CHART_COLORS[0], CHART_COLORS[1]],
            ),
            ChartData(
                key="apps_by_origin",
                title="Aplicaciones por origen",
                kind="pie",
                categories=[APP_ORIGINS.get(k, k) for k in st.apps_by_origin],
                series={"Aplicaciones": [float(v) for v in st.apps_by_origin.values()]},
                colors=list(CHART_COLORS[: len(st.apps_by_origin)]),
            ),
            ChartData(
                key="findings_by_severity",
                title="Hallazgos por severidad",
                kind="pie",
                categories=[SEVERITY_LABELS[s] for s in _ORDEN],
                series={"Hallazgos": [float(conteo.get(s, 0)) for s in _ORDEN]},
                colors=[SEVERITY_COLORS[s] for s in _ORDEN],
            ),
            ChartData(
                key="timeline_density",
                title=f"Densidad de la línea temporal ({unidad})",
                kind="bar",
                categories=list(densidad),
                series={"Eventos": [float(v) for v in densidad.values()]},
                colors=[CHART_COLORS[3]],
                note="Llamadas, SMS, instalaciones, actualizaciones y adquisiciones "
                "(sin eventos de custodia).",
            ),
        ]

    def densidad(self) -> tuple[dict[str, int], str]:
        eventos = [e for e in self.a.timeline if e.kind is not TimelineKind.CUSTODY]
        if not eventos:
            return {}, "sin eventos"
        inicio = min(e.timestamp_utc for e in eventos)
        fin = max(e.timestamp_utc for e in eventos)
        if fin - inicio > timedelta(days=400):
            unidad = "por mes"
        elif fin - inicio > timedelta(days=60):
            unidad = "por semana"
        else:
            unidad = "por día"

        def clave(d: datetime) -> str:
            if unidad == "por mes":
                return d.strftime("%Y-%m")
            if unidad == "por semana":
                anio, semana, _ = d.isocalendar()
                return f"{anio}-S{semana:02d}"
            return d.strftime("%m-%d")

        conteo: dict[str, int] = defaultdict(int)
        for e in eventos:
            conteo[clave(e.timestamp_utc.astimezone(self.tz))] += 1
        return dict(sorted(conteo.items())), unidad

    def s9_conclusiones(self) -> list[Block]:
        st, ds = self.a.statistics, self.a.dataset
        hechos: list[str] = []
        inferencias: list[str] = []
        sospechas: list[str] = []
        limites: list[str] = []
        n_ev = len(self.evs)
        if self.check.ok:
            hechos.append(
                (
                    "La evidencia del caso coincide con su manifiesto sellado"
                    if n_ev == 1
                    else f"Las {n_ev} evidencias del caso coinciden con sus manifiestos sellados"
                )
                + " y la cadena de custodia es válida (verificación del "
                f"{fmt_dt(self.check.verified_utc)} UTC)."
            )
        else:
            hechos.append(
                "La verificación previa al informe NO fue correcta (sección 3): las conclusiones "
                "siguientes quedan condicionadas a aclarar esa diferencia."
            )
        if st is not None and ds is not None:
            t = st.totals
            hechos.append(
                f"Se obtuvieron {t.get('contacts', 0)} contactos ({t.get('contact_numbers', 0)} "
                f"números), {t.get('sms', 0)} SMS, {t.get('calls', 0)} registros de llamadas y "
                f"{t.get('apps', 0)} aplicaciones instaladas."
            )
            if st.timezone_assumed:
                inferencias.append(
                    "No se obtuvo la zona horaria del dispositivo: las horas locales suponen UTC."
                )
            cr = st.crossref
            if cr.get("unknown_numbers"):
                inferencias.append(
                    f"{cr['unknown_numbers']} números con llamadas o SMS no figuran en los "
                    "contactos (comparación por últimos dígitos)."
                )
            por_regla: dict[tuple[str, Certainty], list[Finding]] = defaultdict(list)
            for h in self.a.findings:
                if h.rule_id in LIMITATION_RULES:
                    limites.append(h.description)
                    continue
                if h.severity in (Severity.HIGH, Severity.MEDIUM):
                    por_regla[(h.rule_id, h.certainty)].append(h)
            grupos = sorted(
                por_regla.items(),
                key=lambda kv: -max(SEVERITY_ORDER[h.severity] for h in kv[1]),
            )
            for (_regla, certeza), grupo in grupos:
                conteo = Counter(h.severity for h in grupo)
                desglose = ", ".join(
                    f"{SEVERITY_LABELS[s].lower()} {conteo[s]}" for s in _ORDEN if conteo.get(s)
                )
                sujetos = sorted({h.subject for h in grupo if h.subject})
                lista = ", ".join(sujetos[:6]) + ("…" if len(sujetos) > 6 else "")
                texto = (
                    f"{grupo[0].title}: {len(grupo)} "
                    f"{'hallazgo' if len(grupo) == 1 else 'hallazgos'} ({desglose})"
                    + (f": {lista}" if sujetos else "")
                    + "."
                )
                {
                    Certainty.FACT: hechos,
                    Certainty.INFERENCE: inferencias,
                    Certainty.SUSPICION: sospechas,
                }[certeza].append(texto)
            n_bajos = sum(
                1
                for h in self.a.findings
                if h.severity in (Severity.LOW, Severity.INFO) and h.rule_id not in LIMITATION_RULES
            )
            if n_bajos:
                hechos.append(
                    f"Otros {n_bajos} hallazgos de severidad baja o informativa se detallan en la "
                    "sección 7."
                )
        limites.append(
            "La adquisición es lógica y sin root: no incluye datos privados de las "
            "aplicaciones ni datos eliminados. La ausencia de un dato en este informe no "
            "demuestra que no existiera en el dispositivo."
        )
        b: list[Block] = []
        if self.a.missing:
            b.append(self.sin_analisis())
        b.append(
            Para(
                text="Conclusiones redactadas exclusivamente a partir de los hallazgos y "
                "estadísticas anteriores. No se atribuyen intenciones ni autorías."
            )
        )
        for titulo, items, vacio in (
            ("Hechos", hechos, "Sin hechos adicionales."),
            ("Inferencias", inferencias, "Sin inferencias."),
            (
                "Sospechas (requieren validación del perito)",
                sospechas,
                "Ningún hallazgo se clasificó como sospecha.",
            ),
            ("Limitaciones", limites, ""),
        ):
            b.append(Heading(text=titulo))
            b.append(Bullets(items=items) if items else Para(text=vacio, style="note"))
        return b

    def s10_anexos(self) -> list[Block]:
        b: list[Block] = [
            Para(
                text="Listados completos. Fechas en UTC y, entre paréntesis o en columna "
                f"aparte, hora local del dispositivo ({self.zona_texto}).",
                style="note",
            )
        ]
        ds = self.a.dataset
        if ds is not None:
            b += self.anexos_datos(ds)
        else:
            b.append(self.sin_analisis())
        b += self.anexos_integridad()
        return b

    def anexos_datos(self, ds: CaseDataset) -> list[Block]:
        b: list[Block] = []
        b.append(Heading(text="Anexo A. Contactos"))
        b.append(
            Table(
                headers=["Nombre", "Números", "Fuente"],
                rows=[
                    [
                        c.record.display_name or "(sin nombre)",
                        "\n".join(
                            (n.number_raw or n.number_normalized or "")
                            + (f" ({n.label})" if n.label else "")
                            for n in c.record.numbers
                        ),
                        _fuente(c.refs),
                    ]
                    for c in sorted(
                        ds.contacts, key=lambda c: (c.record.display_name or "").lower()
                    )
                ],
                widths=[3, 3, 3],
            )
        )
        b.append(Heading(text="Anexo B. SMS"))
        b.append(
            Table(
                headers=["Fecha (UTC)", "Local", "Dirección", "Número", "Texto", "Fuente"],
                rows=[
                    [
                        fmt_dt(m.record.timestamp_utc),
                        self.local(m.record.timestamp_utc),
                        SMS_DIRECTIONS.get(m.record.direction.name, m.record.direction.name),
                        m.record.address_raw or "",
                        cortar(mask_text(m.record.body), MAX_BODY),
                        _fuente(m.refs),
                    ]
                    for m in sorted(ds.sms, key=lambda m: _orden_fecha(m.record.timestamp_utc))
                ],
                widths=[1.7, 1.7, 1.2, 1.8, 5.2, 1.4],
                note="Códigos de verificación y enlaces enmascarados ([enlace: dominio]); el "
                "texto original se conserva en la evidencia.",
            )
        )
        b.append(Heading(text="Anexo C. Llamadas"))
        b.append(
            Table(
                headers=["Fecha (UTC)", "Local", "Tipo", "Número", "Nombre", "Duración", "Fuente"],
                rows=[
                    [
                        fmt_dt(c.record.timestamp_utc),
                        self.local(c.record.timestamp_utc),
                        _tipo_llamada(c.record.call_type),
                        c.record.number_raw or "",
                        c.record.name or "",
                        f"{c.record.duration_seconds} s"
                        if c.record.duration_seconds is not None
                        else "",
                        _fuente(c.refs),
                    ]
                    for c in sorted(ds.calls, key=lambda c: _orden_fecha(c.record.timestamp_utc))
                ],
                widths=[1.7, 1.7, 1.2, 1.8, 2, 1, 1.4],
            )
        )
        b.append(Heading(text="Anexo D. Aplicaciones"))
        b.append(
            Table(
                headers=[
                    "Paquete",
                    "Versión",
                    "Sistema",
                    "Instalador",
                    "Instalada (UTC)",
                    "Permisos concedidos",
                ],
                rows=[
                    [
                        a.package,
                        a.version_name or "",
                        _si_no(a.is_system),
                        a.installer or "",
                        fmt_dt(a.first_install_utc),
                        _permisos(a),
                    ]
                    for a in sorted((x.record for x in ds.apps), key=lambda a: a.package)
                ],
                widths=[3.2, 1.2, 0.9, 2.4, 1.7, 3.6],
            )
        )
        eventos = [e for e in self.a.timeline if e.kind is not TimelineKind.CUSTODY]
        b.append(Heading(text="Anexo E. Línea temporal"))
        b.append(
            Table(
                headers=[
                    "Fecha (UTC)",
                    "Local",
                    "Tipo",
                    "Evento",
                    "Descripción",
                    "Certeza",
                    "Fuente",
                ],
                rows=[
                    [
                        fmt_dt(e.timestamp_utc),
                        self.local(e.timestamp_utc),
                        TIMELINE_KINDS.get(e.kind, e.kind.value),
                        e.title,
                        e.description,
                        CERTAINTY_LABELS[e.certainty],
                        (e.source_path or "").rsplit("/", 1)[-1],
                    ]
                    for e in eventos
                ],
                widths=[1.7, 1.7, 1.5, 2, 3.4, 1.1, 1.8],
                note="Sin eventos de custodia (ver Anexo H). Los SMS aparecen sin texto.",
            )
        )
        return b

    def anexos_integridad(self) -> list[Block]:
        b: list[Block] = [Heading(text="Anexo F. Manifiestos de evidencia")]
        for e in self.evs:
            m = e.manifest
            filas = [
                ("Evidencia", f"{e.evidence.evidence_id} — {e.evidence.label}"),
                ("Carpeta en el caso", e.evidence.stored_path),
            ]
            if m:
                filas += [
                    ("Manifiesto", f"{MANIFEST_NAME} (esquema {m.schema_version})"),
                    ("Creado (UTC)", fmt_dt(m.created_utc)),
                    (
                        "Herramienta",
                        f"{m.tool.get('name', '')} {m.tool.get('version', '')}".strip(),
                    ),
                    (
                        "Equipo de adquisición",
                        ", ".join(f"{k}: {v}" for k, v in sorted(m.host.items()) if k != "user"),
                    ),
                    ("Archivos", str(len(m.files))),
                    ("Hash agregado (SHA-256)", m.manifest_sha256),
                    (f"SHA-256 del archivo {MANIFEST_NAME}", e.manifest_file_sha256),
                ]
            else:
                filas.append(("Manifiesto", f"ERROR: {e.manifest_error}"))
            b.append(KeyValues(rows=filas))
        b.append(Heading(text="Anexo G. Historial de verificaciones de integridad"))
        filas_h: list[list[str]] = []
        for e in self.evs:
            for h in self.s.integrity_history(e.evidence.evidence_id):
                filas_h.append(
                    [
                        short(e.evidence.evidence_id),
                        fmt_dt(str(h.get("verified_utc", ""))),
                        str(h.get("actor", "")),
                        str(h.get("result", "")),
                        _detalle(h.get("summary", "")),
                    ]
                )
        b.append(
            Table(
                headers=["Evidencia", "Fecha (UTC)", "Perito", "Resultado", "Resumen"],
                rows=filas_h,
                widths=[1, 2, 2, 1.2, 4.5],
            )
        )
        b.append(Heading(text="Anexo H. Registro de la cadena de custodia"))
        b.append(
            Table(
                headers=[
                    "#",
                    "Fecha (UTC)",
                    "Perito",
                    "Acción",
                    "Evidencia",
                    "Detalles",
                    "Hash del evento",
                ],
                rows=[
                    [
                        str(e.seq),
                        fmt_dt(e.timestamp_utc),
                        e.actor,
                        e.action.value,
                        short(e.evidence_id),
                        cortar(_detalle(e.details), MAX_DETAILS),
                        e.entry_hash,
                    ]
                    for e in self.custodia
                ],
                widths=[0.5, 1.7, 1.3, 1.9, 0.9, 4.2, 2.4],
                mono=[6],
                note="Cada evento incluye el hash del anterior. Los detalles largos se recortan "
                "aquí; el registro completo está en la base de datos del caso. Este informe se "
                "registra después como REPORT_GENERATED con su propio SHA-256.",
            )
        )
        b.append(Heading(text="Anexo I. Limitaciones de adquisición"))
        b.append(self.limitaciones())
        b.append(Heading(text="Anexo J. Registro de comandos"))
        b += self.comandos()
        return b

    def limitaciones(self) -> Table:
        filas: list[list[str]] = []
        vistos: set[str] = set()

        def agregar(origen: str, texto: str) -> None:
            if texto and texto not in vistos:
                vistos.add(texto)
                filas.append([origen, texto])

        for e in self.evs:
            for texto in (e.acquisition or {}).get("limitations", []) or []:
                agregar(f"Adquisición {short(e.evidence.evidence_id)}", str(texto))
        for ev in self.custodia:
            if ev.action is CustodyAction.ACQUISITION_LIMITATION:
                d = ev.details
                paso = d.get("step") or d.get("mode") or ""
                texto = str(d.get("reason") or d.get("limitation") or _detalle(d))
                agregar(f"Custodia #{ev.seq}" + (f" ({paso})" if paso else ""), texto)
        for h in self.a.findings:
            if h.rule_id in LIMITATION_RULES:
                agregar(f"Hallazgo {h.rule_id}", h.description)
        agregar(
            "Método",
            "Adquisición lógica sin root: no se accede a /data/data ni a bases de datos "
            "privadas de las aplicaciones; los datos eliminados no son recuperables por esta vía.",
        )
        return Table(headers=["Origen", "Limitación"], rows=filas, widths=[2.5, 8])

    def comandos(self) -> list[Block]:
        filas: list[list[str]] = []
        for e in self.evs:
            for m in sorted(e.metas, key=lambda x: str(x.get("started_utc", ""))):
                comando = m.get("command") or []
                salida = m.get("stdout") or {}
                filas.append(
                    [
                        short(e.evidence.evidence_id),
                        str(m.get("step", "")),
                        shlex.join(str(c) for c in comando)
                        if isinstance(comando, list)
                        else str(comando),
                        fmt_dt(str(m.get("started_utc", ""))),
                        str(m.get("returncode", ""))
                        + (" (tiempo agotado)" if m.get("timed_out") else ""),
                        _salida(salida),
                        str(m.get("limitation") or ""),
                    ]
                )
        for ev in self.custodia:
            if ev.action is CustodyAction.TOOL_EXECUTED:
                d = ev.details
                argv = d.get("argv")
                filas.append(
                    [
                        short(ev.evidence_id),
                        f"{d.get('tool', '')} {d.get('module', '')}".strip(),
                        shlex.join(str(a) for a in argv) if isinstance(argv, list) else "",
                        fmt_dt(ev.timestamp_utc),
                        str(d.get("returncode", ""))
                        + (" (tiempo agotado)" if d.get("timed_out") else ""),
                        _detalle(d.get("hashes_csv", "")),
                        "",
                    ]
                )
        return [
            Table(
                headers=[
                    "Evidencia",
                    "Paso",
                    "Comando",
                    "Inicio (UTC)",
                    "Retorno",
                    "Salida (SHA-256)",
                    "Limitación",
                ],
                rows=filas,
                widths=[0.9, 1.6, 4.2, 1.7, 0.9, 3, 1.6],
                mono=[5],
                empty="No hay comandos registrados (evidencia importada).",
            )
        ]


_ORDEN = (Severity.HIGH, Severity.MEDIUM, Severity.LOW, Severity.INFO)
_TIPOS_LLAMADA = {t: CALL_TYPES.get(t.name, t.name) for t in CallType}


def _tipo_llamada(tipo: CallType) -> str:
    return _TIPOS_LLAMADA.get(tipo, tipo.name)


def _orden_fecha(ts: datetime | None) -> datetime:
    return ts or datetime.min.replace(tzinfo=UTC)


def _si_no(valor: bool | None) -> str:
    return "" if valor is None else ("sí" if valor else "no")


def _permisos(app: InstalledApp) -> str:
    return ", ".join(p.removeprefix("android.permission.") for p in app.granted_permissions)


def _salida(salida: object) -> str:
    if not isinstance(salida, dict):
        return ""
    tam = salida.get("size")
    return (
        f"{salida.get('file', '')} {fmt_size(tam if isinstance(tam, int) else None)}\n"
        f"{salida.get('sha256', '')}"
    )


def _fuente(refs: Iterable[Any]) -> str:
    return ", ".join(sorted({str(r.path).rsplit("/", 1)[-1] for r in refs}))


def build_context(
    session: CaseSession,
    check: PreReportCheck,
    actor: str,
    generated_utc: datetime | None = None,
) -> ReportContext:
    """Construye el contexto completo del informe (sin escribir nada en el caso)."""
    return _Constructor(session, check, actor, generated_utc or datetime.now(UTC)).build()
