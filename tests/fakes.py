"""Dobles de prueba: ``FakeAdb`` responde con salidas sintéticas grabadas."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from afa.tools.adb import AdbResult

FIXTURES = Path(__file__).parent / "fixtures" / "adb"
SERIAL = "DEMO0001"


def fx(nombre: str) -> bytes:
    return (FIXTURES / nombre).read_bytes()


@dataclass
class FakeAdb:
    """Implementa el protocolo ``AdbRunner`` sin dispositivo real."""

    devices_output: bytes = field(default_factory=lambda: fx("devices.txt"))
    responses: dict[tuple[str, ...], tuple[bytes, bytes, int]] = field(default_factory=dict)
    timeouts: set[tuple[str, ...]] = field(default_factory=set)
    calls: list[tuple[str, ...]] = field(default_factory=list)
    clock: datetime = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)

    def run(self, args: Sequence[str], timeout: float = 120.0) -> AdbResult:
        argv = tuple(args)
        self.calls.append(argv)
        inicio = self.clock
        self.clock += timedelta(milliseconds=100)
        if argv == ("version",):
            return AdbResult(argv, 0, fx("version.txt"), b"", inicio, self.clock)
        if argv == ("devices", "-l"):
            return AdbResult(argv, 0, self.devices_output, b"", inicio, self.clock)
        shell = argv[3:] if argv[:1] == ("-s",) and argv[2] == "shell" else argv
        if shell in self.timeouts:
            return AdbResult(argv, -1, b"", b"", inicio, self.clock, timed_out=True)
        out, err, rc = self.responses.get(shell, (b"", b"/system/bin/sh: not found\n", 127))
        return AdbResult(argv, rc, out, err, inicio, self.clock)


def default_responses() -> dict[tuple[str, ...], tuple[bytes, bytes, int]]:
    from afa.acquisition.adb_acquisition import (
        CALLS_PROJECTION,
        CONTACTS_PROJECTION,
        SMS_PROJECTION,
    )

    ok = lambda nombre: (fx(nombre), b"", 0)  # noqa: E731
    return {
        ("getprop",): ok("getprop.txt"),
        ("settings", "get", "global", "device_name"): ok("device_name.txt"),
        ("df", "/data"): ok("df_data.txt"),
        ("pm", "list", "packages"): ok("packages_all.txt"),
        ("pm", "list", "packages", "-3"): ok("packages_third_party.txt"),
        ("pm", "list", "packages", "-s"): ok("packages_system.txt"),
        ("pm", "list", "packages", "-f", "-i", "-U", "--show-versioncode"): ok(
            "packages_detail.txt"
        ),
        ("date", "+%s"): ok("date.txt"),
        ("dumpsys", "package"): ok("dumpsys_package.txt"),
        ("dumpsys", "battery"): ok("dumpsys_battery.txt"),
        ("uptime",): ok("uptime.txt"),
        ("settings", "get", "global", "adb_enabled"): (b"1\n", b"", 0),
        ("settings", "get", "global", "development_settings_enabled"): (b"1\n", b"", 0),
        (
            "content",
            "query",
            "--uri",
            "content://com.android.contacts/data/phones",
            "--projection",
            CONTACTS_PROJECTION,
        ): ok("contacts.txt"),
        ("content", "query", "--uri", "content://sms", "--projection", SMS_PROJECTION): (
            b"",
            fx("sms_denied.stderr"),
            0,
        ),
        (
            "content",
            "query",
            "--uri",
            "content://call_log/calls",
            "--projection",
            CALLS_PROJECTION,
        ): ok("call_log.txt"),
    }
