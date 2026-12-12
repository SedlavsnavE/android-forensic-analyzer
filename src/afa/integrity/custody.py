"""Cadena de custodia encadenada por hash.

``entry_hash = SHA-256(prev_hash + JSON canónico del evento)``. El primer evento usa
``GENESIS_HASH`` como ``prev_hash``. Cualquier modificación, borrado o reordenación de un
evento rompe la cadena a partir de ese punto y :func:`verify_chain` lo detecta.
"""

from collections.abc import Sequence
from typing import Any

from afa.core.models import ChainVerification, CustodyEvent
from afa.integrity.canonical import canonical_json
from afa.integrity.hashing import sha256_bytes

GENESIS_HASH = "0" * 64


def event_payload(
    *,
    seq: int,
    event_id: str,
    timestamp_utc: str,
    case_id: str,
    actor: str,
    action: str,
    evidence_id: str | None,
    details: dict[str, Any],
) -> dict[str, Any]:
    """Campos del evento que protege el hash (todo salvo ``prev_hash``/``entry_hash``)."""
    return {
        "seq": seq,
        "event_id": event_id,
        "timestamp_utc": timestamp_utc,
        "case_id": case_id,
        "actor": actor,
        "action": action,
        "evidence_id": evidence_id,
        "details": details,
    }


def compute_entry_hash(prev_hash: str, payload: dict[str, Any]) -> str:
    """Hash de un eslabón de la cadena."""
    return sha256_bytes(prev_hash.encode("ascii") + canonical_json(payload))


def _payload_of(event: CustodyEvent) -> dict[str, Any]:
    return event_payload(
        seq=event.seq,
        event_id=event.event_id,
        timestamp_utc=event.timestamp_utc,
        case_id=event.case_id,
        actor=event.actor,
        action=event.action.value,
        evidence_id=event.evidence_id,
        details=event.details,
    )


def verify_chain(events: Sequence[CustodyEvent]) -> ChainVerification:
    """Verifica secuencia, enlace ``prev_hash`` y ``entry_hash`` de todos los eventos."""
    anterior = GENESIS_HASH
    for esperado_seq, evento in enumerate(events, start=1):
        if evento.seq != esperado_seq:
            return ChainVerification(
                valid=False,
                event_count=len(events),
                first_invalid_seq=evento.seq,
                reason=f"Secuencia rota: se esperaba {esperado_seq} y hay {evento.seq}",
            )
        if evento.prev_hash != anterior:
            return ChainVerification(
                valid=False,
                event_count=len(events),
                first_invalid_seq=evento.seq,
                reason="prev_hash no coincide con el evento anterior",
            )
        if compute_entry_hash(anterior, _payload_of(evento)) != evento.entry_hash:
            return ChainVerification(
                valid=False,
                event_count=len(events),
                first_invalid_seq=evento.seq,
                reason="entry_hash no coincide: el evento fue modificado",
            )
        anterior = evento.entry_hash
    return ChainVerification(valid=True, event_count=len(events))
