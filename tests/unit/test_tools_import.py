"""Discovery de herramientas, adaptador AndroidQF (proceso simulado) e importador."""

import hashlib
import json
import subprocess
import zipfile
from pathlib import Path
from typing import Any

import pytest

from afa.acquisition.androidqf_acquisition import acquire_androidqf
from afa.acquisition.importer import ImportKind, detect_kind, import_extraction, safe_extract_zip
from afa.core.case_service import CaseSession
from afa.core.errors import AcquisitionError, EvidenceError
from afa.core.models import CustodyAction, EvidenceType
from afa.tools.androidqf import (
    AndroidQF,
    AndroidQFCapabilities,
    parse_hashes_csv,
    verify_hashes_csv,
)
from afa.tools.discovery import IS_WINDOWS, Tool, aleapp_python, find_tool

ACTOR = "Investigador Demo"


# -- discovery ---------------------------------------------------------------
def _ejecutable(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"#!/bin/sh\n")
    path.chmod(0o755)
    return path


def _exe(nombre: str) -> str:
    return f"{nombre}.exe" if IS_WINDOWS else nombre


def test_discovery_orden(tmp_path: Path) -> None:
    tools = tmp_path / "tools_external"
    local = _ejecutable(tools / "platform-tools" / _exe("adb"))
    por_env = _ejecutable(tmp_path / "env" / _exe("adb"))
    configurado = _ejecutable(tmp_path / "cfg" / _exe("adb"))
    env = {"AFA_ADB_PATH": str(por_env)}

    assert find_tool(Tool.ADB, configurado, env, tools, search_path=False) == configurado.resolve()
    assert find_tool(Tool.ADB, None, env, tools, search_path=False) == por_env.resolve()
    assert find_tool(Tool.ADB, None, {}, tools, search_path=False) == local.resolve()
    assert find_tool(Tool.ADB, None, {}, tmp_path / "vacio", search_path=False) is None


def test_discovery_androidqf_y_aleapp(tmp_path: Path) -> None:
    tools = tmp_path / "tools_external"
    sistema = "windows_amd64_1.8.3.exe" if IS_WINDOWS else "linux_amd64_1.8.3"
    aqf = _ejecutable(tools / "androidqf" / f"androidqf_{sistema}")
    (tools / "androidqf" / "checksums.txt").write_text("x", encoding="utf-8")
    assert find_tool(Tool.ANDROIDQF, None, {}, tools, search_path=False) == aqf.resolve()

    script = tools / "ALEAPP" / "aleapp.py"
    script.parent.mkdir(parents=True)
    script.write_text("", encoding="utf-8")
    assert find_tool(Tool.ALEAPP, None, {}, tools) == script.resolve()
    assert find_tool(Tool.ALEAPP, script.parent, {}, tmp_path / "x") == script.resolve()
    assert aleapp_python(script) is None
    venv = script.parent / (
        ".venv-win/Scripts/python.exe" if IS_WINDOWS else ".venv-linux/bin/python"
    )
    _ejecutable(venv)
    assert aleapp_python(script) == venv


# -- hashes.csv de AndroidQF -------------------------------------------------
def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _carpeta_androidqf(raiz: Path, prefijo_abs: str = r"C:\Users\demo\aqf\run1") -> Path:
    raiz.mkdir(parents=True)
    archivos = {
        "getprop.txt": b"[ro.product.model]: [DemoPhone 1]\n",
        "packages.json": b'[{"name": "com.example.demo"}]',
    }
    for nombre, datos in archivos.items():
        (raiz / nombre).write_bytes(datos)
    (raiz / "acquisition.json").write_text(
        json.dumps({"uuid": "demo-uuid", "androidqf_version": "1.8.3"}), encoding="utf-8"
    )
    (raiz / "command.log").write_text("log final distinto\n", encoding="utf-8")
    sep = "\\" if "\\" in prefijo_abs else "/"
    filas = [f"{prefijo_abs}{sep}{n},{_sha(d)}" for n, d in archivos.items()]
    filas.append(f"{prefijo_abs}{sep}command.log,{_sha(b'log parcial')}")
    filas.append(f"{prefijo_abs}{sep}hashes.csv,{_sha(b'')}")
    (raiz / "hashes.csv").write_text("\n".join(filas) + "\n", encoding="utf-8")
    return raiz


def test_parse_hashes_csv() -> None:
    filas = parse_hashes_csv(f"/a/b,c.txt,{'a' * 64}\nbasura\n")
    assert filas == [("/a/b,c.txt", "a" * 64)]


@pytest.mark.parametrize("prefijo", [r"C:\Users\demo\aqf\run1", "/home/demo/aqf/run1"])
def test_verify_hashes_csv(tmp_path: Path, prefijo: str) -> None:
    carpeta = _carpeta_androidqf(tmp_path / "aqf", prefijo)
    check = verify_hashes_csv(carpeta)
    assert check.valid
    assert sorted(check.ok) == ["getprop.txt", "packages.json"]
    assert sorted(check.expected_exceptions) == ["command.log", "hashes.csv"]

    (carpeta / "getprop.txt").write_bytes(b"manipulado")
    (carpeta / "packages.json").unlink()
    check = verify_hashes_csv(carpeta)
    assert check.mismatched == ["getprop.txt"]
    assert check.missing == ["packages.json"]
    assert not check.valid


# -- adaptador AndroidQF con proceso simulado --------------------------------
class FakeProceso:
    """Simula el binario de AndroidQF: escribe la salida de cada módulo."""

    def __init__(self, ayuda: str = "  -m string\n    \tOnly execute a specific module\n") -> None:
        self.ayuda = ayuda
        self.llamadas: list[list[str]] = []

    def __call__(self, argv: list[str], **kw: Any) -> subprocess.CompletedProcess[bytes]:
        self.llamadas.append(argv)
        assert kw["stdin"] is subprocess.DEVNULL
        args = argv[1:]
        if args == ["-h"]:
            return subprocess.CompletedProcess(argv, 2, b"", self.ayuda.encode())
        if args == ["-version"]:
            return subprocess.CompletedProcess(argv, 0, b"AndroidQF version: 1.8.3\n", b"")
        salida = Path(args[args.index("-o") + 1])
        modulo = args[args.index("-m") + 1]
        if modulo == "processes":
            return subprocess.CompletedProcess(argv, 1, b"", b"error simulado")
        if modulo == "packages":
            (salida / "hashes.csv").write_text("", encoding="utf-8")
            msg = b"ERROR: failed to run module packages: failed to make selection\n"
            return subprocess.CompletedProcess(argv, 0, msg, b"")
        datos = f"datos {modulo}\n".encode()
        (salida / f"{modulo}.txt").write_bytes(datos)
        (salida / "command.log").write_bytes(b"log")
        (salida / "hashes.csv").write_text(
            f"{salida}{('/' if not IS_WINDOWS else chr(92))}{modulo}.txt,{_sha(datos)}\n",
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(argv, 0, b"Acquisition completed.\n", b"")


def test_build_runs_modos(tmp_path: Path) -> None:
    aqf = AndroidQF(tmp_path / "androidqf")
    legado = AndroidQFCapabilities("1.8.3", unattended_flags=False)
    runs = aqf.build_runs("S1", tmp_path / "out", legado, ["getprop", "packages"])
    assert [r[0] for r in runs] == ["getprop", "packages"]
    assert runs[0][1] == ("-s", "S1", "-o", str(tmp_path / "out" / "getprop"), "-m", "getprop")
    with pytest.raises(AcquisitionError, match="backup de SMS"):
        aqf.build_runs("S1", tmp_path, legado, sms_backup=True)
    with pytest.raises(AcquisitionError, match="no permitido"):
        aqf.build_runs("S1", tmp_path, legado, ["backup"])

    nuevo = AndroidQFCapabilities("2.0", unattended_flags=True)
    (unica,) = aqf.build_runs("S1", tmp_path / "out", nuevo, sms_backup=True)
    assert unica[1][:3] == ("-n", "-backup", "sms")
    assert "-intrusion-logs" in unica[1]


def test_capacidades(tmp_path: Path) -> None:
    caps = AndroidQF(tmp_path / "a", runner=FakeProceso()).capabilities()
    assert caps == AndroidQFCapabilities("1.8.3", unattended_flags=False)
    caps2 = AndroidQF(tmp_path / "a", runner=FakeProceso("  -backup string\n")).capabilities()
    assert caps2.unattended_flags


def test_adquisicion_androidqf(sesion: CaseSession, tmp_path: Path) -> None:
    proceso = FakeProceso()
    adb = tmp_path / "pt" / "adb"
    aqf = AndroidQF(tmp_path / "androidqf", adb_path=adb, runner=proceso)
    res = acquire_androidqf(sesion, aqf, "S1", ACTOR, modules=["getprop", "processes", "packages"])

    assert res.version == "1.8.3"
    assert res.modules["getprop"] == "ok"
    assert "código de retorno 1" in res.modules["processes"]
    assert any("processes" in lim for lim in res.limitations)
    assert res.evidence.evidence_type is EvidenceType.ANDROIDQF_EXTRACTION
    raiz = sesion.evidence_root(res.evidence)
    assert (raiz / "raw" / "androidqf" / "getprop" / "getprop.txt").is_file()
    assert (raiz / "raw" / "afa_tool_logs" / "androidqf_getprop.stdout").is_file()
    acciones = [e.action for e in sesion.custody_events()]
    assert acciones.count(CustodyAction.TOOL_EXECUTED) == 3
    assert "informó un error" in res.modules["packages"]
    assert sesion.verify_evidence(res.evidence.evidence_id, ACTOR).ok


# -- importador --------------------------------------------------------------
def test_detect_kind(tmp_path: Path, extraccion_sintetica: Path) -> None:
    assert detect_kind(extraccion_sintetica) is ImportKind.FOLDER
    assert detect_kind(_carpeta_androidqf(tmp_path / "aqf")) is ImportKind.ANDROIDQF
    age = tmp_path / "x.zip.age"
    age.write_bytes(b"age-encryption.org/v1")
    assert detect_kind(age) is ImportKind.ZIP_AGE
    z = tmp_path / "x.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("a.txt", "a")
    assert detect_kind(z) is ImportKind.ZIP


def test_importar_carpeta_androidqf(sesion: CaseSession, tmp_path: Path) -> None:
    origen = _carpeta_androidqf(tmp_path / "originales" / "aqf_demo")
    res = import_extraction(sesion, origen, ACTOR)
    assert res.kind is ImportKind.ANDROIDQF
    assert res.source_hashes_ok is True
    assert res.evidence.evidence_type is EvidenceType.ANDROIDQF_EXTRACTION
    assert (res.analysis_root / "getprop.txt").is_file()
    assert (origen / "getprop.txt").read_bytes().startswith(b"[ro.product.model]")
    ultimo = sesion.custody_events()[-1]
    assert ultimo.action is CustodyAction.INTEGRITY_VERIFIED
    assert ultimo.details["stage"] == "source_hashes"


def test_importar_androidqf_manipulado(sesion: CaseSession, tmp_path: Path) -> None:
    origen = _carpeta_androidqf(tmp_path / "originales" / "aqf_demo")
    (origen / "packages.json").write_bytes(b"[]")
    res = import_extraction(sesion, origen, ACTOR)
    assert res.source_hashes_ok is False
    assert any("no coinciden" in w for w in res.warnings)
    assert sesion.custody_events()[-1].action is CustodyAction.INTEGRITY_FAILED


def test_importar_salida_afa(sesion: CaseSession, tmp_path: Path) -> None:
    from afa.integrity.manifest import build_manifest, write_manifest

    origen = tmp_path / "originales" / "salida_afa"
    (origen / "raw").mkdir(parents=True)
    (origen / "raw" / "getprop.stdout").write_bytes(b"[a]: [b]\n")
    write_manifest(build_manifest(origen, "otro-caso", "otra-ev"), origen)
    res = import_extraction(sesion, origen, ACTOR)
    assert res.kind is ImportKind.AFA
    assert res.source_hashes_ok is True


def test_importar_zip_con_androidqf(sesion: CaseSession, tmp_path: Path) -> None:
    carpeta = _carpeta_androidqf(tmp_path / "tmpzip" / "uuid-demo", "/home/demo/aqf/uuid-demo")
    z = tmp_path / "originales" / "uuid-demo.zip"
    z.parent.mkdir(parents=True)
    with zipfile.ZipFile(z, "w") as zf:
        for p in carpeta.rglob("*"):
            zf.write(p, p.relative_to(carpeta.parent).as_posix())
    res = import_extraction(sesion, z, ACTOR)
    assert res.kind is ImportKind.ANDROIDQF
    assert res.source_hashes_ok is True
    assert res.evidence.sha256 == _sha(z.read_bytes())
    assert res.analysis_root.is_relative_to(sesion.case_dir / "work")


def test_importar_age(sesion: CaseSession, tmp_path: Path) -> None:
    age = tmp_path / "originales" / "uuid.zip.age"
    age.parent.mkdir(parents=True)
    age.write_bytes(b"age-encryption.org/v1\n-> X25519 demo\n")
    res = import_extraction(sesion, age, ACTOR)
    assert res.kind is ImportKind.ZIP_AGE
    assert any("age" in w for w in res.warnings)


def test_importar_inexistente(sesion: CaseSession, tmp_path: Path) -> None:
    with pytest.raises(EvidenceError):
        import_extraction(sesion, tmp_path / "nada", ACTOR)


@pytest.mark.parametrize("nombre", ["../fuera.txt", "/abs.txt", "a/../../fuera.txt"])
def test_zip_slip(tmp_path: Path, nombre: str) -> None:
    z = tmp_path / "malo.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr(nombre, "x")
    with pytest.raises(EvidenceError):
        safe_extract_zip(z, tmp_path / "dest")
    assert not (tmp_path / "fuera.txt").exists()


def test_cli_tools(capsys: pytest.CaptureFixture[str]) -> None:
    from afa import cli

    assert cli.main(["--json", "tools"]) == 0
    assert set(json.loads(capsys.readouterr().out)) == {
        "adb",
        "androidqf",
        "aleapp",
        "aleapp_python",
    }


def test_cli_error_controlado(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    from afa import cli

    codigo = cli.main(
        ["import", str(tmp_path / "nada"), "--investigator", ACTOR, "--cases-dir", str(tmp_path)]
    )
    assert codigo == 1
    assert "Error:" in capsys.readouterr().err
