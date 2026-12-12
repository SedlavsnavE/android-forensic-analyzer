"""CLI mínima de AFA (motor sin interfaz gráfica).

Ejemplos::

    afa-cli tools
    afa-cli devices
    afa-cli identify [--serial S]
    afa-cli acquire  --investigator "Nombre" --case-number AFA-1 --name "Caso" [--serial S]
    afa-cli androidqf --case-dir <carpeta del caso> --investigator "Nombre" [--serial S]
    afa-cli import   <ruta> --case-dir <carpeta del caso> --investigator "Nombre"
    afa-cli verify   --case-dir <carpeta del caso> --investigator "Nombre"
    afa-cli parse    --case-dir <carpeta del caso> --investigator "Nombre"
    afa-cli analyze  <carpeta del caso> --investigator "Nombre" [--config umbrales.json]

Por defecto la salida no muestra contenido de contactos, SMS ni llamadas: solo recuentos.
"""

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from afa.core.case_service import CaseService, CaseSession
from afa.core.errors import AFAError
from afa.core.models import EvidenceType
from afa.tools.adb import AdbClient, SubprocessAdbRunner
from afa.tools.androidqf import DEFAULT_MODULES, SAFE_MODULES, AndroidQF
from afa.tools.discovery import Tool, aleapp_python, find_tool


def _adb(args: argparse.Namespace) -> AdbClient:
    ruta = find_tool(Tool.ADB, Path(args.adb) if args.adb else None)
    if ruta is None:
        raise AFAError("No se encontró adb (use --adb, AFA_ADB_PATH o tools_external/)")
    return AdbClient(SubprocessAdbRunner(ruta))


def _print(datos: Any, como_json: bool) -> None:
    if como_json:
        print(json.dumps(datos, indent=2, ensure_ascii=False, default=str))
        return
    if isinstance(datos, dict):
        for k, v in datos.items():
            print(f"{k:<26}: {v}")
    else:
        print(datos)


def _sesion(args: argparse.Namespace) -> CaseSession:
    servicio = CaseService(Path(args.cases_dir) if args.cases_dir else None)
    if args.case_dir:
        return servicio.open_case(Path(args.case_dir), args.investigator)
    if not (args.case_number and args.name):
        raise AFAError("Indique --case-dir o bien --case-number y --name para crear un caso")
    return servicio.create_case(
        case_number=args.case_number,
        name=args.name,
        investigator=args.investigator,
        evidence_type=EvidenceType(args.evidence_type),
        description=args.description or "",
    )


def cmd_tools(args: argparse.Namespace) -> int:
    aleapp = find_tool(Tool.ALEAPP)
    _print(
        {
            "adb": find_tool(Tool.ADB),
            "androidqf": find_tool(Tool.ANDROIDQF),
            "aleapp": aleapp,
            "aleapp_python": aleapp_python(aleapp) if aleapp else None,
        },
        args.json,
    )
    return 0


def cmd_devices(args: argparse.Namespace) -> int:
    dispositivos = _adb(args).devices()
    if not dispositivos:
        print("No hay dispositivos conectados.")
    for d in dispositivos:
        print(
            f"{d.serial}\t{d.state.value}\t{' '.join(f'{k}:{v}' for k, v in d.attributes.items())}"
        )
    return 0


def cmd_identify(args: argparse.Namespace) -> int:
    from afa.acquisition.device import identify_device

    cliente = _adb(args)
    disp = cliente.require_device(args.serial)
    ident = identify_device(cliente, disp.serial)
    _print(ident.model_dump(mode="json"), args.json)
    return 0


def _progreso(i: int, total: int, texto: str) -> None:
    print(f"  [{i}/{total}] {texto}", file=sys.stderr)


def cmd_acquire(args: argparse.Namespace) -> int:
    from afa.acquisition.adb_acquisition import acquire_logical

    cliente = _adb(args)
    disp = cliente.require_device(args.serial)
    with _sesion(args) as sesion:
        res = acquire_logical(sesion, cliente, disp.serial, args.investigator, _progreso)
        verificacion = sesion.verify_evidence(res.evidence.evidence_id, args.investigator)
        _print(
            {
                "case_dir": str(sesion.case_dir),
                "evidence_id": res.evidence.evidence_id,
                "files": res.evidence.file_count,
                "manifest_sha256": res.evidence.manifest_sha256,
                "integrity": "OK" if verificacion.ok else "FAILED",
                "steps": {
                    s.step.name: (
                        s.limitation or (f"{s.rows} filas" if s.rows is not None else "ok")
                    )
                    for s in res.steps
                },
                "limitations_found": [s.limitation for s in res.steps if s.limitation],
            },
            args.json,
        )
    return 0


def cmd_androidqf(args: argparse.Namespace) -> int:
    from afa.acquisition.androidqf_acquisition import acquire_androidqf

    cliente = _adb(args)
    disp = cliente.require_device(args.serial)
    binario = find_tool(Tool.ANDROIDQF, Path(args.androidqf) if args.androidqf else None)
    if binario is None:
        raise AFAError("No se encontró AndroidQF (use --androidqf o AFA_ANDROIDQF_PATH)")
    aqf = AndroidQF(binario, adb_path=Path(cliente.runner.adb_path))  # type: ignore[attr-defined]
    modulos = args.modules.split(",") if args.modules else list(DEFAULT_MODULES)
    with _sesion(args) as sesion:
        res = acquire_androidqf(
            sesion,
            aqf,
            disp.serial,
            args.investigator,
            cliente,
            modulos,
            args.sms_backup,
            _progreso,
        )
        verificacion = sesion.verify_evidence(res.evidence.evidence_id, args.investigator)
        _print(
            {
                "case_dir": str(sesion.case_dir),
                "evidence_id": res.evidence.evidence_id,
                "androidqf_version": res.version,
                "files": res.evidence.file_count,
                "integrity": "OK" if verificacion.ok else "FAILED",
                "modules": res.modules,
                "encrypted_outputs": list(res.encrypted),
            },
            args.json,
        )
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    from afa.acquisition.importer import import_extraction

    with _sesion(args) as sesion:
        res = import_extraction(sesion, Path(args.path), args.investigator)
        _print(
            {
                "case_dir": str(sesion.case_dir),
                "evidence_id": res.evidence.evidence_id,
                "kind": res.kind.value,
                "sha256": res.evidence.sha256,
                "source_hashes_ok": res.source_hashes_ok,
                "analysis_root": str(res.analysis_root),
                "warnings": res.warnings,
            },
            args.json,
        )
    return 0


def cmd_parse(args: argparse.Namespace) -> int:
    from afa.core.parse_service import parse_evidence

    with _sesion(args) as sesion:
        ids = [args.evidence] if args.evidence else [e.evidence_id for e in sesion.list_evidence()]
        salida: dict[str, Any] = {}
        for evidence_id in ids:
            res = parse_evidence(sesion, evidence_id, args.investigator)
            salida[evidence_id] = {
                "run_id": res.run_id,
                "files_parsed": res.files_parsed,
                "counts": res.counts,
                "contact_numbers": res.contact_numbers,
                "errors": res.errors,
                "warnings": res.warnings,
            }
        _print(salida, args.json)
    return 0


def cmd_analyze(args: argparse.Namespace) -> int:
    from afa.analysis.config import AnalysisConfig
    from afa.core.analysis_service import run_analysis

    if args.case:
        args.case_dir = args.case
    if not args.case_dir:
        raise AFAError("Indique la carpeta del caso")
    cfg = AnalysisConfig.from_file(Path(args.config)) if args.config else AnalysisConfig()
    with _sesion(args) as sesion:
        res = run_analysis(sesion, args.investigator, cfg)
        r = res.result
        # Solo recuentos: ni números, ni nombres, ni contenido.
        _print(
            {
                "analysis_id": res.analysis_id,
                "findings": len(r.findings),
                "by_severity": r.by_severity(),
                "by_rule": r.by_rule(),
                "timeline_events": len(r.timeline),
                "totals": r.statistics.totals,
                "crossref (inferencia)": r.statistics.crossref,
                "timezone": r.statistics.timezone
                + (" (supuesta)" if r.statistics.timezone_assumed else ""),
            },
            args.json,
        )
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    with _sesion(args) as sesion:
        reportes = sesion.verify_all_evidence(args.investigator)
        cadena = sesion.verify_custody(args.investigator)
        _print(
            {
                "evidence": {r.evidence_id: "OK" if r.ok else "FAILED" for r in reportes},
                "custody_chain": "OK" if cadena.valid else f"ROTA: {cadena.reason}",
            },
            args.json,
        )
        return 0 if cadena.valid and all(r.ok for r in reportes) else 2


def cmd_transfer(args: argparse.Namespace) -> int:
    from afa.core.config import cases_dir
    from afa.core.transfer import remove_source, transfer_case

    destino = Path(args.dest) if args.dest else cases_dir()
    res = transfer_case(Path(args.case), destino, args.investigator)
    borrado = False
    if res.ok and args.remove_source:
        remove_source(res)
        borrado = True
    _print(
        {
            "source": str(res.source),
            "destination": str(res.destination),
            "files": res.files,
            "bytes": res.bytes,
            "tree_sha256": res.tree_sha256,
            "per_file_sha256": "OK" if not res.mismatches else list(res.mismatches),
            "evidence": "OK" if res.evidence_ok else "FAILED",
            "custody_chain": "OK" if res.chain_valid else "ROTA",
            "source_removed": borrado,
        },
        args.json,
    )
    return 0 if res.ok else 2


def cmd_report(args: argparse.Namespace) -> int:
    from afa.reporting.service import generate_report

    if args.case:
        args.case_dir = args.case
    if not args.case_dir:
        raise AFAError("Indique la carpeta del caso")
    with _sesion(args) as sesion:
        res = generate_report(sesion, args.investigator, args.format, annex=args.annex)
        _print(
            {
                "reports": {
                    f.format: {
                        "file": str(f.path),
                        "sha256": f.sha256,
                        "size": f.size,
                        "pages": f.pages,
                    }
                    for f in res.files
                },
                "integrity": "OK" if res.check and res.check.evidence_ok else "CON DIFERENCIAS",
                "custody_chain": "OK" if res.check and res.check.chain_ok else "ROTA",
            },
            args.json,
        )
        if not res.integrity_ok:
            print(
                "Aviso: el informe se generó con una advertencia de integridad (ver sección 3).",
                file=sys.stderr,
            )
        return 0 if res.integrity_ok else 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="afa-cli", description="Android Forensic Analyzer (CLI)")
    p.add_argument("--adb", help="Ruta de adb")
    p.add_argument("--json", action="store_true", help="Salida JSON")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("tools", help="Herramientas externas detectadas").set_defaults(fn=cmd_tools)
    sub.add_parser("devices", help="Lista dispositivos ADB").set_defaults(fn=cmd_devices)
    ident = sub.add_parser("identify", help="Identifica el dispositivo sin adquirir")
    ident.add_argument("--serial")
    ident.set_defaults(fn=cmd_identify)

    def caso(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--investigator", required=True)
        sp.add_argument("--cases-dir", help="Carpeta raíz de casos (por defecto AFA_CASES_DIR)")
        sp.add_argument("--case-dir", help="Caso existente")
        sp.add_argument("--case-number")
        sp.add_argument("--name")
        sp.add_argument("--description")
        sp.add_argument(
            "--evidence-type",
            default=EvidenceType.ANDROID_ADB_LOGICAL.value,
            choices=[e.value for e in EvidenceType],
        )

    acq = sub.add_parser("acquire", help="Adquisición lógica ADB")
    acq.add_argument("--serial")
    caso(acq)
    acq.set_defaults(fn=cmd_acquire)

    aqf = sub.add_parser("androidqf", help="Adquisición con AndroidQF (desatendida)")
    aqf.add_argument("--serial")
    aqf.add_argument("--androidqf", help="Ruta del binario de AndroidQF")
    aqf.add_argument("--modules", help=f"Módulos separados por comas ({','.join(SAFE_MODULES)})")
    aqf.add_argument("--sms-backup", action="store_true", help="Backup de SMS (pide confirmación)")
    caso(aqf)
    aqf.set_defaults(fn=cmd_androidqf)

    imp = sub.add_parser("import", help="Importa una extracción existente")
    imp.add_argument("path")
    caso(imp)
    imp.set_defaults(fn=cmd_import)

    par = sub.add_parser("parse", help="Parsea las evidencias del caso (tras verificarlas)")
    par.add_argument("--evidence", help="Solo esta evidencia")
    caso(par)
    par.set_defaults(fn=cmd_parse)

    ana = sub.add_parser("analyze", help="Estadísticas, hallazgos y línea temporal")
    ana.add_argument("case", nargs="?", help="Carpeta del caso (equivale a --case-dir)")
    ana.add_argument("--config", help="JSON con umbrales (AnalysisConfig)")
    caso(ana)
    ana.set_defaults(fn=cmd_analyze)

    rep = sub.add_parser("report", help="Informe técnico HTML y/o PDF (re-verifica antes)")
    rep.add_argument("case", nargs="?", help="Carpeta del caso (equivale a --case-dir)")
    rep.add_argument("--format", choices=["html", "pdf", "both"], default="both")
    rep.add_argument(
        "--annex",
        choices=["summary", "full"],
        default="summary",
        help="Anexos del PDF: summary (primeras filas; completos en el HTML) o full",
    )
    caso(rep)
    rep.set_defaults(fn=cmd_report)

    ver = sub.add_parser("verify", help="Verifica evidencias y cadena de custodia")
    caso(ver)
    ver.set_defaults(fn=cmd_verify)

    tra = sub.add_parser(
        "transfer", help="Copia un caso a otra carpeta de casos y verifica la copia"
    )
    tra.add_argument("case", help="Carpeta del caso de origen")
    tra.add_argument("--dest", help="Carpeta raíz de destino (por defecto AFA_CASES_DIR)")
    tra.add_argument("--investigator", required=True)
    tra.add_argument(
        "--remove-source",
        action="store_true",
        help="Borra el origen solo si todos los hashes, evidencias y la cadena coinciden",
    )
    tra.set_defaults(fn=cmd_transfer)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    try:
        return int(args.fn(args))
    except AFAError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
