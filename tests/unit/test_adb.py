"""Adaptador ADB: lista blanca, estados de dispositivo y ejecución."""

import sys
from pathlib import Path

import pytest
from tests.fakes import SERIAL, FakeAdb, fx

from afa.core.errors import AcquisitionError
from afa.tools.adb import (
    AdbClient,
    CommandNotAllowedError,
    DeviceState,
    SubprocessAdbRunner,
    parse_devices,
    validate_shell_command,
)

PERMITIDOS = [
    ("getprop",),
    ("getprop", "ro.product.model"),
    ("settings", "get", "global", "device_name"),
    ("df", "/data"),
    ("df", "-k", "/data"),
    ("pm", "list", "packages", "-f", "-i", "-U", "--show-versioncode"),
    ("pm", "list", "packages", "-3"),
    ("dumpsys", "package"),
    ("dumpsys", "package", "com.example.demo"),
    ("dumpsys", "battery"),
    ("content", "query", "--uri", "content://sms"),
    ("content", "query", "--uri", "content://sms/draft", "--projection", "_id:type"),
    ("content", "query", "--uri", "content://mms", "--projection", "_id:msg_box"),
    ("content", "query", "--uri", "content://call_log/calls", "--projection", "_id:number:type"),
    ("date", "+%s"),
    ("uptime",),
]

PROHIBIDOS = [
    (),
    ("rm", "-rf", "/sdcard"),
    ("settings", "put", "global", "adb_enabled", "0"),
    ("pm", "uninstall", "com.example.demo"),
    ("pm", "list", "packages", ";", "reboot"),
    ("getprop", "ro.x;reboot"),
    ("getprop", "$(reboot)"),
    ("df", "/data", "&&", "reboot"),
    ("content", "insert", "--uri", "content://sms"),
    ("content", "delete", "--uri", "content://mms"),
    ("content", "query", "--uri", "content://mms/part"),
    ("content", "query", "--uri", "content://com.example.secret"),
    ("content", "query", "--uri", "content://sms", "--projection", "body;reboot"),
    ("content", "query", "--uri", "content://sms", "--where", "1=1"),
    ("dumpsys", "package", "a b"),
    ("input", "keyevent", "26"),
    ("date", "-s", "20260101"),
    ("reboot",),
    ("sh", "-c", "id"),
]


@pytest.mark.parametrize("argv", PERMITIDOS)
def test_lista_blanca_permite(argv: tuple[str, ...]) -> None:
    validate_shell_command(argv)


@pytest.mark.parametrize("argv", PROHIBIDOS)
def test_lista_blanca_rechaza(argv: tuple[str, ...]) -> None:
    with pytest.raises(CommandNotAllowedError):
        validate_shell_command(argv)


def test_shell_rechazado_no_llega_al_runner() -> None:
    fake = FakeAdb()
    with pytest.raises(CommandNotAllowedError):
        AdbClient(fake).shell(SERIAL, ["rm", "-rf", "/"])
    assert fake.calls == []


def test_parse_devices() -> None:
    lista = parse_devices(fx("devices.txt").decode())
    estados = {d.serial: d.state for d in lista}
    assert estados == {
        "DEMO0001": DeviceState.DEVICE,
        "DEMO0002": DeviceState.UNAUTHORIZED,
        "DEMO0003": DeviceState.OFFLINE,
        "DEMO0004": DeviceState.NO_PERMISSIONS,
    }
    assert lista[0].attributes["model"] == "DemoPhone_1"


@pytest.mark.parametrize(
    ("serial", "mensaje"),
    [
        ("DEMO0002", "huella RSA"),
        ("DEMO0003", "offline"),
        ("DEMO0004", "udev"),
        ("NOEXISTE", "No hay ningún dispositivo"),
        (None, "varios dispositivos"),
    ],
)
def test_require_device_explica_el_estado(serial: str | None, mensaje: str) -> None:
    with pytest.raises(AcquisitionError, match=mensaje):
        AdbClient(FakeAdb()).require_device(serial)


def test_require_device_ok() -> None:
    assert AdbClient(FakeAdb()).require_device(SERIAL).serial == SERIAL


def test_sin_dispositivos() -> None:
    fake = FakeAdb(devices_output=b"List of devices attached\n\n")
    with pytest.raises(AcquisitionError, match="No hay ningún dispositivo"):
        AdbClient(fake).require_device()


def test_subprocess_runner_real(tmp_path: Path) -> None:
    """El runner real ejecuta sin shell y captura bytes; se usa el propio Python como 'adb'."""
    runner = SubprocessAdbRunner(Path(sys.executable))
    res = runner.run(["-c", "import sys; sys.stdout.write('hola'); sys.exit(3)"], timeout=30)
    assert res.returncode == 3
    assert res.stdout == b"hola"
    assert not res.timed_out
    lento = runner.run(["-c", "import time; time.sleep(5)"], timeout=0.5)
    assert lento.timed_out


def test_subprocess_runner_binario_inexistente(tmp_path: Path) -> None:
    with pytest.raises(AcquisitionError):
        SubprocessAdbRunner(tmp_path / "no_adb").run(["version"])
