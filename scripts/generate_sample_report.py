"""Genera el informe de ejemplo (HTML y PDF) del caso SINTÉTICO.

Crea un caso sintético en una carpeta temporal con ``generate_sample_case.py`` (flujo
real: adquisición, hashes, parseo y análisis), genera el informe por el servicio de
informes (verificación previa y REPORT_GENERATED en la custodia) y copia el resultado a
``reports/ejemplo_sintetico/`` junto a un ``SHA256SUMS.txt``. Nunca usa un caso real.

    python scripts/generate_sample_report.py [--out reports/ejemplo_sintetico]
"""

import argparse
import importlib.util
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from afa.core.case_service import CaseService
from afa.integrity.hashing import hash_file
from afa.reporting.service import generate_report

RAIZ = Path(__file__).resolve().parents[1]
ACTOR = "Perito Demo"


def _generador() -> Any:
    spec = importlib.util.spec_from_file_location(
        "generate_sample_case", RAIZ / "scripts" / "generate_sample_case.py"
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("No se encuentra generate_sample_case.py")
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["generate_sample_case"] = modulo
    spec.loader.exec_module(modulo)
    return modulo


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=RAIZ / "reports" / "ejemplo_sintetico")
    args = p.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="afa_informe_") as tmp:
        generar = _generador().generar_caso
        caso = Path(generar(Path(tmp) / "cases", Path(tmp) / "datos"))
        with CaseService(caso.parent).open_case(caso, ACTOR) as sesion:
            if "sintético" not in sesion.case.name.lower():
                raise SystemExit("Solo se admite el caso sintético")
            res = generate_report(sesion, ACTOR, "both")
        args.out.mkdir(parents=True, exist_ok=True)
        lineas = []
        for f in res.files:
            destino = args.out / f"informe_sintetico.{f.format}"
            shutil.copyfile(f.path, destino)
            copia = hash_file(destino).sha256
            if copia != f.sha256:
                raise SystemExit(f"La copia de {destino.name} no coincide con el original")
            lineas.append(f"{copia}  {destino.name}")
            paginas = f" ({f.pages} páginas)" if f.pages else ""
            print(f"{destino}{paginas}  SHA-256 {copia}")
        (args.out / "SHA256SUMS.txt").write_text(
            "\n".join(lineas) + "\n", encoding="utf-8", newline="\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
