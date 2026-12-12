"""Registro de parsers y detección de los que aplican a cada archivo."""

import sqlite3
from pathlib import Path

from afa.parsers.aleapp import AleappTsvParser
from afa.parsers.apps import AndroidQFPackagesParser, DumpsysPackageParser, PmListParser
from afa.parsers.base import BaseParser
from afa.parsers.content_query import ContentQueryParser
from afa.parsers.sqlite_dbs import CallLogDbParser, ContactsDbParser, SmsDbParser
from afa.parsers.system import (
    AndroidQFAcquisitionParser,
    BatteryParser,
    DateParser,
    DfParser,
    GetpropParser,
    SelinuxParser,
    SettingsParser,
    UptimeParser,
)

# getprop va primero: de él sale la zona horaria que necesitan otros parsers.
ALL_PARSERS: tuple[BaseParser, ...] = (
    GetpropParser(),
    SettingsParser(),
    DfParser(),
    BatteryParser(),
    UptimeParser(),
    DateParser(),
    SelinuxParser(),
    AndroidQFAcquisitionParser(),
    PmListParser(),
    DumpsysPackageParser(),
    AndroidQFPackagesParser(),
    ContentQueryParser(),
    SmsDbParser(),
    CallLogDbParser(),
    ContactsDbParser(),
    AleappTsvParser(),
)

# Archivos auxiliares que nunca son artefactos por sí mismos.
SKIP_NAMES = frozenset({"afa_manifest.json", "hashes.csv", "command.log"})
SKIP_SUFFIXES = (".stderr", ".meta.json")


def parsers_for(path: Path, parsers: tuple[BaseParser, ...] = ALL_PARSERS) -> list[BaseParser]:
    if path.name in SKIP_NAMES or path.name.endswith(SKIP_SUFFIXES):
        return []
    encontrados: list[BaseParser] = []
    for p in parsers:
        try:
            if p.detect_format(path):
                encontrados.append(p)
        except (OSError, ValueError, UnicodeDecodeError, sqlite3.Error):
            continue
    return encontrados
