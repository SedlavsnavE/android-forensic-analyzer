"""Parsers con fixtures sintéticos (incluidos casos límite)."""
# ruff: noqa: E501  (líneas de fixtures SQL y de salida ADB literales)

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from afa.core.models import Certainty
from afa.parsers.aleapp import AleappTsvParser
from afa.parsers.apps import (
    AndroidQFPackagesParser,
    DumpsysPackageParser,
    PmListParser,
    merge_apps,
    parse_pm_line,
)
from afa.parsers.base import ParseContext
from afa.parsers.content_query import ContentQueryParser, split_columns, split_rows
from afa.parsers.models import CallType, Contact, InstalledApp, Property, SmsDirection
from afa.parsers.normalize import (
    code_to_enum,
    epoch_ms_to_utc,
    local_to_utc,
    normalize_phone,
    phone_key,
)
from afa.parsers.registry import parsers_for
from afa.parsers.sqlite_dbs import CallLogDbParser, ContactsDbParser, SmsDbParser
from afa.parsers.system import (
    AndroidQFAcquisitionParser,
    BatteryParser,
    DateParser,
    DfParser,
    GetpropParser,
    SettingsParser,
    UptimeParser,
)

FX = Path(__file__).parents[1] / "fixtures" / "adb"


def paso(carpeta: Path, nombre: str, argv: list[str], salida: bytes) -> Path:
    """Crea ``<nombre>.stdout`` + ``.meta.json`` como los de una adquisición ADB de AFA."""
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / f"{nombre}.stdout").write_bytes(salida)
    meta = {"command": ["adb", "-s", "DEMO0001", "shell", *argv], "returncode": 0}
    (carpeta / f"{nombre}.meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return carpeta / f"{nombre}.stdout"


# -- normalización -----------------------------------------------------------
def test_epoch() -> None:
    assert epoch_ms_to_utc("1767225600000") == (datetime(2026, 1, 1, tzinfo=UTC), None)
    assert epoch_ms_to_utc("1767225600")[0] == datetime(2026, 1, 1, tzinfo=UTC)  # en segundos
    fecha, aviso = epoch_ms_to_utc("0")
    assert fecha is None and "nula" in (aviso or "")
    assert epoch_ms_to_utc("NULL") == (None, None)
    assert epoch_ms_to_utc("abc")[0] is None
    assert epoch_ms_to_utc("99999999999999")[0] is None


def test_local_to_utc() -> None:
    fecha, supuesto = local_to_utc("2026-01-01 12:00:00", "Etc/GMT+5")
    assert fecha == datetime(2026, 1, 1, 17, 0, tzinfo=UTC) and not supuesto
    fecha, supuesto = local_to_utc("2026-01-01 12:00:00", None)
    assert fecha == datetime(2026, 1, 1, 12, 0, tzinfo=UTC) and supuesto
    assert local_to_utc("no es fecha", None) == (None, False)


def test_telefonos() -> None:
    assert normalize_phone("+00 (000) 000-0001") == "+000000000001"
    assert normalize_phone("BANCO") == "BANCO"
    assert normalize_phone("NULL") is None
    assert phone_key("+00 000 123456789") == "123456789"
    assert phone_key("12") is None


def test_codigos_desconocidos() -> None:
    assert code_to_enum(CallType, 3) is CallType.MISSED
    assert code_to_enum(CallType, 99) is CallType.UNKNOWN
    assert code_to_enum(SmsDirection, None) is SmsDirection.UNKNOWN


# -- content query -----------------------------------------------------------
def test_split_con_comas_y_saltos() -> None:
    texto = (
        "Row: 0 _id=1, address=+00 1, date=1767225600000, type=2, body=Hola, type=fake, ¿qué tal?\n"
        "Row: 1 _id=2, address=NULL, date=0, type=1, body=línea 1\nRow: 9 no es fila\nlínea 3\n"
    )
    cols = ["_id", "address", "date", "type", "body"]
    filas = split_rows(texto, "_id")
    assert [n for n, _ in filas] == [0, 1]
    v0 = split_columns(filas[0][1], cols)
    assert v0["body"] == "Hola, type=fake, ¿qué tal?"
    assert v0["type"] == "2"
    v1 = split_columns(filas[1][1], cols)
    assert v1["address"] is None
    assert v1["body"] == "línea 1\nRow: 9 no es fila\nlínea 3"


def test_split_columna_ausente_y_sin_proyeccion() -> None:
    v = split_columns("_id=1, body=x", ["_id", "date", "body"])
    assert v == {"_id": "1", "date": None, "body": "x"}
    assert split_columns("a=1, b=dos, c=NULL", None) == {"a": "1", "b": "dos", "c": None}


def test_content_query_sms(tmp_path: Path) -> None:
    proy = "_id:thread_id:address:date:date_sent:read:type:body"
    salida = (
        b"Row: 0 _id=1, thread_id=1, address=+00 000 0001, date=1767225600000, date_sent=0, "
        b"read=1, type=1, body=Mensaje, con coma\ny salto\n"
        b"Row: 1 _id=2, thread_id=1, address=DEMO, date=0, date_sent=NULL, read=0, type=42, body=\n"
    )
    p = paso(
        tmp_path,
        "sms",
        ["content", "query", "--uri", "content://sms", "--projection", proy],
        salida,
    )
    r = ContentQueryParser().parse(p)
    assert r.source.format == "adb_content_query_sms"
    assert len(r.records) == 2
    m0, m1 = r.records
    assert m0.body == "Mensaje, con coma\ny salto"  # type: ignore[attr-defined]
    assert m0.direction is SmsDirection.RECEIVED  # type: ignore[attr-defined]
    assert m0.raw["date"] == "1767225600000"
    assert m1.direction is SmsDirection.UNKNOWN and m1.type_code == 42  # type: ignore[attr-defined]
    assert m1.timestamp_utc is None  # type: ignore[attr-defined]
    assert any("nula" in w.message for w in r.warnings)


def test_content_query_contactos_y_llamadas(tmp_path: Path) -> None:
    from afa.acquisition.adb_acquisition import CALLS_PROJECTION, CONTACTS_PROJECTION

    pc = paso(
        tmp_path,
        "contacts",
        [
            "content",
            "query",
            "--uri",
            "content://com.android.contacts/data/phones",
            "--projection",
            CONTACTS_PROJECTION,
        ],
        (FX / "contacts.txt").read_bytes()
        + b"Row: 2 _id=3, contact_id=1, raw_contact_id=1, display_name=Contacto Demo Uno, "
        b"data1=+00 000 0003, data2=1, data3=NULL\n",
    )
    r = ContentQueryParser().parse(pc)
    contactos = [c for c in r.records if isinstance(c, Contact)]
    assert len(contactos) == 2
    assert len(contactos[0].numbers) == 2  # dos números del mismo contacto
    assert contactos[1].display_name == "Contacto, Demo Dos"

    pl = paso(
        tmp_path,
        "call_log",
        ["content", "query", "--uri", "content://call_log/calls", "--projection", CALLS_PROJECTION],
        (FX / "call_log.txt").read_bytes(),
    )
    llamadas = ContentQueryParser().parse(pl).records
    assert [c.call_type for c in llamadas] == [  # type: ignore[attr-defined]
        CallType.INCOMING,
        CallType.MISSED,
        CallType.OUTGOING,
    ]
    assert llamadas[0].duration_seconds == 60  # type: ignore[attr-defined]


def test_content_query_sin_resultados(tmp_path: Path) -> None:
    p = paso(tmp_path, "sms", ["content", "query", "--uri", "content://sms"], b"No result found.\n")
    r = ContentQueryParser().parse(p)
    assert r.records == [] and r.errors == []


# -- sistema -----------------------------------------------------------------
def test_getprop_adb_y_multilinea(tmp_path: Path) -> None:
    datos = (FX / "getprop.txt").read_bytes() + b"[persist.demo.history]: [a,\nb,\nc]\n[x.y]: [z]\n"
    p = paso(tmp_path, "getprop", ["getprop"], datos)
    r = GetpropParser().parse(p)
    props = {x.key: x.value for x in r.records if isinstance(x, Property)}
    assert props["ro.product.model"] == "DemoPhone 1"
    assert props["persist.demo.history"] == "a,\nb,\nc"
    assert props["x.y"] == "z"
    assert r.errors == []


def test_getprop_androidqf(tmp_path: Path) -> None:
    (tmp_path / "getprop.txt").write_bytes((FX / "getprop.txt").read_bytes())
    r = GetpropParser().parse(tmp_path / "getprop.txt")
    assert r.source.format == "androidqf_getprop"
    assert len(r.records) == 10
    (tmp_path / "j").mkdir()
    (tmp_path / "j" / "getprop.txt").write_text(
        json.dumps([{"name": "ro.product.model", "value": "DemoPhone 1"}]), encoding="utf-8"
    )
    rj = GetpropParser().parse(tmp_path / "j" / "getprop.txt")
    assert rj.source.format == "androidqf_getprop_json"
    assert rj.records[0].value == "DemoPhone 1"  # type: ignore[attr-defined]


def test_settings(tmp_path: Path) -> None:
    (tmp_path / "settings_global.txt").write_text(
        "adb_enabled=1\nvacio=null\nbasura\n", encoding="utf-8"
    )
    r = SettingsParser().parse(tmp_path / "settings_global.txt")
    assert [(x.namespace, x.key, x.value) for x in r.records] == [  # type: ignore[attr-defined]
        ("settings_global", "adb_enabled", "1"),
        ("settings_global", "vacio", None),
    ]
    assert len(r.errors) == 1
    p = paso(tmp_path, "nombre", ["settings", "get", "global", "device_name"], b"Demo Phone\n")
    assert SettingsParser().parse(p).records[0].value == "Demo Phone"  # type: ignore[attr-defined]


def test_df_battery_uptime_date(tmp_path: Path) -> None:
    df = DfParser().parse(paso(tmp_path, "df", ["df", "/data"], (FX / "df_data.txt").read_bytes()))
    assert df.records[0].total_bytes == 115000000 * 1024  # type: ignore[attr-defined]
    assert df.records[0].mount_point == "/data/user/0"  # type: ignore[attr-defined]
    bat = (
        BatteryParser()
        .parse(
            paso(tmp_path, "bat", ["dumpsys", "battery"], (FX / "dumpsys_battery.txt").read_bytes())
        )
        .records[0]
    )
    assert bat.level == 80 and bat.usb_powered is True  # type: ignore[attr-defined]
    up = UptimeParser().parse(paso(tmp_path, "up", ["uptime"], (FX / "uptime.txt").read_bytes()))
    assert up.records[0].uptime_seconds == ((2 * 24 + 3) * 60 + 4) * 60  # type: ignore[attr-defined]
    up2 = UptimeParser().parse(paso(tmp_path, "up2", ["uptime"], b" 10:00 up 5 min, load\n"))
    assert up2.records[0].uptime_seconds == 300  # type: ignore[attr-defined]
    fecha = DateParser().parse(paso(tmp_path, "date", ["date", "+%s"], b"1767225600\n"))
    assert fecha.records[0].device_time_utc == datetime(2026, 1, 1, tzinfo=UTC)  # type: ignore[attr-defined]


def test_androidqf_acquisition(tmp_path: Path) -> None:
    (tmp_path / "acquisition.json").write_text(
        json.dumps({"uuid": "u-1", "androidqf_version": "1.8.3", "started": "s", "completed": "c"}),
        encoding="utf-8",
    )
    r = AndroidQFAcquisitionParser().parse(tmp_path / "acquisition.json")
    assert r.records[0].tool_version == "1.8.3"  # type: ignore[attr-defined]


# -- aplicaciones ------------------------------------------------------------
DUMPSYS = b"""Database versions:
  Internal:
    sdkVersion=34
Packages:
  Package [com.example.demo] (abc123):
    appId=10200
    codePath=/data/app/~~x/com.example.demo-1
    versionCode=3 minSdk=24 targetSdk=34
    versionName=1.0 beta
    flags=[ HAS_CODE ALLOW_CLEAR_USER_DATA ]
    timeStamp=2025-12-01 09:00:00
    lastUpdateTime=2025-12-05 10:30:00
    installerPackageName=com.android.vending
    install permissions:
      android.permission.INTERNET: granted=true
    User 0: ceDataInode=1 installed=true hidden=false
      firstInstallTime=2025-12-01 09:00:00
      runtime permissions:
        android.permission.CAMERA: granted=true, flags=[ USER_SET ]
        android.permission.READ_SMS: granted=false, flags=[ ]
  Package [com.android.settings] (def456):
    appId=1000
    versionCode=14 minSdk=34 targetSdk=34
    versionName=14
    flags=[ SYSTEM HAS_CODE ]
    timeStamp=2018-08-07 11:01:00
    lastUpdateTime=2026-01-10 13:44:51
    installerPackageName=null
    declared permissions:
      com.android.settings.DEMO: prot=signature
Hidden system packages:
  Package [com.android.settings] (old):
    versionCode=1
"""


def test_dumpsys_package(tmp_path: Path) -> None:
    p = paso(tmp_path, "dp", ["dumpsys", "package"], DUMPSYS)
    r = DumpsysPackageParser().parse(p, ctx=ParseContext(device_timezone="Etc/GMT+5"))
    apps = {a.package: a for a in r.records if isinstance(a, InstalledApp)}
    assert set(apps) == {"com.example.demo", "com.android.settings"}  # ignora "Hidden"
    demo = apps["com.example.demo"]
    assert demo.version_code == 3 and demo.version_name == "1.0 beta"
    assert demo.installer == "com.android.vending"
    assert demo.is_system is False
    assert demo.first_install_utc == datetime(2025, 12, 1, 14, 0, tzinfo=UTC)
    assert demo.granted_permissions == ("android.permission.INTERNET", "android.permission.CAMERA")
    assert "android.permission.READ_SMS" in demo.requested_permissions
    assert demo.certainty is Certainty.FACT
    ajustes = apps["com.android.settings"]
    assert ajustes.is_system is True and ajustes.installer is None
    assert ajustes.requested_permissions == ()  # los permisos declarados no son solicitados
    sin_tz = DumpsysPackageParser().parse(p)
    assert sin_tz.records[0].certainty is Certainty.INFERENCE
    assert sin_tz.warnings


def test_pm_list(tmp_path: Path) -> None:
    linea = "package:/data/app/~~a=b/com.example.demo-1/base.apk=com.example.demo versionCode:3  installer=com.android.vending uid:10200"
    app = parse_pm_line(linea, None, "t")
    assert app is not None
    assert app.package == "com.example.demo"
    assert app.apk_path == "/data/app/~~a=b/com.example.demo-1/base.apk"
    assert (app.version_code, app.uid, app.installer) == (3, 10200, "com.android.vending")
    assert parse_pm_line("package:com.example.x installer=null", None, "t").installer is None  # type: ignore[union-attr]
    assert parse_pm_line("basura", None, "t") is None
    p = paso(
        tmp_path,
        "p3",
        ["pm", "list", "packages", "-3"],
        (FX / "packages_third_party.txt").read_bytes(),
    )
    r = PmListParser().parse(p)
    assert r.source.format == "adb_pm_list_third_party"
    assert all(a.is_system is False for a in r.records)  # type: ignore[attr-defined]


def test_androidqf_packages_json(tmp_path: Path) -> None:
    datos = [
        {
            "name": "com.example.demo",
            "installer": "com.android.vending",
            "uid": 10200,
            "system": False,
            "files": [{"path": "/data/app/base.apk"}],
            "timestamp": 1767225600000,
        },
        {"name": "com.android.phone", "third_party": False},
        {"sin_nombre": True},
    ]
    (tmp_path / "packages.json").write_text(json.dumps(datos), encoding="utf-8")
    r = AndroidQFPackagesParser().parse(tmp_path / "packages.json")
    assert [a.package for a in r.records] == ["com.example.demo", "com.android.phone"]  # type: ignore[attr-defined]
    assert r.records[1].is_system is True  # type: ignore[attr-defined]
    assert r.records[0].apk_path == "/data/app/base.apk"  # type: ignore[attr-defined]
    assert len(r.errors) == 1


def test_merge_apps() -> None:
    a = InstalledApp(package="x", version_code=3, sources=("adb_pm_list_detail",))
    b = InstalledApp(
        package="x", is_system=False, version_name="1.0", sources=("adb_pm_list_third_party",)
    )
    c = InstalledApp(package="y", sources=("adb_pm_list",))
    fusion = {m.package: m for m in merge_apps([a, b, c])}
    assert fusion["x"].version_code == 3 and fusion["x"].is_system is False
    assert fusion["x"].sources == ("adb_pm_list_detail", "adb_pm_list_third_party")
    assert len(fusion) == 2


# -- SQLite ------------------------------------------------------------------
def _db(path: Path, ddl: str, filas: list[tuple[str, tuple[object, ...]]]) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript(ddl)
    for sql, params in filas:
        conn.execute(sql, params)
    conn.commit()
    conn.close()
    return path


def test_sqlite_mmssms_solo_lectura(tmp_path: Path) -> None:
    db = _db(
        tmp_path / "mmssms.db",
        "CREATE TABLE threads(_id INTEGER); CREATE TABLE sms(_id INTEGER, thread_id INTEGER, "
        "address TEXT, date INTEGER, type INTEGER, read INTEGER, body TEXT);",
        [("INSERT INTO sms VALUES (1, 1, '+00 1', 1767225600000, 2, 1, 'hola, qué tal')", ())],
    )
    antes = db.read_bytes()
    r = SmsDbParser().parse(db)
    assert r.source.format == "sqlite_mmssms"
    assert r.records[0].direction is SmsDirection.SENT  # type: ignore[attr-defined]
    assert r.records[0].body == "hola, qué tal"  # type: ignore[attr-defined]
    assert any("date_sent" in w.message for w in r.warnings)  # columna ausente
    assert db.read_bytes() == antes
    assert not (tmp_path / "mmssms.db-wal").exists()


def test_sqlite_calllog_y_contacts2(tmp_path: Path) -> None:
    calls = _db(
        tmp_path / "calllog.db",
        "CREATE TABLE calls(_id INTEGER, number TEXT, date INTEGER, duration INTEGER, type INTEGER, name TEXT);",
        [("INSERT INTO calls VALUES (1, '+00 1', 1767225600000, 30, 7, NULL)", ())],
    )
    r = CallLogDbParser().parse(calls)
    assert r.records[0].call_type is CallType.ANSWERED_EXTERNALLY  # type: ignore[attr-defined]

    contactos = _db(
        tmp_path / "contacts2.db",
        "CREATE TABLE mimetypes(_id INTEGER, mimetype TEXT);"
        "CREATE TABLE raw_contacts(_id INTEGER, contact_id INTEGER, display_name TEXT);"
        "CREATE TABLE data(_id INTEGER, raw_contact_id INTEGER, mimetype_id INTEGER, data1 TEXT, data2 TEXT, data3 TEXT);",
        [
            (
                "INSERT INTO mimetypes VALUES (1, 'vnd.android.cursor.item/phone_v2'), (2, 'vnd.android.cursor.item/email_v2')",
                (),
            ),
            ("INSERT INTO raw_contacts VALUES (10, 100, 'Contacto Demo')", ()),
            (
                "INSERT INTO data VALUES (1, 10, 1, '+00 1', '2', NULL), "
                "(2, 10, 1, '+00 2', '1', NULL), (3, 10, 2, 'demo@example.org', NULL, NULL)",
                (),
            ),
        ],
    )
    rc = ContactsDbParser().parse(contactos)
    assert len(rc.records) == 1
    assert len(rc.records[0].numbers) == 2  # type: ignore[attr-defined]


def test_sqlite_esquema_incompleto_y_corrupto(tmp_path: Path) -> None:
    db = _db(
        tmp_path / "contacts2.db",
        "CREATE TABLE mimetypes(_id INTEGER); CREATE TABLE raw_contacts(_id INTEGER);"
        "CREATE TABLE data(x INTEGER);",
        [],
    )
    r = ContactsDbParser().parse(db)
    assert r.records == [] and r.errors
    roto = tmp_path / "roto.db"
    roto.write_bytes(b"SQLite format 3\x00" + b"\x00" * 50)
    assert parsers_for(roto) == []


# -- ALEAPP ------------------------------------------------------------------
def test_aleapp_tsv(tmp_path: Path) -> None:
    tsv = tmp_path / "Call Logs.tsv"
    tsv.write_text(
        "Call Date\tPhone Number\tDuration\tCall Type\n"
        "2026-01-01 10:00:00\t+00 000 0001\t60\tIncoming\n"
        "2026-01-01 11:00:00+00:00\t+00 000 0002\t0\t3\n",
        encoding="utf-8",
    )
    r = AleappTsvParser().parse(tsv)
    assert r.source.format == "aleapp_tsv_calls"
    assert [c.call_type for c in r.records] == [CallType.INCOMING, CallType.MISSED]  # type: ignore[attr-defined]
    assert all(c.certainty is Certainty.INFERENCE for c in r.records)
    assert r.records[0].raw["Phone Number"] == "+00 000 0001"
    sms = tmp_path / "SMS messages.tsv"
    sms.write_text("Date\tAddress\tType\tMessage\n2026-01-01\tDEMO\tSent\thola\n", encoding="utf-8")
    assert AleappTsvParser().parse(sms).records[0].direction is SmsDirection.SENT  # type: ignore[attr-defined]
    apps = tmp_path / "Installed Apps.tsv"
    apps.write_text(
        "Bundle ID\tInstaller\ncom.example.demo\tcom.android.vending\n\tx\n", encoding="utf-8"
    )
    ra = AleappTsvParser().parse(apps)
    assert ra.records[0].package == "com.example.demo"  # type: ignore[attr-defined]
    assert len(ra.warnings) == 1
    contactos = tmp_path / "Contacts.tsv"
    contactos.write_text("Display Name\tPhone Number\nDemo\t+00 1\n", encoding="utf-8")
    assert AleappTsvParser().parse(contactos).records[0].display_name == "Demo"  # type: ignore[attr-defined]


def test_registro_y_validacion(tmp_path: Path) -> None:
    assert parsers_for(tmp_path / "x.meta.json") == []
    r = GetpropParser().parse(tmp_path / "no_existe.txt")
    assert r.errors and "no existe" in r.errors[0].message


@pytest.mark.parametrize("nombre", ["hashes.csv", "command.log", "afa_manifest.json"])
def test_registro_ignora_auxiliares(tmp_path: Path, nombre: str) -> None:
    (tmp_path / nombre).write_text("x", encoding="utf-8")
    assert parsers_for(tmp_path / nombre) == []
