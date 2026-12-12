"""Repositorios SQLite de casos, evidencias, cadena de custodia y verificaciones."""

import json
import sqlite3
from datetime import date, datetime
from typing import Any

from afa.core.config import iso_utc, parse_iso_utc, utc_now
from afa.core.errors import CaseError, CustodyError, EvidenceError
from afa.core.models import (
    Case,
    CustodyAction,
    CustodyEvent,
    Evidence,
    EvidenceType,
    VerificationReport,
    VerificationStatus,
    nuevo_id,
)
from afa.integrity.canonical import canonical_json
from afa.integrity.custody import GENESIS_HASH, compute_entry_hash, event_payload


class CaseRepository:
    """Persistencia de los datos del caso."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add(self, case: Case) -> None:
        try:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO cases VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        case.case_id,
                        case.case_number,
                        case.name,
                        case.investigator,
                        case.analysis_date.isoformat(),
                        case.evidence_type.value,
                        case.description,
                        case.observations,
                        iso_utc(case.created_utc),
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise CaseError(f"No se pudo registrar el caso {case.case_number}: {exc}") from exc

    def get_single(self) -> Case:
        """Cada base de datos contiene exactamente un caso."""
        filas = self._conn.execute("SELECT * FROM cases").fetchall()
        if len(filas) != 1:
            raise CaseError(f"Se esperaba un caso en la base de datos y hay {len(filas)}")
        f = filas[0]
        return Case(
            case_id=f["case_id"],
            case_number=f["case_number"],
            name=f["name"],
            investigator=f["investigator"],
            analysis_date=date.fromisoformat(f["analysis_date"]),
            evidence_type=EvidenceType(f["evidence_type"]),
            description=f["description"],
            observations=f["observations"],
            created_utc=parse_iso_utc(f["created_utc"]),
        )


class EvidenceRepository:
    """Persistencia de evidencias (sin borrado; hashes inmutables)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add(self, ev: Evidence) -> None:
        try:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO evidence VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        ev.evidence_id,
                        ev.case_id,
                        ev.label,
                        ev.evidence_type.value,
                        ev.original_path,
                        ev.stored_path,
                        int(ev.is_directory),
                        ev.file_count,
                        ev.total_size,
                        ev.sha256,
                        ev.manifest_sha256,
                        ev.md5,
                        ev.sha1,
                        iso_utc(ev.acquired_utc),
                        iso_utc(ev.hashed_utc),
                        ev.source_description,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise EvidenceError(f"No se pudo registrar la evidencia {ev.label}: {exc}") from exc

    def get(self, evidence_id: str) -> Evidence:
        fila = self._conn.execute(
            "SELECT * FROM evidence WHERE evidence_id = ?", (evidence_id,)
        ).fetchone()
        if fila is None:
            raise EvidenceError(f"Evidencia no encontrada: {evidence_id}")
        return self._to_model(fila)

    def list(self) -> list[Evidence]:
        filas = self._conn.execute("SELECT * FROM evidence ORDER BY acquired_utc, rowid")
        return [self._to_model(f) for f in filas]

    @staticmethod
    def _to_model(f: sqlite3.Row) -> Evidence:
        return Evidence(
            evidence_id=f["evidence_id"],
            case_id=f["case_id"],
            label=f["label"],
            evidence_type=EvidenceType(f["evidence_type"]),
            original_path=f["original_path"],
            stored_path=f["stored_path"],
            is_directory=bool(f["is_directory"]),
            file_count=f["file_count"],
            total_size=f["total_size"],
            sha256=f["sha256"],
            manifest_sha256=f["manifest_sha256"],
            md5=f["md5"],
            sha1=f["sha1"],
            acquired_utc=parse_iso_utc(f["acquired_utc"]),
            hashed_utc=parse_iso_utc(f["hashed_utc"]),
            source_description=f["source_description"],
        )


class CustodyRepository:
    """Cadena de custodia append-only encadenada por hash."""

    def __init__(self, conn: sqlite3.Connection, case_id: str) -> None:
        self._conn = conn
        self._case_id = case_id

    def append(
        self,
        actor: str,
        action: CustodyAction,
        evidence_id: str | None = None,
        details: dict[str, Any] | None = None,
        timestamp: datetime | None = None,
    ) -> CustodyEvent:
        """Añade un evento calculando su ``entry_hash`` a partir del último eslabón."""
        if not actor.strip():
            raise CustodyError("Todo evento de custodia necesita un actor")
        detalles = json.loads(canonical_json(details or {}))  # fuerza JSON serializable
        try:
            with self._conn:
                ultimo = self._conn.execute(
                    "SELECT seq, entry_hash FROM custody_events ORDER BY seq DESC LIMIT 1"
                ).fetchone()
                seq = 1 if ultimo is None else int(ultimo["seq"]) + 1
                prev = GENESIS_HASH if ultimo is None else str(ultimo["entry_hash"])
                event_id = nuevo_id()
                ts = iso_utc(timestamp or utc_now())
                payload = event_payload(
                    seq=seq,
                    event_id=event_id,
                    timestamp_utc=ts,
                    case_id=self._case_id,
                    actor=actor,
                    action=action.value,
                    evidence_id=evidence_id,
                    details=detalles,
                )
                entry_hash = compute_entry_hash(prev, payload)
                self._conn.execute(
                    "INSERT INTO custody_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        seq,
                        event_id,
                        ts,
                        self._case_id,
                        actor,
                        action.value,
                        evidence_id,
                        canonical_json(detalles).decode("utf-8"),
                        prev,
                        entry_hash,
                    ),
                )
        except sqlite3.DatabaseError as exc:
            raise CustodyError(f"No se pudo registrar el evento {action}: {exc}") from exc
        return CustodyEvent(
            seq=seq,
            event_id=event_id,
            timestamp_utc=ts,
            case_id=self._case_id,
            actor=actor,
            action=action,
            evidence_id=evidence_id,
            details=detalles,
            prev_hash=prev,
            entry_hash=entry_hash,
        )

    def list_all(self) -> list[CustodyEvent]:
        filas = self._conn.execute("SELECT * FROM custody_events ORDER BY seq")
        return [
            CustodyEvent(
                seq=f["seq"],
                event_id=f["event_id"],
                timestamp_utc=f["timestamp_utc"],
                case_id=f["case_id"],
                actor=f["actor"],
                action=CustodyAction(f["action"]),
                evidence_id=f["evidence_id"],
                details=json.loads(f["details"]),
                prev_hash=f["prev_hash"],
                entry_hash=f["entry_hash"],
            )
            for f in filas
        ]


class IntegrityCheckRepository:
    """Historial append-only de verificaciones de integridad."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add(self, report: VerificationReport, actor: str) -> None:
        resumen = {s.value: report.count(s) for s in VerificationStatus}
        with self._conn:
            self._conn.execute(
                "INSERT INTO integrity_checks "
                "(evidence_id, verified_utc, actor, result, manifest_intact, summary) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    report.evidence_id,
                    iso_utc(report.verified_utc),
                    actor,
                    "OK" if report.ok else "FAILED",
                    int(report.manifest_intact),
                    canonical_json(resumen).decode("utf-8"),
                ),
            )

    def list_for(self, evidence_id: str) -> list[dict[str, Any]]:
        filas = self._conn.execute(
            "SELECT * FROM integrity_checks WHERE evidence_id = ? ORDER BY check_id",
            (evidence_id,),
        )
        return [
            {
                "verified_utc": f["verified_utc"],
                "actor": f["actor"],
                "result": f["result"],
                "manifest_intact": bool(f["manifest_intact"]),
                "summary": json.loads(f["summary"]),
            }
            for f in filas
        ]
