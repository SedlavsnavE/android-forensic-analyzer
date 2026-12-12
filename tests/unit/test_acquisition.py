"""Identificación del dispositivo y adquisición lógica con FakeAdb."""

import json
from datetime import UTC, datetime

import pytest
from tests.fakes import SERIAL, FakeAdb, default_responses, fx

from afa.acquisition.adb_acquisition import (
    PLAN,
    AcquisitionStep,
    acquire_logical,
    count_rows,
)
from afa.acquisition.device import (
    build_identification,
    count_packages,
    identify_device,
    parse_df,
    parse_epoch,
    parse_getprop,
)
from afa.core.case_service import CaseSession
from afa.core.errors import AcquisitionError
from afa.core.models import CustodyAction, EvidenceType, VerificationStatus
from afa.integrity.readonly import is_read_only
from afa.tools.adb import AdbClient

ACTOR = "Investigador Demo"


def test_parse_getprop() -> None:
    props = parse_getprop(fx("getprop.txt").decode())
    assert props["ro.product.model"] == "DemoPhone 1"
    assert props["ro.serialno"] == ""
    assert parse_getprop("basura\n[a]: [b]") == {"a": "b"}


def test_parse_df() -> None:
    assert parse_df(fx("df_data.txt").decode()) == (
        115000000 * 1024,
        60000000 * 1024,
        55000000 * 1024,
    )
    assert parse_df("Filesystem\n") is None


def test_count_y_epoch() -> None:
    assert count_packages(fx("packages_all.txt").decode()) == 5
    assert parse_epoch("1767225600\n") == datetime(2026, 1, 1, tzinfo=UTC)
    assert parse_epoch("error") is None


def test_count_rows() -> None:
    assert count_rows(fx("contacts.txt").decode()) == 2
    assert count_rows("No result found.\n") == 0
    assert count_rows("") == 0
    assert count_rows("salida inesperada") is None


def test_identificacion_completa() -> None:
    salidas = {
        "getprop": fx("getprop.txt").decode(),
        "settings_device_name": "Demo Phone\n",
        "df_data": fx("df_data.txt").decode(),
        "packages_all": fx("packages_all.txt").decode(),
        "packages_third_party": fx("packages_third_party.txt").decode(),
        "packages_system": fx("packages_system.txt").decode(),
        "date": "1767225600\n",
    }
    host = datetime(2026, 1, 1, 0, 0, 2, tzinfo=UTC)
    ident = build_identification(SERIAL, salidas, host, host)
    assert ident.manufacturer == "DemoMaker"
    assert ident.model == "DemoPhone 1"
    assert ident.android_version == "14"
    assert ident.sdk == 34
    assert ident.device_name == "Demo Phone"
    assert ident.installed_apps == 5
    assert ident.third_party_apps == 3
    assert ident.system_apps == 2
    assert ident.storage_total_bytes == 115000000 * 1024
    assert ident.clock_skew_seconds == -2.0
    assert ident.timezone == "Europe/Madrid"
    assert ident.unavailable == {}


def test_identificacion_no_inventa_datos() -> None:
    ident = build_identification(
        SERIAL,
        {"getprop": "", "settings_device_name": "null\n", "df_data": None, "packages_all": None},
        datetime(2026, 1, 1, tzinfo=UTC),
    )
    assert ident.model is None
    assert ident.device_name is None
    assert ident.storage_total_bytes is None
    assert ident.installed_apps is None
    assert ident.clock_skew_seconds is None
    for clave in ("getprop", "device_name", "storage", "installed_apps", "device_time"):
        assert clave in ident.unavailable


def test_identify_device_con_fake() -> None:
    fake = FakeAdb(responses=default_responses())
    ident = identify_device(AdbClient(fake), SERIAL)
    assert ident.model == "DemoPhone 1"
    assert ident.installed_apps == 5
    assert ident.clock_skew_seconds is not None


def test_adquisicion_completa(sesion: CaseSession) -> None:
    fake = FakeAdb(responses=default_responses())
    avances: list[tuple[int, int, str]] = []
    res = acquire_logical(
        sesion, AdbClient(fake), SERIAL, ACTOR, progress=lambda *a: avances.append(a)
    )

    ev = res.evidence
    assert ev.evidence_type is EvidenceType.ANDROID_ADB_LOGICAL
    assert ev.original_path == f"adb://{SERIAL}"
    assert ev.file_count == len(PLAN) * 3 + 1
    raw = sesion.evidence_root(ev) / "raw"
    # Salida cruda exacta conservada byte a byte
    assert (raw / "getprop.stdout").read_bytes() == fx("getprop.txt")
    assert (raw / "contacts.stdout").read_bytes() == fx("contacts.txt")
    meta = json.loads((raw / "contacts.meta.json").read_text(encoding="utf-8"))
    assert meta["command"][:4] == ["adb", "-s", SERIAL, "shell"]
    assert meta["rows"] == 2
    assert meta["returncode"] == 0
    assert is_read_only(raw / "getprop.stdout")

    pasos = {s.step.name: s for s in res.steps}
    assert pasos["contacts"].rows == 2
    assert pasos["call_log"].rows == 3
    # SMS denegado: limitación documentada, sin abortar
    assert pasos["sms"].limitation is not None
    assert "denegado" in pasos["sms"].limitation
    assert any("sms" in lim for lim in res.limitations)
    assert any("no física" in lim for lim in res.limitations)

    assert res.identification.model == "DemoPhone 1"
    resumen = json.loads((raw / "acquisition.json").read_text(encoding="utf-8"))
    assert resumen["identification"]["model"] == "DemoPhone 1"
    assert resumen["limitations"] == list(res.limitations)

    acciones = [e.action for e in sesion.custody_events()]
    assert CustodyAction.ACQUISITION_STARTED in acciones
    assert CustodyAction.ACQUISITION_LIMITATION in acciones
    assert CustodyAction.EVIDENCE_ACQUIRED in acciones
    assert sesion.verify_evidence(ev.evidence_id, ACTOR).ok
    assert sesion.verify_custody(ACTOR).valid
    assert avances[-1][0] == avances[-1][1]
    # Solo comandos de la lista blanca llegaron al runner
    assert all(c[:1] in {("version",), ("devices",), ("-s",)} for c in fake.calls)


def test_adquisicion_continua_tras_timeout(sesion: CaseSession) -> None:
    fake = FakeAdb(responses=default_responses(), timeouts={("dumpsys", "package")})
    res = acquire_logical(sesion, AdbClient(fake), SERIAL, ACTOR)
    pasos = {s.step.name: s for s in res.steps}
    assert pasos["dumpsys_package"].timed_out
    assert "tiempo agotado" in (pasos["dumpsys_package"].limitation or "")
    assert pasos["call_log"].rows == 3  # los pasos siguientes se ejecutaron


def test_adquisicion_detecta_manipulacion_posterior(sesion: CaseSession) -> None:
    from tests.conftest import make_writable

    plan = (AcquisitionStep("getprop", "device_info", ("getprop",)),)
    res = acquire_logical(
        sesion, AdbClient(FakeAdb(responses=default_responses())), SERIAL, ACTOR, plan=plan
    )
    raw = sesion.evidence_root(res.evidence) / "raw"
    make_writable(raw)
    (raw / "getprop.stdout").write_bytes(b"[ro.product.model]: [Otro]\n")
    reporte = sesion.verify_evidence(res.evidence.evidence_id, ACTOR)
    assert {f.path: f.status for f in reporte.files}["raw/getprop.stdout"] is (
        VerificationStatus.MODIFIED
    )


def test_adquisicion_dispositivo_no_autorizado(sesion: CaseSession) -> None:
    with pytest.raises(AcquisitionError, match="huella RSA"):
        acquire_logical(sesion, AdbClient(FakeAdb()), "DEMO0002", ACTOR)
    assert sesion.list_evidence() == []


def test_adquisicion_con_desconexion_a_mitad(sesion: CaseSession) -> None:
    """El cable se suelta tras unos comandos: se conserva lo obtenido y se documenta."""
    from dataclasses import dataclass

    from afa.tools.adb import AdbResult

    @dataclass
    class Desconectado(FakeAdb):
        shell_ok: int = 12

        def run(self, args: tuple[str, ...] | list[str], timeout: float = 120.0) -> AdbResult:
            argv = tuple(args)
            if argv[:1] == ("-s",) and len(argv) > 2 and argv[2] == "shell":
                self.shell_ok -= 1
                if self.shell_ok < 0:
                    self.calls.append(argv)
                    err = f"adb: device '{SERIAL}' not found\n".encode()
                    return AdbResult(argv, 1, b"", err, self.clock, self.clock)
            return super().run(args, timeout)

    res = acquire_logical(
        sesion, AdbClient(Desconectado(responses=default_responses())), SERIAL, ACTOR
    )
    fallidos = [s for s in res.steps if s.returncode == 1]
    assert fallidos and len(fallidos) < len(res.steps)
    assert all("not found" in (s.limitation or "") for s in fallidos)
    assert any("not found" in lim for lim in res.limitations)
    # Lo adquirido antes de la desconexión queda sellado y verificable.
    assert sesion.verify_evidence(res.evidence.evidence_id, ACTOR).ok
    assert sesion.verify_custody(ACTOR).valid
    raw = sesion.evidence_root(res.evidence) / "raw"
    assert all(is_read_only(f) for f in raw.iterdir())
