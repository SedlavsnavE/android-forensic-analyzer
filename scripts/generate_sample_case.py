"""Genera un CASO SINTÉTICO completo para capturas, README y vídeo.

Todos los datos son inventados: dispositivo ficticio (DemoBrand AFA-Demo), números con el
prefijo internacional +999 (no asignado), nombres combinados al azar y mensajes de
ejemplo. No contiene ningún dato personal real.

Flujo (el mismo que con un teléfono real):

1. Escribe en ``sample_data/synthetic_device/`` la salida de cada comando ADB del plan de
   adquisición (determinista, semilla fija).
2. Simula el dispositivo con un ``AdbRunner`` que responde con esos archivos y ejecuta la
   adquisición lógica real: copia, hashes SHA-256, manifiesto, solo lectura y custodia.
3. Parsea la evidencia (con verificación previa de integridad) y ejecuta el análisis.

Uso::

    python scripts/generate_sample_case.py [--cases-dir DIR] [--only-data]
"""

import argparse
import json
import random
import sys
import zlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from afa.acquisition.adb_acquisition import (  # noqa: E402
    PLAN,
)
from afa.tools.adb import AdbResult  # noqa: E402

SALIDA = RAIZ / "sample_data" / "synthetic_device"
SERIAL = "AFADEMO0001"
TZ = ZoneInfo("Europe/Madrid")
FECHA_DISPOSITIVO = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
SEMILLA = 2026

NOMBRES = [
    "Lucía",
    "Ana",
    "Marta",
    "Elena",
    "Sofía",
    "Paula",
    "Clara",
    "Irene",
    "Laura",
    "Nuria",
    "Carmen",
    "Julia",
    "Alba",
    "Sara",
    "Noa",
    "Hugo",
    "Mateo",
    "Leo",
    "Daniel",
    "Pablo",
    "Álvaro",
    "Adrián",
    "Diego",
    "Mario",
    "Bruno",
    "Marcos",
    "Iván",
    "Raúl",
    "Óscar",
    "Tomás",
]
APELLIDOS = [
    "Demo",
    "Prueba",
    "Ejemplo",
    "Ficticio",
    "Muestra",
    "Ensayo",
    "Modelo",
    "Simulado",
    "Test",
    "Patrón",
    "Piloto",
    "Boceto",
]
SISTEMA = [
    "android",
    "settings",
    "phone",
    "systemui",
    "launcher3",
    "providers.contacts",
    "providers.telephony",
    "providers.media",
    "providers.downloads",
    "providers.calendar",
    "bluetooth",
    "nfc",
    "camera2",
    "gallery3d",
    "dialer",
    "messaging",
    "contacts",
    "calendar",
    "deskclock",
    "calculator",
    "documentsui",
    "packageinstaller",
    "permissioncontroller",
    "inputmethod.latin",
    "printspooler",
    "shell",
    "wallpaper.livepicker",
    "location.fused",
    "networkstack",
    "captiveportallogin",
    "vpndialogs",
    "keychain",
    "externalstorage",
    "backupconfirm",
    "sharedstoragebackup",
    "emergency",
    "cellbroadcastreceiver",
    "se",
    "stk",
    "mtp",
    "companiondevicemanager",
    "credentialmanager",
    "healthconnect.controller",
    "managedprovisioning",
    "wallpapercropper",
    "soundpicker",
    "storagemanager",
    "traceur",
    "dreams.basic",
    "egg",
    "simappdialog",
    "carrierconfig",
    "ons",
    "hotspot2.osulogin",
    "bips",
    "smspush",
    "proxyhandler",
    "htmlviewer",
    "musicfx",
    "statementservice",
    "dynsystem",
    "localtransport",
    "pacprocessor",
    "certinstaller",
    "devicediagnostics",
    "intentresolver",
    "wifi.resources",
    "theme.icon.circle",
    "theme.icon.square",
    "theme.font.serif",
    "overlay.navbar.gestural",
    "overlay.navbar.threebutton",
    "overlay.display.cutout",
]
TERCEROS = [
    # (paquete, instalador, permisos concedidos)
    ("com.demo.mensajeria", "com.android.vending", "READ_CONTACTS CAMERA RECORD_AUDIO"),
    ("com.demo.mapas", "com.android.vending", "ACCESS_FINE_LOCATION ACCESS_COARSE_LOCATION"),
    ("com.demo.banco", "com.android.vending", "CAMERA"),
    ("com.demo.fotos", "com.android.vending", "CAMERA READ_MEDIA_IMAGES"),
    ("com.demo.musica", "com.android.vending", "POST_NOTIFICATIONS"),
    ("com.demo.notas", "com.android.vending", ""),
    ("com.demo.correo", "com.android.vending", "READ_CONTACTS GET_ACCOUNTS"),
    ("com.demo.tiempo", "com.android.vending", "ACCESS_COARSE_LOCATION"),
    ("com.demo.red.social", "com.android.vending", "CAMERA RECORD_AUDIO READ_CONTACTS"),
    ("com.demo.video", "com.android.vending", ""),
    ("com.demo.compras", "com.android.vending", "ACCESS_COARSE_LOCATION"),
    ("com.demo.taxi", "com.android.vending", "ACCESS_FINE_LOCATION CALL_PHONE"),
    ("com.demo.deporte", "com.android.vending", "ACCESS_FINE_LOCATION ACTIVITY_RECOGNITION"),
    ("com.demo.lector", "com.android.vending", ""),
    ("com.demo.traductor", "com.android.vending", "RECORD_AUDIO CAMERA"),
    ("com.demo.escaner", "com.android.vending", "CAMERA"),
    ("com.demo.agenda", "com.android.vending", "READ_CALENDAR"),
    ("com.demo.juego.puzle", "com.android.vending", ""),
    ("com.demo.juego.cartas", "com.android.vending", ""),
    ("com.demo.podcast", "com.android.vending", ""),
    ("com.demo.nube", "com.android.vending", "READ_MEDIA_IMAGES"),
    ("com.demo.vpn", "com.android.vending", ""),
    ("com.demo.linterna", "com.android.vending", "CAMERA"),
    ("com.demo.recetas", "com.android.vending", ""),
    ("com.demo.idiomas", "com.android.vending", "RECORD_AUDIO"),
    ("com.demo.citas", "com.android.vending", "ACCESS_FINE_LOCATION CAMERA"),
    ("com.demo.llamadas.bloqueo", "com.android.vending", "READ_CALL_LOG READ_CONTACTS"),
    ("com.demo.sms.backup", "com.android.vending", "READ_SMS READ_CALL_LOG READ_CONTACTS"),
    ("com.demo.tienda.alternativa", "com.demo.market", ""),
    ("com.demo.juego.mod", "com.demo.market", "ACCESS_FINE_LOCATION"),
    ("com.demo.descargas.apk", "com.google.android.packageinstaller", "READ_MEDIA_IMAGES"),
    (
        "com.demo.rastreador",
        None,
        "ACCESS_FINE_LOCATION ACCESS_BACKGROUND_LOCATION "
        "READ_SMS READ_CALL_LOG READ_CONTACTS RECORD_AUDIO",
    ),
    ("com.demo.utilidad.oculta", None, "RECEIVE_SMS READ_CONTACTS"),
    ("com.demo.vpn.gratis", "com.google.android.packageinstaller", ""),
    ("com.demo.wallpaper", "com.android.vending", ""),
    ("com.demo.calculadora.pro", "com.android.vending", ""),
    ("com.demo.radio", "com.android.vending", "RECORD_AUDIO"),
    ("com.demo.finanzas", "com.android.vending", "CAMERA"),
    ("com.demo.salud", "com.android.vending", "ACTIVITY_RECOGNITION BODY_SENSORS"),
    ("com.demo.chat.seguro", "com.android.vending", "READ_CONTACTS CAMERA RECORD_AUDIO"),
]
SERVICIO_ACCESIBILIDAD = "com.demo.rastreador"
MENSAJES = (
    "¿Quedamos mañana a las {h}?",
    "Ya he llegado, te espero en la entrada",
    "Gracias por todo, hablamos luego",
    "¿Has visto el documento que te mandé?",
    "Llego en 10 minutos",
    "Perfecto, nos vemos el {d}",
    "Te llamo cuando salga de la reunión",
    "Feliz cumpleaños, que pases un gran día",
    "¿Puedes comprar pan, leche y fruta?",
    "Recuerda la cita del médico el {d} a las {h}",
)
SERVICIO = (
    ("DEMOBANCO", "Tu código de verificación es {otp}. No lo compartas con nadie."),
    ("DEMOBANCO", "Compra de 23,50 EUR con tu tarjeta. Si no la reconoces llama al banco."),
    ("DEMOPAQ", "Tu paquete está en reparto. Sigue el envío en https://www.example.com/envio"),
    ("DEMOPAQ", "Entrega fallida. Reprograma aquí: https://bit.ly/demo-envio"),
    ("DEMOTEL", "Tu factura de noviembre ya está disponible en www.example.org/factura"),
    ("DEMOAUTH", "{otp} es tu código de acceso. Caduca en 5 minutos."),
)


MALICIOSO = "<script>alert('AFA')</script><img src=x onerror=alert(1)> Prueba de escape"


def ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def numero(r: random.Random) -> str:
    return f"+999 6{r.randint(10, 99)} {r.randint(100, 999)} {r.randint(100, 999)}"


@dataclass
class Generador:
    r: random.Random = field(default_factory=lambda: random.Random(SEMILLA))  # noqa: S311 - datos de ejemplo

    def contactos(self) -> tuple[str, list[tuple[str, str]]]:
        filas, agenda, n = [], [], 0
        usados: set[str] = set()
        for cid in range(1, 61):
            nombre = f"{self.r.choice(NOMBRES)} {self.r.choice(APELLIDOS)}"
            if nombre in usados:
                nombre += f" {cid}"
            usados.add(nombre)
            for _ in range(1 if self.r.random() < 0.8 else 2):
                num = numero(self.r)
                agenda.append((nombre, num))
                tipo = self.r.choice((1, 2, 3))
                filas.append(
                    f"Row: {n} _id={100 + n}, contact_id={cid}, raw_contact_id={cid}, "
                    f"display_name={nombre}, data1={num}, data2={tipo}, data3=NULL"
                )
                n += 1
        return "\n".join(filas) + "\n", agenda

    def llamadas(self, agenda: list[tuple[str, str]]) -> str:
        desconocidos = [numero(self.r) for _ in range(12)]
        eventos: list[tuple[datetime, str, str | None, int, int]] = []
        for _ in range(138):
            if self.r.random() < 0.75:
                nombre, num = self.r.choice(agenda[:30])
            else:
                nombre, num = None, self.r.choice(desconocidos[:6])
            cuando = FECHA_DISPOSITIVO - timedelta(minutes=self.r.randint(60, 60 * 24 * 90))
            tipo = self.r.choices((1, 2, 3, 5), weights=(40, 40, 15, 5))[0]
            dur = self.r.randint(15, 900) if tipo in (1, 2) else 0
            eventos.append((cuando, num, nombre, dur, tipo))
        # Ráfaga de llamadas perdidas de un número desconocido
        base = FECHA_DISPOSITIVO - timedelta(days=3, hours=2)
        for i in range(5):
            eventos.append((base + timedelta(minutes=6 * i), desconocidos[6], None, 0, 3))
        # Llamadas nocturnas (00:00-05:00 hora local) y largas
        for i in range(4):
            noche = datetime(2026, 11, 20 + i, 2, 15, tzinfo=TZ).astimezone(UTC)
            eventos.append((noche, desconocidos[7], None, 240, 2))
        eventos.append((FECHA_DISPOSITIVO - timedelta(days=9), agenda[0][1], agenda[0][0], 4200, 1))
        eventos.append(
            (FECHA_DISPOSITIVO - timedelta(days=20), agenda[1][1], agenda[1][0], 2700, 2)
        )
        eventos.sort(key=lambda e: e[0])
        return (
            "\n".join(
                f"Row: {i} _id={i + 1}, number={num}, date={ms(cuando)}, duration={dur}, "
                f"type={tipo}, name={nombre or 'NULL'}"
                for i, (cuando, num, nombre, dur, tipo) in enumerate(eventos)
            )
            + "\n"
        )

    def sms(self, agenda: list[tuple[str, str]]) -> str:
        filas: list[tuple[datetime, str, int, str]] = []
        hilos: dict[str, int] = {}
        for _ in range(250):
            _, num = self.r.choice(agenda[:25])
            cuando = FECHA_DISPOSITIVO - timedelta(minutes=self.r.randint(30, 60 * 24 * 60))
            texto = self.r.choice(MENSAJES).format(
                h=f"{self.r.randint(8, 21)}:{self.r.choice(('00', '30'))}",
                d=f"{self.r.randint(1, 28)}/{self.r.randint(1, 12)}",
            )
            filas.append((cuando, num, self.r.choice((1, 2)), texto))
        for _ in range(50):
            remitente, plantilla = self.r.choice(SERVICIO)
            cuando = FECHA_DISPOSITIVO - timedelta(minutes=self.r.randint(30, 60 * 24 * 60))
            filas.append(
                (cuando, remitente, 1, plantilla.format(otp=self.r.randint(100000, 999999)))
            )
        # Un SMS con HTML/JS hostil (sin consumir aleatoriedad) para comprobar que los
        # informes y la interfaz lo escapan y nunca lo ejecutan.
        cuando, _, _, _ = filas[250]
        filas[250] = (cuando, "DEMOSPAM", 1, MALICIOSO)
        filas.sort(key=lambda f: f[0])
        salida = []
        for i, (cuando, num, tipo, texto) in enumerate(filas):
            hilo = hilos.setdefault(num, len(hilos) + 1)
            enviado = ms(cuando) if tipo == 2 else ms(cuando) - self.r.randint(1000, 9000)
            salida.append(
                f"Row: {i} _id={i + 1}, thread_id={hilo}, address={num}, date={ms(cuando)}, "
                f"date_sent={enviado}, read=1, type={tipo}, body={texto}"
            )
        return "\n".join(salida) + "\n"

    def apps(self) -> dict[str, str]:
        sistema = [f"com.android.{s}" for s in SISTEMA]
        uid = 10100
        detalle, dumpsys = [], ["Packages:"]
        fecha_local = lambda dt: dt.astimezone(TZ).strftime("%Y-%m-%d %H:%M:%S")  # noqa: E731
        for paquete in sistema:
            ruta = f"/system/app/{paquete.rsplit('.', 1)[-1]}/base.apk"
            detalle.append(f"package:{ruta}={paquete} versionCode:35 uid:1000 installer=null")
            dumpsys += [
                f"  Package [{paquete}] ({zlib.crc32(paquete.encode()):08x}):",
                "    appId=1000",
                f"    codePath={ruta.rsplit('/', 1)[0]}",
                "    versionCode=35 minSdk=35 targetSdk=35",
                "    versionName=15",
                "    flags=[ SYSTEM HAS_CODE ]",
                "    timeStamp=2026-01-01 00:00:00",
                "    lastUpdateTime=2026-01-01 00:00:00",
                "    installerPackageName=null",
            ]
        for i, (paquete, instalador, permisos) in enumerate(TERCEROS):
            uid += 1
            dias = 3 + i * 9 if i % 4 else 2 + i  # varias instalaciones recientes
            instalada = FECHA_DISPOSITIVO - timedelta(days=dias, hours=i)
            actualizada = instalada + timedelta(days=min(dias - 1, self.r.randint(0, 20)))
            ruta = f"/data/app/~~demo{i}/{paquete}-1"
            detalle.append(
                f"package:{ruta}/base.apk={paquete} versionCode:{10 + i} uid:{uid} "
                f"installer={instalador or 'null'}"
            )
            bloque = [
                f"  Package [{paquete}] ({0xA000 + i:08x}):",
                f"    appId={uid}",
                f"    codePath={ruta}",
                f"    versionCode={10 + i} minSdk=26 targetSdk=35",
                f"    versionName=1.{i}.0",
                "    flags=[ HAS_CODE ALLOW_CLEAR_USER_DATA ]",
                f"    timeStamp={fecha_local(instalada)}",
                f"    lastUpdateTime={fecha_local(actualizada)}",
                f"    installerPackageName={instalador or 'null'}",
                "    install permissions:",
                "      android.permission.INTERNET: granted=true",
            ]
            if paquete == SERVICIO_ACCESIBILIDAD:
                bloque.append("      android.permission.BIND_ACCESSIBILITY_SERVICE: granted=true")
            bloque += [
                "    User 0: ceDataInode=1 installed=true hidden=false",
                f"      firstInstallTime={fecha_local(instalada)}",
                "      runtime permissions:",
            ]
            bloque += [
                f"        android.permission.{p}: granted=true, flags=[ USER_SET ]"
                for p in permisos.split()
            ]
            dumpsys += bloque
        todos = sistema + [t[0] for t in TERCEROS]
        return {
            "packages_all": "".join(f"package:{p}\n" for p in todos),
            "packages_third_party": "".join(f"package:{t[0]}\n" for t in TERCEROS),
            "packages_system": "".join(f"package:{p}\n" for p in sistema),
            "packages_detail": "\n".join(detalle) + "\n",
            "dumpsys_package": "\n".join(dumpsys) + "\nHidden system packages:\n",
        }


GETPROP = """[persist.sys.timezone]: [Europe/Madrid]
[persist.sys.locale]: [es-ES]
[persist.sys.usb.config]: [mtp,adb]
[ro.build.display.id]: [AFADEMO.15.0.1]
[ro.build.fingerprint]: [DemoBrand/afademo/afademo:15/AFADEMO.15.0.1/1:user/release-keys]
[ro.build.id]: [AFADEMO.15.0.1]
[ro.build.version.release]: [15]
[ro.build.version.sdk]: [35]
[ro.build.version.security_patch]: [2026-06-01]
[ro.product.brand]: [DemoBrand]
[ro.product.device]: [afademo]
[ro.product.manufacturer]: [DemoMaker]
[ro.product.model]: [AFA-Demo X1]
[ro.serialno]: [AFADEMO0001]
"""


def generar_datos(destino: Path = SALIDA) -> dict[tuple[str, ...], Path]:
    """Escribe las salidas sintéticas y devuelve el mapa comando → archivo."""
    g = Generador()
    contactos, agenda = g.contactos()
    apps = g.apps()
    contenido: dict[str, str] = {
        "getprop": GETPROP,
        "device_name": "Teléfono Demo\n",
        "df_data": "Filesystem       1K-blocks     Used Available Use% Mounted on\n"
        "/dev/block/dm-9  234000000 98000000 136000000  42% /data/user/0\n",
        "date": f"{int(FECHA_DISPOSITIVO.timestamp())}\n",
        "dumpsys_battery": "Current Battery Service state:\n  AC powered: false\n"
        "  USB powered: true\n  status: 2\n  health: 2\n  level: 67\n  scale: 100\n"
        "  temperature: 291\n",
        "uptime": " 11:00:00 up 6 days,  4:12,  0 users,  load average: 0.80, 0.70, 0.60\n",
        "adb_enabled": "1\n",
        "development_settings": "1\n",
        "contacts": contactos,
        "sms": g.sms(agenda),
        "call_log": g.llamadas(agenda),
        **apps,
    }
    archivo_de_paso = {"settings_device_name": "device_name"}
    destino.mkdir(parents=True, exist_ok=True)
    mapa: dict[tuple[str, ...], Path] = {}
    indice: dict[str, list[str]] = {}
    for paso in PLAN:
        nombre = archivo_de_paso.get(paso.name, paso.name)
        ruta = destino / f"{nombre}.txt"
        ruta.write_text(contenido[nombre], encoding="utf-8", newline="\n")
        mapa[paso.argv] = ruta
        indice[ruta.name] = list(paso.argv)
    (destino / "commands.json").write_text(
        json.dumps(indice, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    (destino / "devices.txt").write_text(
        f"List of devices attached\n{SERIAL}  device usb:1-1 product:afademo "
        "model:AFA_Demo_X1 device:afademo transport_id:1\n",
        encoding="utf-8",
        newline="\n",
    )
    return mapa


@dataclass
class SyntheticAdbRunner:
    """``AdbRunner`` que responde con las salidas sintéticas de ``sample_data``."""

    mapa: dict[tuple[str, ...], Path]
    devices: Path

    def run(self, args: Sequence[str], timeout: float = 120.0) -> AdbResult:
        argv = tuple(args)
        ahora = datetime.now(UTC)
        if argv == ("version",):
            salida = b"Android Debug Bridge version 1.0.41 (simulado: caso sintetico)\n"
            return AdbResult(argv, 0, salida, b"", ahora, ahora)
        if argv == ("devices", "-l"):
            return AdbResult(argv, 0, self.devices.read_bytes(), b"", ahora, ahora)
        shell = argv[3:] if argv[:1] == ("-s",) and argv[2:3] == ("shell",) else argv
        ruta = self.mapa.get(shell)
        if ruta is None:
            return AdbResult(argv, 127, b"", b"comando no simulado\n", ahora, ahora)
        return AdbResult(argv, 0, ruta.read_bytes(), b"", ahora, ahora)


def generar_caso(cases_dir: Path | None, datos: Path = SALIDA) -> Path:
    from afa.acquisition.adb_acquisition import acquire_logical
    from afa.core.analysis_service import run_analysis
    from afa.core.case_service import CaseService
    from afa.core.models import EvidenceType
    from afa.core.parse_service import parse_evidence
    from afa.tools.adb import AdbClient

    mapa = generar_datos(datos)
    actor = "Perito Demo"
    servicio = CaseService(cases_dir)
    with servicio.create_case(
        case_number=f"AFA-DEMO-{datetime.now(UTC):%Y%m%d%H%M%S}",
        name="Caso sintético de demostración",
        investigator=actor,
        evidence_type=EvidenceType.ANDROID_ADB_LOGICAL,
        description="Caso generado con datos inventados (scripts/generate_sample_case.py). "
        "Dispositivo ficticio; ningún dato pertenece a personas reales.",
    ) as sesion:
        cliente = AdbClient(SyntheticAdbRunner(mapa, datos / "devices.txt"))
        res = acquire_logical(sesion, cliente, SERIAL, actor)
        parse_evidence(sesion, res.evidence.evidence_id, actor)
        analisis = run_analysis(sesion, actor)
        print(f"Caso sintético: {sesion.case_dir}")
        print(f"Evidencia: {res.evidence.evidence_id} ({res.evidence.file_count} archivos)")
        print(f"Totales: {analisis.result.statistics.totals}")
        print(f"Hallazgos por severidad: {analisis.result.by_severity()}")
        return sesion.case_dir


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--cases-dir", type=Path, help="Carpeta de casos (por defecto AFA_CASES_DIR)")
    p.add_argument("--only-data", action="store_true", help="Solo escribe sample_data/")
    args = p.parse_args(argv)
    if args.only_data:
        generar_datos()
        print(f"Datos sintéticos en {SALIDA}")
        return 0
    generar_caso(args.cases_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
