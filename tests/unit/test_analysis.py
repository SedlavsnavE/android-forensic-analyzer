"""Análisis: estadísticas, cruces, reglas y línea temporal (solo datos sintéticos)."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from afa.analysis.config import AnalysisConfig
from afa.analysis.crossref import cross_reference
from afa.analysis.dataset import AcquisitionEvent, CaseDataset, CustodyEntry, Sourced, SourceRef
from afa.analysis.engine import analyze
from afa.analysis.findings import Finding, RuleContext, Severity, run_rules
from afa.analysis.patterns import find_links, find_otp, mask_code, mask_number
from afa.analysis.rules import RULES, RULES_BY_ID, permission_groups
from afa.analysis.statistics import app_origin
from afa.analysis.timeline import TimelineKind, build_timeline, filter_timeline
from afa.core.models import Certainty
from afa.parsers.models import (
    ArtifactRecord,
    CallRecord,
    CallType,
    Contact,
    ContactNumber,
    InstalledApp,
    Property,
    SmsDirection,
    SmsMessage,
    SystemInfo,
)

EV = "ev0001"
REF = SourceRef(EV, "evidence/x/raw/fuente.txt", "a" * 64)
ADQ = datetime(2026, 6, 30, 12, 0, tzinfo=UTC)
TZ = "Europe/Madrid"  # UTC+2 en verano
N1, N2, N3 = "+15550100001", "+15550100002", "+15550100003"


def s(rec: ArtifactRecord) -> Sourced[Any]:
    return Sourced(rec, EV, (REF,))


def llamada(
    i: int, numero: str | None, ts: datetime | None, tipo: CallType, dur: int = 0
) -> Sourced[Any]:
    return s(
        CallRecord(
            call_id=str(i),
            number_raw=numero,
            number_normalized=numero,
            timestamp_utc=ts,
            timestamp_raw=None,
            duration_seconds=dur,
            call_type=tipo,
            type_code=int(tipo),
        )
    )


def sms(
    i: int,
    numero: str,
    ts: datetime | None,
    cuerpo: str,
    d: SmsDirection = SmsDirection.RECEIVED,
) -> Sourced[Any]:
    return s(
        SmsMessage(
            message_id=str(i),
            address_raw=numero,
            address_normalized=numero,
            timestamp_utc=ts,
            timestamp_raw=None,
            direction=d,
            type_code=int(d),
            body=cuerpo,
        )
    )


def contacto(i: int, nombre: str, *numeros: str) -> Sourced[Any]:
    return s(
        Contact(
            contact_id=str(i),
            display_name=nombre,
            numbers=tuple(ContactNumber(number_raw=n, number_normalized=n) for n in numeros),
        )
    )


def app(paquete: str, **kw: object) -> Sourced[Any]:
    kw.setdefault("sources", ("adb_dumpsys_package",))
    return s(InstalledApp(package=paquete, **kw))  # type: ignore[arg-type]


def prop(ns: str, clave: str, valor: str | None) -> Sourced[Any]:
    return s(Property(namespace=ns, key=clave, value=valor))


def dataset(**kw: object) -> CaseDataset:
    kw.setdefault("system", [s(SystemInfo(timezone=TZ, security_patch="2026-05-01"))])
    kw.setdefault(
        "acquisitions", [AcquisitionEvent(EV, "ADB", "android_adb_logical", ADQ, "b" * 64)]
    )
    kw.setdefault("evidence_types", {EV: "android_adb_logical"})
    return CaseDataset(**kw)  # type: ignore[arg-type]


def evaluar(rule_id: str, ds: CaseDataset, cfg: AnalysisConfig | None = None) -> list[Finding]:
    cfg = cfg or AnalysisConfig()
    return run_rules(RuleContext(ds, cfg, cross_reference(ds, cfg)), [RULES_BY_ID[rule_id]])


def t(h: int, m: int = 0, dia: int = 10) -> datetime:
    return datetime(2026, 6, dia, h, m, tzinfo=UTC)


# --- patrones ----------------------------------------------------------------------------
def test_patrones_enlaces_otp_y_enmascarado() -> None:
    enlaces = find_links("Pague aquí https://bit.ly/abc o visite www.example.com y ejemplo.org")
    assert [(e.domain, e.shortener) for e in enlaces] == [
        ("bit.ly", True),
        ("example.com", False),
        ("ejemplo.org", False),
    ]
    assert find_links("escriba a demo@example.com, total 12.50") == []
    assert find_links(None) == []
    assert find_otp("Su código de verificación es 482913. No lo comparta") == ["482913"]
    assert find_otp("Pedido 482913 enviado") == []  # sin palabra clave
    assert find_otp("Your code: 12-34-56") == []
    assert mask_code("482913") == "••••••"
    assert mask_number("+15550100001") == "••••••••001"
    assert mask_number(None) == "(desconocido)"
    assert mask_number("12") == "••"


def test_grupos_de_permisos() -> None:
    g = permission_groups(("android.permission.READ_SMS", "android.permission.CAMERA", "x.Y"))
    assert g == {"SMS": ["READ_SMS"], "CAMERA": ["CAMERA"]}


# --- estadísticas y cruces ---------------------------------------------------------------
def test_estadisticas_y_cruces() -> None:
    ds = dataset(
        contacts=[contacto(1, "Ana Demo", "555 0100 001"), contacto(2, "Sin Actividad", N3)],
        calls=[
            llamada(1, N1, t(10), CallType.OUTGOING, 60),
            llamada(2, N1, t(11), CallType.INCOMING, 120),
            llamada(3, N2, t(12), CallType.MISSED),
            llamada(4, N2, None, CallType.MISSED),
        ],
        sms=[
            sms(1, N2, t(23), "hola"),
            sms(2, "BANCO", t(9), "aviso"),
            sms(2, "BANCO", t(9), "aviso"),  # duplicado entre fuentes: se descarta
        ],
        apps=[
            app("com.example.play", installer="com.android.vending", is_system=False),
            app("com.example.apk", installer=None, is_system=False),
            app("com.example.store", installer="com.example.market", is_system=False),
            app("com.android.settings", is_system=True),
        ],
    )
    r = analyze(ds)
    st = r.statistics
    assert st.timezone == TZ and not st.timezone_assumed
    assert st.totals == {"contacts": 2, "contact_numbers": 2, "calls": 4, "sms": 2, "apps": 4}
    assert st.calls_by_type == {"OUTGOING": 1, "INCOMING": 1, "MISSED": 2}
    assert st.call_duration_total_seconds == 180
    assert st.call_duration_mean_seconds == 90.0
    assert st.sms_by_direction == {"RECEIVED": 2}
    assert st.events_without_timestamp == 1
    # 10:00 UTC = 12:00 en Madrid (verano); 23:00 UTC del día 10 = 01:00 del 11 (jueves)
    assert st.activity_by_hour["calls"][12] == 1
    assert st.activity_by_hour["sms"][1] == 1
    assert st.activity_by_weekday["sms"][3] == 1
    assert st.apps_by_origin == {
        "play_store": 1,
        "other_installer": 1,
        "unknown_installer": 1,
        "system": 1,
    }
    # Cruce por los últimos 9 dígitos: N1 coincide con "555 0100 001" del contacto
    assert st.top_by_calls[0].label == "Ana Demo" and st.top_by_calls[0].in_contacts
    assert st.crossref == {
        "numbers_with_activity": 2,
        "unknown_numbers": 1,
        "contacts_without_activity": 1,
        "service_senders": 1,
    }
    assert st.crossref_certainty is Certainty.INFERENCE
    assert app_origin(InstalledApp(package="x", is_system=True), AnalysisConfig()) == "system"


def test_zona_desconocida_se_supone_utc() -> None:
    ds = dataset(system=[], calls=[llamada(1, N1, t(2), CallType.OUTGOING, 10)])
    assert ds.timezone[1] is True
    (h,) = evaluar("actividad_nocturna", ds)
    assert h.certainty is Certainty.INFERENCE


# --- reglas de aplicaciones --------------------------------------------------------------
def test_regla_fuera_de_play_store() -> None:
    ds = dataset(
        apps=[
            app("com.example.play", installer="com.android.vending", is_system=False),
            app("com.example.apk", installer=None, is_system=False),
            app(
                "com.example.pi",
                installer="com.google.android.packageinstaller",
                is_system=False,
            ),
            app("com.example.store", installer="com.example.market", is_system=False),
            app("com.example.sinfuente", is_system=False, sources=("adb_pm_list_third_party",)),
            app("com.android.sys", installer=None, is_system=True),
        ]
    )
    hallazgos = {h.subject: h for h in evaluar("app_fuera_play_store", ds)}
    assert set(hallazgos) == {"com.example.apk", "com.example.pi", "com.example.store"}
    assert hallazgos["com.example.apk"].severity is Severity.MEDIUM
    assert hallazgos["com.example.pi"].severity is Severity.MEDIUM
    assert hallazgos["com.example.store"].severity is Severity.LOW
    h = hallazgos["com.example.apk"]
    assert h.certainty is Certainty.FACT
    assert h.support[0].sha256 == "a" * 64 and h.support[0].source_path == REF.path
    assert h.support[0].record_ref == "app:com.example.apk"
    # Incluir apps del sistema por configuración
    cfg = AnalysisConfig(include_system_apps=True)
    assert "com.android.sys" in {h.subject for h in evaluar("app_fuera_play_store", ds, cfg)}


def test_regla_permisos_sensibles() -> None:
    p = "android.permission."
    ds = dataset(
        apps=[
            app("com.example.cam", is_system=False, granted_permissions=(p + "CAMERA",)),
            app("com.example.sms", is_system=False, granted_permissions=(p + "READ_SMS",)),
            app(
                "com.example.muchos",
                is_system=False,
                granted_permissions=(p + "CAMERA", p + "RECORD_AUDIO", p + "ACCESS_FINE_LOCATION"),
            ),
            app(
                "com.example.acc",
                is_system=False,
                requested_permissions=(p + "BIND_ACCESSIBILITY_SERVICE",),
            ),
            app(
                "com.example.solicitado",
                is_system=False,
                requested_permissions=(p + "READ_CONTACTS",),
                sources=("androidqf_packages_json",),
            ),
            app("com.example.nada", is_system=False, granted_permissions=(p + "INTERNET",)),
            app("com.android.sys", is_system=True, granted_permissions=(p + "READ_SMS",)),
        ]
    )
    h = {x.subject: x for x in evaluar("app_permisos_sensibles", ds)}
    assert set(h) == {
        "com.example.cam",
        "com.example.sms",
        "com.example.muchos",
        "com.example.acc",
        "com.example.solicitado",
    }
    assert h["com.example.cam"].severity is Severity.LOW
    assert h["com.example.sms"].severity is Severity.MEDIUM
    assert h["com.example.muchos"].severity is Severity.MEDIUM
    assert h["com.example.acc"].severity is Severity.HIGH
    assert h["com.example.solicitado"].certainty is Certainty.INFERENCE
    assert h["com.example.sms"].details["groups"] == {"SMS": ["READ_SMS"]}


def test_regla_accesibilidad() -> None:
    ds = dataset(
        apps=[app("com.example.spy", is_system=False), app("com.android.talk", is_system=True)],
        properties=[
            prop(
                "settings_secure",
                "enabled_accessibility_services",
                "com.example.spy/.Svc:com.android.talk/.T",
            )
        ],
    )
    h = {x.subject: x for x in evaluar("servicio_accesibilidad_activo", ds)}
    assert h["com.example.spy"].severity is Severity.HIGH
    assert h["com.android.talk"].severity is Severity.INFO
    assert evaluar("servicio_accesibilidad_activo", dataset()) == []


def test_regla_instalaciones_recientes() -> None:
    ds = dataset(
        apps=[
            app("com.example.nueva", is_system=False, first_install_utc=ADQ - timedelta(days=3)),
            app(
                "com.example.vieja",
                is_system=False,
                first_install_utc=ADQ - timedelta(days=400),
                last_update_utc=ADQ - timedelta(days=5),
            ),
            app("com.example.antigua", is_system=False, first_install_utc=ADQ - timedelta(days=90)),
        ]
    )
    h = evaluar("app_instalacion_reciente", ds)
    instalada = next(x for x in h if x.subject == "com.example.nueva")
    assert instalada.severity is Severity.LOW and instalada.details["days_before"] == 3
    actualizadas = next(x for x in h if x.subject is None)
    assert actualizadas.severity is Severity.INFO
    assert actualizadas.details["packages"] == ["com.example.vieja"]
    assert len(h) == 2
    assert evaluar("app_instalacion_reciente", dataset(acquisitions=[], apps=ds.apps)) == []


# --- reglas de comunicaciones ------------------------------------------------------------
def test_regla_rafaga_llamadas_perdidas() -> None:
    perdidas = [llamada(i, N1, t(10, i * 10), CallType.MISSED) for i in range(4)]
    otras = [
        llamada(10, N2, t(10), CallType.MISSED),
        llamada(11, N2, t(13), CallType.MISSED),
        llamada(12, N2, t(16), CallType.MISSED),  # separadas: no es ráfaga
        llamada(13, N1, t(10, 5), CallType.INCOMING),
    ]
    (h,) = evaluar("rafaga_llamadas_perdidas", dataset(calls=perdidas + otras))
    assert h.subject == N1 and h.details["count"] == 4
    assert h.support_total == 4
    cfg = AnalysisConfig(missed_burst_count=5)
    assert evaluar("rafaga_llamadas_perdidas", dataset(calls=perdidas), cfg) == []


def test_regla_actividad_nocturna() -> None:
    # 23:30 UTC = 01:30 Madrid (noche); 10:00 UTC = 12:00 (día)
    ds = dataset(
        calls=[
            llamada(1, N1, t(23, 30), CallType.OUTGOING, 30),
            llamada(2, N1, t(10), CallType.OUTGOING, 30),
        ],
        sms=[sms(1, N2, t(1), "x")],
    )
    (h,) = evaluar("actividad_nocturna", ds)
    assert h.details["counts"] == {"call_outgoing": 1, "sms_received": 1}
    assert h.severity is Severity.LOW and h.certainty is Certainty.FACT
    (solo_recibidos,) = evaluar("actividad_nocturna", dataset(sms=[sms(1, N2, t(1), "x")]))
    assert solo_recibidos.severity is Severity.INFO
    assert evaluar("actividad_nocturna", dataset(calls=[ds.calls[1]])) == []
    assert AnalysisConfig(night_start_hour=22, night_end_hour=6).is_night(23)


def test_regla_llamadas_largas() -> None:
    ds = dataset(
        calls=[
            llamada(1, N1, t(10), CallType.INCOMING, 3600),
            llamada(2, N1, t(11), CallType.OUTGOING, 600),
        ]
    )
    (h,) = evaluar("llamada_larga", ds)
    assert h.details["duration_seconds"] == 3600 and h.severity is Severity.INFO
    assert len(evaluar("llamada_larga", ds, AnalysisConfig(long_call_seconds=300))) == 2


def test_reglas_sms_enlaces_y_otp_sin_contenido() -> None:
    ds = dataset(
        sms=[
            sms(1, N1, t(10), "Su paquete: https://bit.ly/x1"),
            sms(2, N1, t(11), "Info en www.example.com"),
            sms(3, "BANCO", t(12), "Su código de verificación es 482913"),
            sms(4, N2, t(13), "hola"),
        ]
    )
    (acortado,) = evaluar("sms_enlace_acortado", ds)
    assert acortado.severity is Severity.MEDIUM and acortado.certainty is Certainty.SUSPICION
    assert acortado.details["domains"] == {"bit.ly": 1}
    (enlace,) = evaluar("sms_enlace", ds)
    assert enlace.details == {"messages": 1, "domains": {"example.com": 1}}
    (otp,) = evaluar("sms_codigo_otp", ds)
    assert otp.support[0].note == "código ••••••"
    # Ningún hallazgo contiene el texto ni el código completo
    for h in (acortado, enlace, otp):
        volcado = h.model_dump_json()
        assert "482913" not in volcado and "paquete" not in volcado


def test_regla_sms_sin_enviados() -> None:
    recibidos = [sms(1, N1, t(10), "a"), sms(2, N2, t(11), "b")]
    ds = dataset(
        sms=recibidos,
        properties=[prop("settings_secure", "sms_default_application", "com.example.msg")],
    )
    (h,) = evaluar("sms_sin_enviados_en_proveedor", ds)
    assert h.details == {"received": 2, "default_sms_app": "com.example.msg"}
    assert h.support_total == 1  # una referencia por archivo fuente
    con_enviado = dataset(sms=[*recibidos, sms(3, N1, t(12), "c", SmsDirection.SENT)])
    assert evaluar("sms_sin_enviados_en_proveedor", con_enviado) == []
    assert evaluar("sms_sin_enviados_en_proveedor", dataset()) == []


def test_regla_numero_desconocido_frecuente() -> None:
    ds = dataset(
        contacts=[contacto(1, "Ana Demo", N1)],
        calls=[llamada(i, N2, t(10, i), CallType.INCOMING, 5) for i in range(3)]
        + [llamada(10 + i, N1, t(11, i), CallType.INCOMING, 5) for i in range(6)],
        sms=[sms(i, N2, t(12, i), "x") for i in range(2)] + [sms(9, "12345", t(13), "corto")],
    )
    (h,) = evaluar("numero_desconocido_frecuente", ds)
    assert h.subject == N2 and h.details["calls"] == 3 and h.details["sms"] == 2
    assert h.certainty is Certainty.INFERENCE
    assert evaluar("numero_desconocido_frecuente", ds, AnalysisConfig(frequent_unknown_min=6)) == []


# --- reglas de sistema -------------------------------------------------------------------
def test_regla_parche_antiguo() -> None:
    assert evaluar("parche_seguridad_antiguo", dataset()) == []  # 60 días
    viejo = dataset(system=[s(SystemInfo(timezone=TZ, security_patch="2026-01-01"))])
    (h,) = evaluar("parche_seguridad_antiguo", viejo)
    assert h.severity is Severity.MEDIUM and h.details["age_days"] == 180
    muy_viejo = dataset(system=[s(SystemInfo(security_patch="2024-01-01"))])
    assert evaluar("parche_seguridad_antiguo", muy_viejo)[0].severity is Severity.HIGH
    raro = dataset(system=[s(SystemInfo(security_patch="desconocido"))])
    assert evaluar("parche_seguridad_antiguo", raro) == []


def test_regla_depuracion_usb_y_desarrollador() -> None:
    (h,) = evaluar(
        "depuracion_usb_activa",
        dataset(properties=[prop("settings_global", "adb_enabled", "1")]),
    )
    assert h.certainty is Certainty.FACT and h.support_total == 1
    assert (
        evaluar(
            "depuracion_usb_activa",
            dataset(properties=[prop("settings_global", "adb_enabled", "0")]),
        )
        == []
    )
    (g,) = evaluar(
        "depuracion_usb_activa",
        dataset(
            properties=[prop("getprop", "persist.sys.usb.config", "mtp,adb")],
            evidence_types={EV: "androidqf_extraction"},
        ),
    )
    assert g.certainty is Certainty.FACT
    (i,) = evaluar("depuracion_usb_activa", dataset())
    assert i.certainty is Certainty.INFERENCE and i.support == ()
    assert evaluar("depuracion_usb_activa", dataset(evidence_types={})) == []
    (d,) = evaluar(
        "opciones_desarrollador_activas",
        dataset(properties=[prop("settings_global", "development_settings_enabled", "1")]),
    )
    assert d.severity is Severity.INFO


# --- motor y línea temporal --------------------------------------------------------------
def test_motor_orden_ids_estables_y_reglas_desactivadas() -> None:
    ds = dataset(
        apps=[app("com.example.apk", installer=None, is_system=False)],
        calls=[llamada(1, N1, t(10), CallType.INCOMING, 4000)],
    )
    r1, r2 = analyze(ds), analyze(ds)
    assert [h.finding_id for h in r1.findings] == [h.finding_id for h in r2.findings]
    assert r1.findings[0].severity is Severity.MEDIUM  # ordenados de mayor a menor
    assert r1.by_severity()["medio"] == 1
    assert "llamada_larga" in r1.by_rule()
    cfg = AnalysisConfig(disabled_rules=("llamada_larga",))
    assert "llamada_larga" not in analyze(ds, cfg).by_rule()
    assert len({r.id for r in RULES}) == len(RULES) == 15


def test_limite_de_soporte() -> None:
    ds = dataset(sms=[sms(i, N1, t(10, i), f"Ver www.example{i}.com") for i in range(30)])
    (h,) = evaluar("sms_enlace", ds, AnalysisConfig(max_support_items=5))
    assert len(h.support) == 5 and h.support_total == 30


def test_linea_temporal_y_filtros() -> None:
    ds = dataset(
        calls=[llamada(1, N1, t(10), CallType.MISSED), llamada(2, N1, None, CallType.MISSED)],
        sms=[sms(1, N2, t(9), "texto privado")],
        apps=[
            app(
                "com.example.a",
                first_install_utc=t(8),
                last_update_utc=t(11),
                version_name="2.0",
            )
        ],
        custody=[CustodyEntry(1, ADQ + timedelta(minutes=1), "CASE_CREATED", None, "c" * 64)],
    )
    eventos = build_timeline(ds)
    assert [e.kind for e in eventos] == [
        TimelineKind.APP_INSTALL,
        TimelineKind.SMS,
        TimelineKind.CALL,
        TimelineKind.APP_UPDATE,
        TimelineKind.ACQUISITION,
        TimelineKind.CUSTODY,
    ]
    assert "texto privado" not in "".join(e.model_dump_json() for e in eventos)
    llamada_ev = eventos[2]
    assert llamada_ev.title == "Llamada perdida" and llamada_ev.source_sha256 == "a" * 64
    assert [e.kind for e in filter_timeline(eventos, kinds=["call", "sms"])] == [
        TimelineKind.SMS,
        TimelineKind.CALL,
    ]
    assert len(filter_timeline(eventos, start=t(9), end=t(10))) == 2
    with pytest.raises(ValueError):
        filter_timeline(eventos, kinds=["inexistente"])
