"""Traslado verificado de un caso completo a otra carpeta raíz de casos.

El origen nunca se modifica ni se abre como caso: se copia byte a byte (conservando
los atributos de solo lectura), se compara el SHA-256 de cada archivo entre origen y
destino y solo entonces se abre la copia, se re-verifican sus evidencias y su cadena de
custodia y se registra ``CASE_TRANSFERRED``. Borrar el origen es una decisión aparte
(``remove_source``) que solo se permite si el traslado quedó verificado.
"""

import hashlib
import shutil
import stat
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from afa.core.case_service import DB_NAME, CaseService
from afa.core.config import iso_utc, utc_now
from afa.core.errors import CaseError
from afa.core.models import CustodyAction
from afa.integrity.hashing import hash_file


@dataclass(frozen=True)
class TransferResult:
    source: Path
    destination: Path
    files: int
    bytes: int
    tree_sha256: str
    mismatches: tuple[str, ...] = ()
    evidence_ok: bool = False
    chain_valid: bool = False
    problems: tuple[str, ...] = field(default=())

    @property
    def ok(self) -> bool:
        return not self.mismatches and self.evidence_ok and self.chain_valid and not self.problems


def tree_hashes(raiz: Path) -> dict[str, str]:
    """SHA-256 de cada archivo bajo ``raiz``, con rutas relativas POSIX."""
    return {
        p.relative_to(raiz).as_posix(): hash_file(p).sha256
        for p in sorted(raiz.rglob("*"))
        if p.is_file()
    }


def tree_digest(hashes: dict[str, str]) -> str:
    """Hash del conjunto: SHA-256 de las líneas ``<sha256>  <ruta>`` ordenadas."""
    lineas = "".join(f"{h}  {r}\n" for r, h in sorted(hashes.items()))
    return hashlib.sha256(lineas.encode("utf-8")).hexdigest()


def transfer_case(source: Path, dest_root: Path, actor: str) -> TransferResult:
    """Copia el caso ``source`` dentro de ``dest_root`` y verifica la copia."""
    origen = source.expanduser().resolve()
    if not (origen / DB_NAME).is_file():
        raise CaseError(f"No es una carpeta de caso: {origen}")
    if (origen / f"{DB_NAME}-wal").exists():
        raise CaseError("El caso tiene un archivo -wal pendiente: ciérrelo antes de trasladarlo")
    destino = dest_root.expanduser().resolve() / origen.name
    if destino.exists():
        raise CaseError(f"Ya existe el destino, no se sobrescribe: {destino}")

    antes = tree_hashes(origen)
    dest_root.mkdir(parents=True, exist_ok=True)
    # copy2 conserva fechas y permisos (el atributo de solo lectura en Windows).
    shutil.copytree(origen, destino, copy_function=shutil.copy2)
    despues = tree_hashes(destino)
    distintos = tuple(
        sorted(r for r in antes.keys() | despues.keys() if antes.get(r) != despues.get(r))
    )
    digest = tree_digest(antes)
    total = sum(p.stat().st_size for p in destino.rglob("*") if p.is_file())
    if distintos:
        return TransferResult(origen, destino, len(despues), total, digest, distintos)

    problemas: list[str] = []
    with CaseService(dest_root).open_case(destino, actor) as sesion:
        informes = sesion.verify_all_evidence(actor)
        cadena = sesion.verify_custody(actor)
        evid_ok = all(r.ok for r in informes)
        if not evid_ok:
            problemas.append("alguna evidencia no supera la verificación en la copia")
        if not cadena.valid:
            problemas.append("la cadena de custodia de la copia no es válida")
        sesion.record(
            actor,
            CustodyAction.CASE_TRANSFERRED,
            None,
            {
                "source": str(origen),
                "destination": str(destino),
                "files": len(antes),
                "bytes": total,
                "tree_sha256": digest,
                "per_file_sha256_match": True,
                "evidence_verified": evid_ok,
                "custody_chain_valid": cadena.valid,
                "transferred_utc": iso_utc(utc_now()),
                "note": "tree_sha256 calculado sobre el origen antes de abrir la copia",
            },
        )
    return TransferResult(
        origen, destino, len(antes), total, digest, (), evid_ok, cadena.valid, tuple(problemas)
    )


def _quitar_solo_lectura(funcion: Callable[..., object], ruta: str, _exc: BaseException) -> None:
    """Reintenta el borrado quitando el solo lectura del elemento y de su carpeta.

    En Linux, borrar un archivo exige permiso de escritura en la carpeta que lo contiene
    (``raw/`` se sella como 0o555); en Windows basta con quitar el atributo del archivo.
    """
    p = Path(ruta)
    for item in (p.parent, p):
        if item.exists() and not item.is_symlink():
            item.chmod(
                item.stat().st_mode | stat.S_IWUSR | stat.S_IRUSR | stat.S_IXUSR * item.is_dir()
            )
    funcion(ruta)


def remove_source(result: TransferResult) -> None:
    """Borra el caso de origen, solo si el traslado está verificado y el origen no cambió."""
    if not result.ok:
        raise CaseError("El traslado no está verificado: el origen no se borra")
    if tree_digest(tree_hashes(result.source)) != result.tree_sha256:
        raise CaseError("El origen cambió después de copiarlo: no se borra")
    # Las carpetas selladas (0o555 en Linux) se abren antes para poder borrar su contenido.
    for carpeta in [result.source, *(d for d in result.source.rglob("*") if d.is_dir())]:
        if not carpeta.is_symlink():
            carpeta.chmod(carpeta.stat().st_mode | stat.S_IWUSR)
    shutil.rmtree(result.source, onexc=_quitar_solo_lectura)
