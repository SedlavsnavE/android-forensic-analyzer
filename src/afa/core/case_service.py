"""Servicio de gestión de casos: etapas 1 a 3 del enunciado.

Orquesta la creación del caso, el registro de evidencias (hash del original, copia
verificada, manifiesto, solo lectura), la verificación de integridad y la cadena de
custodia. No depende de ninguna interfaz: lo usan la UI, la CLI y las pruebas.

Estructura de la carpeta de un caso::

    <cases_dir>/<numero>_<id8>/
        case.db                 base de datos SQLite del caso
        logs/afa.log            registro de operaciones (UTC)
        evidence/<evidence_id>/
            afa_manifest.json   manifiesto (solo lectura)
            raw/<nombre>        copia verificada de la evidencia (solo lectura)
        reports/                informes generados
        work/                   resultados intermedios de análisis
"""

import logging
import re
import shutil
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path, PurePosixPath
from types import TracebackType
from typing import Self

from afa.core.config import cases_dir as default_cases_dir
from afa.core.config import iso_utc, utc_now
from afa.core.errors import CaseError, EvidenceError, IntegrityError
from afa.core.models import (
    Case,
    ChainVerification,
    CustodyAction,
    CustodyEvent,
    Evidence,
    EvidenceType,
    ManifestFile,
    VerificationReport,
    VerificationStatus,
    nuevo_id,
)
from afa.database import schema
from afa.database.repositories import (
    CaseRepository,
    CustodyRepository,
    EvidenceRepository,
    IntegrityCheckRepository,
)
from afa.integrity.custody import verify_chain
from afa.integrity.hashing import hash_file
from afa.integrity.manifest import (
    MANIFEST_NAME,
    build_manifest,
    hash_tree,
    read_manifest,
    verify_tree,
    write_manifest,
)
from afa.integrity.readonly import make_read_only

log = logging.getLogger(__name__)

DB_NAME = "case.db"
SUBDIRS = ("logs", "evidence", "reports", "work")
_NOMBRE_INSEGURO = re.compile(r"[^A-Za-z0-9._-]+")


def safe_name(texto: str) -> str:
    """Nombre de carpeta válido en Windows y Linux."""
    limpio = _NOMBRE_INSEGURO.sub("_", texto).strip("._")
    return limpio[:60] or "caso"


@dataclass(frozen=True)
class _HuellaOriginal:
    """Hashes del original calculados antes de copiar, por ruta relativa POSIX."""

    por_ruta: dict[str, str]
    file_count: int
    total_size: int


# Varias sesiones del mismo caso (p. ej. la interfaz y una tarea en segundo plano)
# comparten un único FileHandler para no duplicar líneas en el log del caso.
_HANDLERS: dict[str, tuple[logging.FileHandler, int]] = {}
_HANDLERS_LOCK = threading.Lock()


def _adquirir_handler(logger: logging.Logger, ruta: Path) -> None:
    with _HANDLERS_LOCK:
        handler, usos = _HANDLERS.get(logger.name, (None, 0))
        if handler is None:
            handler = logging.FileHandler(ruta, encoding="utf-8")
            formato = logging.Formatter("%(asctime)sZ %(levelname)s %(message)s")
            formato.converter = time.gmtime
            handler.setFormatter(formato)
            logger.addHandler(handler)
        _HANDLERS[logger.name] = (handler, usos + 1)


def _liberar_handler(logger: logging.Logger) -> None:
    with _HANDLERS_LOCK:
        if logger.name not in _HANDLERS:
            return
        handler, usos = _HANDLERS[logger.name]
        if usos <= 1:
            logger.removeHandler(handler)
            handler.close()
            del _HANDLERS[logger.name]
        else:
            _HANDLERS[logger.name] = (handler, usos - 1)


class CaseSession:
    """Caso abierto: conexión a su base de datos y registro de operaciones.

    Usar como gestor de contexto para cerrar siempre la base de datos y el log.
    """

    def __init__(self, case_dir: Path, conn: sqlite3.Connection) -> None:
        self.case_dir = case_dir
        self._conn = conn
        self._cases = CaseRepository(conn)
        self._evidence = EvidenceRepository(conn)
        self._checks = IntegrityCheckRepository(conn)
        self.case = self._cases.get_single()
        self._custody = CustodyRepository(conn, self.case.case_id)
        self.log = logging.getLogger(f"afa.case.{self.case.case_id}")
        self.log.setLevel(logging.INFO)
        # Los detalles del caso solo van a su log (no a la consola ni al log global).
        self.log.propagate = False
        self._log_name = self.log.name
        _adquirir_handler(self.log, case_dir / "logs" / "afa.log")

    # -- ciclo de vida --------------------------------------------------------
    def close(self) -> None:
        _liberar_handler(self.log)
        self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    # -- consultas ------------------------------------------------------------
    @property
    def db(self) -> sqlite3.Connection:
        """Conexión a la base de datos del caso (para servicios del motor)."""
        return self._conn

    def list_evidence(self) -> list[Evidence]:
        return self._evidence.list()

    def get_evidence(self, evidence_id: str) -> Evidence:
        return self._evidence.get(evidence_id)

    def custody_events(self) -> list[CustodyEvent]:
        return self._custody.list_all()

    def integrity_history(self, evidence_id: str) -> list[dict[str, object]]:
        return list(self._checks.list_for(evidence_id))

    def evidence_root(self, evidence: Evidence) -> Path:
        return self.case_dir.joinpath(*PurePosixPath(evidence.stored_path).parts)

    # -- operaciones ----------------------------------------------------------
    def record(
        self,
        actor: str,
        action: CustodyAction,
        evidence_id: str | None = None,
        details: dict[str, object] | None = None,
    ) -> CustodyEvent:
        """Registra un evento en la cadena de custodia y en el log del caso."""
        evento = self._custody.append(actor, action, evidence_id, dict(details or {}))
        self.log.info(
            "custody seq=%d action=%s actor=%s evidence=%s details=%s",
            evento.seq,
            action.value,
            actor,
            evidence_id or "-",
            evento.details,
        )
        return evento

    def register_evidence(
        self,
        source: Path,
        *,
        label: str,
        evidence_type: EvidenceType,
        actor: str,
        source_description: str = "",
        acquired_utc: datetime | None = None,
        source_commands: dict[str, str] | None = None,
    ) -> Evidence:
        """Registra una evidencia preservando el original.

        1. Calcula SHA-256/MD5/SHA-1 del original (solo lectura).
        2. Copia a ``evidence/<id>/raw/`` y recalcula los hashes de la copia.
        3. Si no coinciden, aborta (``IntegrityError``) y lo registra.
        4. Escribe el manifiesto, marca todo como solo lectura y registra la custodia.
        """
        origen = source.expanduser().resolve()
        if not origen.exists():
            raise EvidenceError(f"La evidencia no existe: {origen}")
        if origen.is_relative_to(self.case_dir.resolve()):
            raise EvidenceError("La evidencia no puede estar dentro de la carpeta del caso")

        evidence_id = nuevo_id()
        adquirida = acquired_utc or utc_now()
        self.log.info("Registrando evidencia %s desde %s", evidence_id, origen)

        huella = self._hash_original(origen)
        self.record(
            actor,
            CustodyAction.HASH_COMPUTED,
            evidence_id,
            {
                "target": "original",
                "path": str(origen),
                "file_count": huella.file_count,
                "total_size": huella.total_size,
                "sha256": huella.por_ruta[origen.name] if origen.is_file() else None,
            },
        )

        rel_root = PurePosixPath("evidence", evidence_id)
        raiz = self.case_dir.joinpath(*rel_root.parts)
        raw = raiz / "raw"
        raw.mkdir(parents=True)
        destino = raw / origen.name
        try:
            if origen.is_dir():
                shutil.copytree(origen, destino, symlinks=True)
            else:
                shutil.copy2(origen, destino)
        except OSError as exc:
            raise EvidenceError(f"No se pudo copiar la evidencia: {exc}") from exc

        manifiesto = build_manifest(raiz, self.case.case_id, evidence_id, source_commands)
        diferencias = _comparar_copia(huella, manifiesto.files, origen.name)
        if diferencias:
            self.record(
                actor,
                CustodyAction.INTEGRITY_FAILED,
                evidence_id,
                {"stage": "copy", "differences": diferencias[:50]},
            )
            raise IntegrityError(
                f"La copia de {origen} no coincide con el original ({len(diferencias)} archivos)"
            )

        ruta_manifiesto = write_manifest(manifiesto, raiz)
        make_read_only(raw)
        make_read_only(ruta_manifiesto)

        primero = manifiesto.files[0] if origen.is_file() else None
        evidencia = Evidence(
            evidence_id=evidence_id,
            case_id=self.case.case_id,
            label=label,
            evidence_type=evidence_type,
            original_path=str(origen),
            stored_path=rel_root.as_posix(),
            is_directory=origen.is_dir(),
            file_count=huella.file_count,
            total_size=huella.total_size,
            sha256=primero.sha256 if primero else manifiesto.manifest_sha256,
            manifest_sha256=manifiesto.manifest_sha256,
            md5=primero.md5 if primero else None,
            sha1=primero.sha1 if primero else None,
            acquired_utc=adquirida,
            hashed_utc=utc_now(),
            source_description=source_description,
        )
        self._evidence.add(evidencia)
        self.record(
            actor,
            CustodyAction.EVIDENCE_IMPORTED,
            evidence_id,
            {
                "label": label,
                "original_path": str(origen),
                "stored_path": evidencia.stored_path,
                "acquired_utc": iso_utc(adquirida),
            },
        )
        self.record(
            actor,
            CustodyAction.HASH_COMPUTED,
            evidence_id,
            {
                "target": "working_copy",
                "sha256": evidencia.sha256,
                "md5": evidencia.md5,
                "sha1": evidencia.sha1,
                "manifest_sha256": evidencia.manifest_sha256,
                "matches_original": True,
            },
        )
        return evidencia

    def new_evidence_dir(self) -> tuple[str, Path]:
        """Reserva ``evidence/<id>/raw/`` para una adquisición que escribe directamente ahí."""
        evidence_id = nuevo_id()
        raiz = self.case_dir / "evidence" / evidence_id
        (raiz / "raw").mkdir(parents=True)
        return evidence_id, raiz

    def seal_evidence_dir(
        self,
        evidence_id: str,
        *,
        label: str,
        evidence_type: EvidenceType,
        actor: str,
        original_path: str,
        acquired_utc: datetime,
        source_description: str = "",
        source_commands: dict[str, str] | None = None,
        expected_hashes: dict[str, str] | None = None,
        action: CustodyAction = CustodyAction.EVIDENCE_ACQUIRED,
    ) -> Evidence:
        """Cierra una carpeta creada con :meth:`new_evidence_dir`.

        ``expected_hashes`` (ruta relativa POSIX → SHA-256) son los hashes calculados al
        escribir cada archivo; si alguno cambió antes del sellado se aborta.
        """
        rel_root = PurePosixPath("evidence", evidence_id)
        raiz = self.case_dir.joinpath(*rel_root.parts)
        if not (raiz / "raw").is_dir():
            raise EvidenceError(f"No existe la carpeta de adquisición {raiz}")
        if (raiz / MANIFEST_NAME).exists():
            raise EvidenceError(f"La evidencia {evidence_id} ya está sellada")

        manifiesto = build_manifest(raiz, self.case.case_id, evidence_id, source_commands)
        actuales = {f.path: f.sha256 for f in manifiesto.files}
        diferencias = [
            {"path": ruta, "expected": h, "actual": actuales.get(ruta)}
            for ruta, h in sorted((expected_hashes or {}).items())
            if actuales.get(ruta) != h
        ]
        if diferencias:
            self.record(
                actor,
                CustodyAction.INTEGRITY_FAILED,
                evidence_id,
                {"stage": "seal", "differences": diferencias[:50]},
            )
            raise IntegrityError(
                f"{len(diferencias)} archivos cambiaron entre su escritura y el sellado"
            )

        ruta_manifiesto = write_manifest(manifiesto, raiz)
        make_read_only(raiz / "raw")
        make_read_only(ruta_manifiesto)
        evidencia = Evidence(
            evidence_id=evidence_id,
            case_id=self.case.case_id,
            label=label,
            evidence_type=evidence_type,
            original_path=original_path,
            stored_path=rel_root.as_posix(),
            is_directory=True,
            file_count=len(manifiesto.files),
            total_size=sum(f.size for f in manifiesto.files),
            sha256=manifiesto.manifest_sha256,
            manifest_sha256=manifiesto.manifest_sha256,
            acquired_utc=acquired_utc,
            hashed_utc=utc_now(),
            source_description=source_description,
        )
        self._evidence.add(evidencia)
        self.record(
            actor,
            action,
            evidence_id,
            {
                "label": label,
                "source": original_path,
                "stored_path": evidencia.stored_path,
                "acquired_utc": iso_utc(acquired_utc),
                "file_count": evidencia.file_count,
            },
        )
        self.record(
            actor,
            CustodyAction.HASH_COMPUTED,
            evidence_id,
            {
                "target": "acquisition",
                "manifest_sha256": evidencia.manifest_sha256,
                "verified_against_write_hashes": len(expected_hashes or {}),
            },
        )
        return evidencia

    def verify_evidence(self, evidence_id: str, actor: str) -> VerificationReport:
        """Recalcula los hashes de la copia de trabajo y los compara con el manifiesto."""
        evidencia = self._evidence.get(evidence_id)
        raiz = self.evidence_root(evidencia)
        try:
            manifiesto = read_manifest(raiz / MANIFEST_NAME)
        except IntegrityError as exc:
            self.record(
                actor,
                CustodyAction.INTEGRITY_FAILED,
                evidence_id,
                {"stage": "verify", "error": str(exc)},
            )
            raise
        reporte = verify_tree(raiz, manifiesto, expected_digest=evidencia.manifest_sha256)
        self._checks.add(reporte, actor)
        resumen = {s.value: reporte.count(s) for s in VerificationStatus}
        accion = CustodyAction.INTEGRITY_VERIFIED if reporte.ok else CustodyAction.INTEGRITY_FAILED
        self.record(
            actor,
            accion,
            evidence_id,
            {
                "result": "OK" if reporte.ok else "FAILED",
                "manifest_intact": reporte.manifest_intact,
                "summary": resumen,
                "problems": [
                    {"path": f.path, "status": f.status.value}
                    for f in reporte.files
                    if f.status is not VerificationStatus.OK
                ][:50],
            },
        )
        if not reporte.ok:
            self.log.warning("Integridad comprometida en la evidencia %s: %s", evidence_id, resumen)
        return reporte

    def verify_all_evidence(self, actor: str) -> list[VerificationReport]:
        """Verifica todas las evidencias (antes de analizar o generar el informe)."""
        return [self.verify_evidence(ev.evidence_id, actor) for ev in self._evidence.list()]

    def verify_custody(self, actor: str) -> ChainVerification:
        """Verifica la cadena de custodia; si es válida, deja constancia de la verificación."""
        resultado = verify_chain(self._custody.list_all())
        if resultado.valid:
            self.record(
                actor, CustodyAction.CUSTODY_VERIFIED, None, {"events": resultado.event_count}
            )
        else:
            self.log.error(
                "Cadena de custodia rota en seq=%s: %s",
                resultado.first_invalid_seq,
                resultado.reason,
            )
        return resultado

    # -- auxiliares -----------------------------------------------------------
    @staticmethod
    def _hash_original(origen: Path) -> _HuellaOriginal:
        if origen.is_file():
            h = hash_file(origen)
            return _HuellaOriginal({origen.name: h.sha256}, 1, h.size)
        entradas = hash_tree(origen, exclude_manifest=False)
        return _HuellaOriginal(
            {f"{origen.name}/{e.path}": e.sha256 for e in entradas},
            len(entradas),
            sum(e.size for e in entradas),
        )


class CaseService:
    """Crea, abre y lista casos dentro de la carpeta de casos (fuera del repositorio)."""

    def __init__(self, cases_root: Path | None = None) -> None:
        self.cases_root = (cases_root or default_cases_dir()).expanduser().resolve()
        if any((p / ".git").exists() for p in (self.cases_root, *self.cases_root.parents)):
            log.warning(
                "La carpeta de casos %s está dentro de un repositorio Git; "
                "las evidencias reales deben quedar fuera del repositorio",
                self.cases_root,
            )

    def create_case(
        self,
        *,
        case_number: str,
        name: str,
        investigator: str,
        evidence_type: EvidenceType,
        analysis_date: date | None = None,
        description: str = "",
        observations: str = "",
    ) -> CaseSession:
        caso = Case(
            case_number=case_number,
            name=name,
            investigator=investigator,
            analysis_date=analysis_date or utc_now().date(),
            evidence_type=evidence_type,
            description=description,
            observations=observations,
        )
        carpeta = self.cases_root / f"{safe_name(caso.case_number)}_{caso.case_id[:8]}"
        try:
            carpeta.mkdir(parents=True, exist_ok=False)
            for sub in SUBDIRS:
                (carpeta / sub).mkdir()
        except OSError as exc:
            raise CaseError(f"No se pudo crear la carpeta del caso {carpeta}: {exc}") from exc

        conn = schema.connect(carpeta / DB_NAME, create=True)
        CaseRepository(conn).add(caso)
        sesion = CaseSession(carpeta, conn)
        sesion.record(
            investigator,
            CustodyAction.CASE_CREATED,
            None,
            {
                "case_number": caso.case_number,
                "name": caso.name,
                "evidence_type": caso.evidence_type.value,
                "analysis_date": caso.analysis_date.isoformat(),
            },
        )
        return sesion

    def open_case(self, case_dir: Path, actor: str, *, record_open: bool = True) -> CaseSession:
        """Abre un caso. ``record_open=False`` lo usan las tareas en segundo plano de la
        interfaz, que abren su propia conexión al caso ya abierto (y registrado)."""
        carpeta = case_dir.expanduser().resolve()
        conn = schema.connect(carpeta / DB_NAME)
        try:
            sesion = CaseSession(carpeta, conn)
        except Exception:
            conn.close()
            raise
        if record_open:
            sesion.record(actor, CustodyAction.CASE_OPENED)
        return sesion

    @staticmethod
    def peek_case(case_dir: Path) -> Case:
        """Lee los datos del caso en solo lectura, sin abrirlo ni registrar nada."""
        ruta = (case_dir / DB_NAME).resolve()
        if not ruta.is_file():
            raise CaseError(f"No es una carpeta de caso: {case_dir}")
        conn = sqlite3.connect(f"{ruta.as_uri()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            return CaseRepository(conn).get_single()
        except sqlite3.DatabaseError as exc:
            raise CaseError(f"Base de datos del caso ilegible: {exc}") from exc
        finally:
            conn.close()

    def list_cases(self) -> list[Path]:
        if not self.cases_root.is_dir():
            return []
        return sorted(p for p in self.cases_root.iterdir() if (p / DB_NAME).is_file())


def _comparar_copia(
    huella: _HuellaOriginal, copia: tuple[ManifestFile, ...], nombre: str
) -> list[dict[str, str | None]]:
    """Diferencias entre los hashes del original y los de la copia (rutas ``raw/...``)."""
    prefijo = "raw/"
    copia_por_ruta = {
        f.path.removeprefix(prefijo): f.sha256 for f in copia if f.path.startswith(prefijo)
    }
    diferencias: list[dict[str, str | None]] = []
    for ruta in sorted(set(huella.por_ruta) | set(copia_por_ruta)):
        esperado = huella.por_ruta.get(ruta)
        actual = copia_por_ruta.get(ruta)
        if esperado != actual:
            diferencias.append({"path": ruta, "original": esperado, "copy": actual})
    if not huella.por_ruta and not copia_por_ruta:
        log.warning("La evidencia %s no contiene archivos", nombre)
    return diferencias
