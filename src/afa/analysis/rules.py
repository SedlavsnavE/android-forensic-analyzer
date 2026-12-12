"""Reglas de hallazgos de AFA (catálogo declarativo en :data:`RULES`).

Convenciones de certeza:

* ``fact``: el patrón se lee literalmente en la evidencia (un permiso concedido, un
  instalador registrado, una fecha de parche).
* ``inference``: se deduce (cruce de números por terminación, hora local con zona
  supuesta, depuración USB deducida del tipo de adquisición).
* ``suspicion``: patrón asociado a abuso que requiere valoración del perito (enlaces
  acortados en SMS).
"""

from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from typing import Any

from afa.analysis.config import PACKAGE_INSTALLERS
from afa.analysis.dataset import Sourced
from afa.analysis.findings import Match, Rule, RuleContext, Severity
from afa.analysis.patterns import find_links, find_otp, mask_code
from afa.core.models import Certainty
from afa.parsers.models import CallRecord, CallType, InstalledApp, SmsDirection, SmsMessage
from afa.parsers.normalize import phone_key

# --- permisos sensibles ------------------------------------------------------------------
PERMISSION_GROUPS: dict[str, frozenset[str]] = {
    "SMS": frozenset({"READ_SMS", "SEND_SMS", "RECEIVE_SMS", "RECEIVE_MMS", "RECEIVE_WAP_PUSH"}),
    "CALL_LOG": frozenset({"READ_CALL_LOG", "WRITE_CALL_LOG", "PROCESS_OUTGOING_CALLS"}),
    "CONTACTS": frozenset({"READ_CONTACTS", "WRITE_CONTACTS", "GET_ACCOUNTS"}),
    "LOCATION": frozenset(
        {"ACCESS_FINE_LOCATION", "ACCESS_COARSE_LOCATION", "ACCESS_BACKGROUND_LOCATION"}
    ),
    "RECORD_AUDIO": frozenset({"RECORD_AUDIO"}),
    "CAMERA": frozenset({"CAMERA"}),
    "ACCESSIBILITY": frozenset({"BIND_ACCESSIBILITY_SERVICE"}),
    "DEVICE_ADMIN": frozenset({"BIND_DEVICE_ADMIN"}),
}
HIGH_RISK_GROUPS = frozenset({"ACCESSIBILITY", "DEVICE_ADMIN"})
COMMUNICATION_GROUPS = frozenset({"SMS", "CALL_LOG"})
# Fuentes que informan del instalador / de permisos concedidos.
INSTALLER_SOURCES = frozenset({"adb_pm_list_detail", "adb_dumpsys_package", "androidqf_packages"})
GRANTED_SOURCES = frozenset({"adb_dumpsys_package"})


def permission_groups(permisos: tuple[str, ...]) -> dict[str, list[str]]:
    grupos: dict[str, list[str]] = defaultdict(list)
    for permiso in permisos:
        corto = permiso.rsplit(".", 1)[-1]
        for grupo, nombres in PERMISSION_GROUPS.items():
            if corto in nombres:
                grupos[grupo].append(corto)
    return dict(grupos)


def _apps_objetivo(ctx: RuleContext) -> Iterator[Sourced[InstalledApp]]:
    for a in ctx.dataset.apps:
        if a.record.is_system is False or (ctx.config.include_system_apps and a.record.is_system):
            yield a


def _tiene_fuente(app: InstalledApp, fuentes: frozenset[str]) -> bool:
    return any(s.startswith(tuple(fuentes)) for s in app.sources)


# --- reglas de aplicaciones --------------------------------------------------------------
def r_fuera_play(ctx: RuleContext) -> Iterator[Match]:
    for a in _apps_objetivo(ctx):
        app = a.record
        if app.installer in ctx.config.trusted_installers:
            continue
        if not _tiene_fuente(app, INSTALLER_SOURCES):
            continue  # sin fuente que informe del instalador: no se concluye nada
        if app.installer is None:
            sev, texto = Severity.MEDIUM, "sin instalador registrado (posible instalación manual)"
        elif app.installer in PACKAGE_INSTALLERS:
            sev, texto = Severity.MEDIUM, f"instalada desde un APK ({app.installer})"
        else:
            sev, texto = Severity.LOW, f"instalada por {app.installer}"
        yield Match(
            app.package,
            f"La aplicación de terceros {app.package} fue {texto}, no por Play Store.",
            [a],
            {"installer": app.installer, "version": app.version_name},
            severity=sev,
            certainty=app.certainty,
        )


def r_permisos(ctx: RuleContext) -> Iterator[Match]:
    for a in _apps_objetivo(ctx):
        app = a.record
        concedidos = permission_groups(app.granted_permissions)
        certeza = app.certainty
        base = "concedidos"
        if not concedidos and not _tiene_fuente(app, GRANTED_SOURCES):
            concedidos = permission_groups(app.requested_permissions)
            certeza, base = Certainty.INFERENCE, "solicitados (no consta si se concedieron)"
        # Los permisos de servicio (accesibilidad, administrador) se declaran, no se conceden.
        declarados = {
            g: p
            for g, p in permission_groups(app.requested_permissions).items()
            if g in HIGH_RISK_GROUPS
        }
        grupos = {**concedidos, **declarados}
        if not grupos:
            continue
        if HIGH_RISK_GROUPS & grupos.keys():
            sev = Severity.HIGH
        elif len(grupos) >= ctx.config.sensitive_groups_medium or (
            COMMUNICATION_GROUPS & grupos.keys()
        ):
            sev = Severity.MEDIUM
        else:
            sev = Severity.LOW
        yield Match(
            app.package,
            f"{app.package} tiene permisos sensibles {base}: {', '.join(sorted(grupos))}.",
            [a],
            {"groups": {g: sorted(set(p)) for g, p in sorted(grupos.items())}, "basis": base},
            severity=sev,
            certainty=certeza,
        )


def r_accesibilidad(ctx: RuleContext) -> Iterator[Match]:
    prop = ctx.dataset.prop("settings_secure", "enabled_accessibility_services")
    if prop is None or not prop.record.value:
        return
    apps = {a.record.package: a for a in ctx.dataset.apps}
    paquetes = sorted({s.split("/", 1)[0] for s in prop.record.value.split(":") if "/" in s})
    for paquete in paquetes:
        app = apps.get(paquete)
        sistema = bool(app and app.record.is_system)
        yield Match(
            paquete,
            f"El servicio de accesibilidad de {paquete} está activado"
            + (" (aplicación del sistema)." if sistema else "."),
            [prop, *([app] if app else [])],
            {"system_app": sistema},
            severity=Severity.INFO if sistema else Severity.HIGH,
        )


def r_recientes(ctx: RuleContext) -> Iterator[Match]:
    ref = ctx.dataset.reference_time
    if ref is None:
        return
    desde = ref - timedelta(days=ctx.config.recent_days)
    actualizadas: list[Sourced[InstalledApp]] = []
    for a in _apps_objetivo(ctx):
        app = a.record
        if app.first_install_utc and desde <= app.first_install_utc <= ref:
            dias = (ref - app.first_install_utc).days
            yield Match(
                app.package,
                f"{app.package} se instaló {dias} días antes de la adquisición.",
                [a],
                {"first_install_utc": app.first_install_utc.isoformat(), "days_before": dias},
                certainty=app.certainty,
            )
        elif app.last_update_utc and desde <= app.last_update_utc <= ref:
            actualizadas.append(a)
    if actualizadas:
        yield Match(
            None,
            f"{len(actualizadas)} aplicaciones de terceros se actualizaron en los "
            f"{ctx.config.recent_days} días previos a la adquisición.",
            actualizadas,
            {"packages": sorted(a.record.package for a in actualizadas)},
            severity=Severity.INFO,
            certainty=Certainty.INFERENCE
            if any(a.record.certainty is not Certainty.FACT for a in actualizadas)
            else Certainty.FACT,
        )


# --- reglas de comunicaciones ------------------------------------------------------------
def _certeza_hora(ctx: RuleContext) -> Certainty:
    return Certainty.INFERENCE if ctx.dataset.timezone[1] else Certainty.FACT


def r_rafagas(ctx: RuleContext) -> Iterator[Match]:
    ventana = timedelta(minutes=ctx.config.missed_burst_window_minutes)
    por_numero: dict[str, list[tuple[datetime, Sourced[CallRecord]]]] = defaultdict(list)
    for c in ctx.dataset.calls:
        r = c.record
        if r.call_type is CallType.MISSED and r.timestamp_utc:
            k = phone_key(r.number_normalized, ctx.config.phone_key_digits) or (
                r.number_normalized or "(oculto)"
            )
            por_numero[k].append((r.timestamp_utc, c))
    for clave, lista in sorted(por_numero.items()):
        lista.sort(key=lambda par: par[0])
        i = 0
        while i < len(lista):
            inicio = lista[i][0]
            j = i
            while j + 1 < len(lista) and lista[j + 1][0] - inicio <= ventana:
                j += 1
            grupo = [c for _, c in lista[i : j + 1]]
            if len(grupo) < ctx.config.missed_burst_count:
                i += 1
                continue
            numero = grupo[0].record.number_raw or clave
            yield Match(
                numero,
                f"{len(grupo)} llamadas perdidas del mismo número en menos de "
                f"{ctx.config.missed_burst_window_minutes} min "
                f"(desde {ctx.dataset.local(inicio):%Y-%m-%d %H:%M} hora del dispositivo).",
                grupo,
                {"count": len(grupo), "start_utc": inicio.isoformat()},
                certainty=_certeza_hora(ctx),
            )
            i = j + 1


def r_nocturna(ctx: RuleContext) -> Iterator[Match]:
    cfg = ctx.config
    eventos: list[Sourced[Any]] = []
    conteo: Counter[str] = Counter()
    for c in ctx.dataset.calls:
        ts = c.record.timestamp_utc
        if ts and cfg.is_night(ctx.dataset.local(ts).hour):
            eventos.append(c)
            conteo[f"call_{c.record.call_type.name.lower()}"] += 1
    for s in ctx.dataset.sms:
        ts = s.record.timestamp_utc
        if ts and cfg.is_night(ctx.dataset.local(ts).hour):
            eventos.append(s)
            conteo[f"sms_{s.record.direction.name.lower()}"] += 1
    if not eventos:
        return
    salientes = conteo["call_outgoing"] + conteo["sms_sent"]
    yield Match(
        None,
        f"{len(eventos)} eventos entre las {cfg.night_start_hour:02d}:00 y las "
        f"{cfg.night_end_hour:02d}:00 (hora del dispositivo), {salientes} iniciados "
        "desde el teléfono.",
        eventos,
        {"counts": dict(conteo), "outgoing": salientes},
        severity=Severity.LOW if salientes else Severity.INFO,
        certainty=_certeza_hora(ctx),
    )


def r_largas(ctx: RuleContext) -> Iterator[Match]:
    for c in ctx.dataset.calls:
        r = c.record
        if r.duration_seconds and r.duration_seconds >= ctx.config.long_call_seconds:
            minutos = r.duration_seconds // 60
            cuando = f" el {ctx.dataset.local(r.timestamp_utc):%Y-%m-%d}" if r.timestamp_utc else ""
            yield Match(
                r.number_raw,
                f"Llamada {r.call_type.name.lower()} de {minutos} min{cuando}.",
                [c],
                {"duration_seconds": r.duration_seconds, "call_type": r.call_type.name},
            )


def _sms_con(
    ctx: RuleContext, acortador: bool
) -> tuple[list[Sourced[SmsMessage]], Counter[str], dict[int, str]]:
    mensajes: list[Sourced[SmsMessage]] = []
    dominios: Counter[str] = Counter()
    notas: dict[int, str] = {}
    for s in ctx.dataset.sms:
        enlaces = [e for e in find_links(s.record.body) if e.shortener == acortador]
        if enlaces:
            notas[len(mensajes)] = "dominio: " + ", ".join(sorted({e.domain for e in enlaces}))
            mensajes.append(s)
            dominios.update({e.domain for e in enlaces})
    return mensajes, dominios, notas


def r_sms_acortador(ctx: RuleContext) -> Iterator[Match]:
    mensajes, dominios, notas = _sms_con(ctx, acortador=True)
    if mensajes:
        yield Match(
            None,
            f"{len(mensajes)} SMS contienen enlaces acortados ({', '.join(sorted(dominios))}): "
            "patrón habitual en campañas de smishing; revisar remitente y contexto.",
            mensajes,
            {"messages": len(mensajes), "domains": dict(dominios)},
            notes=notas,
        )


def r_sms_enlace(ctx: RuleContext) -> Iterator[Match]:
    mensajes, dominios, notas = _sms_con(ctx, acortador=False)
    if mensajes:
        yield Match(
            None,
            f"{len(mensajes)} SMS contienen enlaces a {len(dominios)} dominios distintos.",
            mensajes,
            {"messages": len(mensajes), "domains": dict(dominios.most_common(20))},
            notes=notas,
        )


def r_sms_otp(ctx: RuleContext) -> Iterator[Match]:
    mensajes: list[Sourced[SmsMessage]] = []
    notas: dict[int, str] = {}
    for s in ctx.dataset.sms:
        codigos = find_otp(s.record.body)
        if codigos:
            notas[len(mensajes)] = "código " + mask_code(codigos[0])
            mensajes.append(s)
    if mensajes:
        remitentes = {s.record.address_normalized for s in mensajes}
        yield Match(
            None,
            f"{len(mensajes)} SMS con patrón de código de verificación (OTP) de "
            f"{len(remitentes)} remitentes. Los códigos se muestran enmascarados.",
            mensajes,
            {"messages": len(mensajes), "senders": len(remitentes)},
            notes=notas,
        )


def r_sms_sin_enviados(ctx: RuleContext) -> Iterator[Match]:
    sms = ctx.dataset.sms
    if not sms or any(s.record.direction is not SmsDirection.RECEIVED for s in sms):
        return
    app_sms = ctx.dataset.prop_value("settings_secure", "sms_default_application")
    por_fuente: dict[object, Sourced[SmsMessage]] = {}
    for s in sms:
        por_fuente.setdefault(s.refs, s)
    yield Match(
        None,
        f"Los {len(sms)} SMS obtenidos del proveedor de telefonía son recibidos; no hay "
        "enviados, borradores ni salientes. Es una limitación de la fuente: las apps de "
        "mensajería con RCS/chat (p. ej. Google Messages) guardan esos mensajes en su base "
        "de datos privada, inaccesible sin root."
        + (f" App de SMS predeterminada: {app_sms}." if app_sms else ""),
        list(por_fuente.values()),
        {"received": len(sms), "default_sms_app": app_sms},
    )


def r_desconocidos(ctx: RuleContext) -> Iterator[Match]:
    for a in ctx.cross.unknown:
        if a.total < ctx.config.frequent_unknown_min:
            continue
        yield Match(
            a.display,
            f"Número no guardado en contactos con {len(a.calls)} llamadas y {len(a.sms)} SMS.",
            [*a.calls, *a.sms],
            {"calls": len(a.calls), "sms": len(a.sms), "key_digits": ctx.config.phone_key_digits},
        )


# --- reglas de sistema -------------------------------------------------------------------
def r_parche(ctx: RuleContext) -> Iterator[Match]:
    valor, fuente = ctx.dataset.system_value("security_patch")
    ref = ctx.dataset.reference_time
    if not valor or fuente is None or ref is None:
        return
    try:
        parche = date.fromisoformat(str(valor))
    except ValueError:
        return
    dias = (ref.date() - parche).days
    if dias > ctx.config.patch_max_age_days:
        yield Match(
            str(valor),
            f"El parche de seguridad ({valor}) tenía {dias} días en la fecha de adquisición "
            f"(umbral {ctx.config.patch_max_age_days}).",
            [fuente],
            {"security_patch": str(valor), "age_days": dias},
            severity=Severity.HIGH if dias > 365 else Severity.MEDIUM,
        )


def r_depuracion(ctx: RuleContext) -> Iterator[Match]:
    ds = ctx.dataset
    ajuste = ds.prop("settings_global", "adb_enabled")
    nota = " Es requisito para la adquisición lógica por ADB."
    if ajuste is not None and ajuste.record.value is not None:
        if ajuste.record.value.strip() == "1":
            yield Match("adb_enabled", "La depuración USB estaba activa." + nota, [ajuste])
        return
    for clave in ("persist.sys.usb.config", "sys.usb.config"):
        p = ds.prop("getprop", clave)
        if p and p.record.value and "adb" in p.record.value.split(","):
            yield Match(
                "adb_enabled",
                f"La configuración USB ({clave}) incluye adb: depuración USB activa." + nota,
                [p],
            )
            return
    if any(t == "android_adb_logical" for t in ds.evidence_types.values()):
        yield Match(
            "adb_enabled",
            "La depuración USB estaba activa durante la adquisición (deducido del uso de ADB)."
            + nota,
            [],
            certainty=Certainty.INFERENCE,
        )


def r_desarrollador(ctx: RuleContext) -> Iterator[Match]:
    p = ctx.dataset.prop("settings_global", "development_settings_enabled")
    if p is not None and (p.record.value or "").strip() == "1":
        yield Match(
            "development_settings_enabled", "Las opciones de desarrollador están activadas.", [p]
        )


FACT, INF, SUS = Certainty.FACT, Certainty.INFERENCE, Certainty.SUSPICION

RULES: tuple[Rule, ...] = (
    Rule(
        "app_fuera_play_store",
        "Aplicación de terceros instalada fuera de Play Store",
        "El instalador registrado no es Play Store: la app no pasó por su revisión. No implica "
        "malicia (tiendas del fabricante, APK legítimos), pero amplía la superficie de riesgo.",
        Severity.MEDIUM,
        FACT,
        r_fuera_play,
    ),
    Rule(
        "app_permisos_sensibles",
        "Aplicación de terceros con permisos sensibles",
        "Permisos que dan acceso a SMS, registro de llamadas, contactos, ubicación, micrófono, "
        "cámara, accesibilidad o administración del dispositivo.",
        Severity.LOW,
        FACT,
        r_permisos,
    ),
    Rule(
        "servicio_accesibilidad_activo",
        "Servicio de accesibilidad activado",
        "Un servicio de accesibilidad puede leer la pantalla y actuar sobre otras apps; es una "
        "técnica frecuente del stalkerware y troyanos bancarios.",
        Severity.HIGH,
        FACT,
        r_accesibilidad,
    ),
    Rule(
        "app_instalacion_reciente",
        "Instalación o actualización reciente",
        "Aplicaciones de terceros instaladas o actualizadas en los días previos a la "
        "adquisición, relevantes para acotar cambios recientes en el dispositivo.",
        Severity.LOW,
        FACT,
        r_recientes,
    ),
    Rule(
        "rafaga_llamadas_perdidas",
        "Ráfaga de llamadas perdidas del mismo número",
        "Varias llamadas perdidas consecutivas de un número en poco tiempo (insistencia, "
        "acoso o intentos de contacto urgentes).",
        Severity.LOW,
        FACT,
        r_rafagas,
    ),
    Rule(
        "actividad_nocturna",
        "Actividad en horario nocturno",
        "Llamadas y SMS en la franja nocturna configurada, en hora local del dispositivo.",
        Severity.LOW,
        FACT,
        r_nocturna,
    ),
    Rule(
        "llamada_larga",
        "Llamada de larga duración",
        "Llamadas con duración igual o superior al umbral configurado.",
        Severity.INFO,
        FACT,
        r_largas,
    ),
    Rule(
        "sms_enlace_acortado",
        "SMS con enlaces acortados",
        "Los acortadores ocultan el destino real del enlace; patrón típico de smishing.",
        Severity.MEDIUM,
        SUS,
        r_sms_acortador,
    ),
    Rule(
        "sms_enlace",
        "SMS con enlaces",
        "Mensajes que contienen URL o dominios web (solo se registra el dominio).",
        Severity.INFO,
        FACT,
        r_sms_enlace,
    ),
    Rule(
        "sms_codigo_otp",
        "SMS con códigos de verificación (OTP)",
        "Mensajes con patrón de código de un solo uso; indican cuentas o servicios asociados "
        "al número. El código nunca se muestra completo.",
        Severity.INFO,
        INF,
        r_sms_otp,
    ),
    Rule(
        "sms_sin_enviados_en_proveedor",
        "El proveedor de SMS no contiene mensajes enviados",
        "Limitación de adquisición: sin root solo se obtiene lo que expone content://sms.",
        Severity.INFO,
        FACT,
        r_sms_sin_enviados,
    ),
    Rule(
        "numero_desconocido_frecuente",
        "Número desconocido frecuente",
        "Número que no figura en contactos (comparando los últimos dígitos) con actividad "
        "igual o superior al umbral.",
        Severity.LOW,
        INF,
        r_desconocidos,
    ),
    Rule(
        "parche_seguridad_antiguo",
        "Parche de seguridad antiguo",
        "El nivel de parche supera la antigüedad máxima configurada respecto a la fecha de "
        "adquisición: el dispositivo puede ser vulnerable a fallos ya publicados.",
        Severity.MEDIUM,
        FACT,
        r_parche,
    ),
    Rule(
        "depuracion_usb_activa",
        "Depuración USB activa",
        "Con la depuración USB activa, un equipo autorizado puede extraer datos e instalar apps.",
        Severity.INFO,
        FACT,
        r_depuracion,
    ),
    Rule(
        "opciones_desarrollador_activas",
        "Opciones de desarrollador activadas",
        "Las opciones de desarrollador permiten cambiar ajustes avanzados del sistema.",
        Severity.INFO,
        FACT,
        r_desarrollador,
    ),
)

RULES_BY_ID = {r.id: r for r in RULES}
