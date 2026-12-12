"""Parsers de aplicaciones instaladas y consolidación entre fuentes.

* ``pm list packages`` (con o sin ``-f -i -U --show-versioncode``; listas ``-3``/``-s``).
* ``dumpsys package``: sección ``Packages:`` con versiones, ruta, flags, fechas locales
  (``timeStamp``, ``firstInstallTime``, ``lastUpdateTime``), instalador y permisos.
* ``packages.json`` de AndroidQF (claves tolerantes según versión).
"""

import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from afa.core.models import Certainty
from afa.parsers.base import BaseParser, ParseContext, ParseIssue, adb_shell_argv, read_text
from afa.parsers.models import ArtifactRecord, InstalledApp
from afa.parsers.normalize import epoch_ms_to_utc, local_to_utc, to_int

Result = tuple[list[ArtifactRecord], list[ParseIssue], list[ParseIssue]]
_PAQUETE = re.compile(r"^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)*$")


class PmListParser(BaseParser):
    name = "pm_list_packages"

    def detect_format(self, path: Path) -> str | None:
        argv = adb_shell_argv(path)
        if not argv or argv[:3] != ("pm", "list", "packages"):
            return None
        flags = set(argv[3:])
        if "-3" in flags:
            return "adb_pm_list_third_party"
        if "-s" in flags:
            return "adb_pm_list_system"
        return "adb_pm_list_detail" if "-f" in flags else "adb_pm_list"

    def _parse(self, path: Path, fmt: str, ctx: ParseContext) -> Result:
        texto, _ = read_text(path)
        sistema = {"adb_pm_list_third_party": False, "adb_pm_list_system": True}.get(fmt)
        registros: list[ArtifactRecord] = []
        errores: list[ParseIssue] = []
        for n, linea in enumerate(texto.splitlines(), start=1):
            if not linea.strip():
                continue
            app = parse_pm_line(linea, sistema, fmt)
            if app is None:
                errores.append(ParseIssue(location=f"línea {n}", message="línea no reconocida"))
            else:
                registros.append(app)
        return registros, errores, []


def parse_pm_line(linea: str, is_system: bool | None, fuente: str) -> InstalledApp | None:
    linea = linea.strip()
    if not linea.startswith("package:"):
        return None
    cabeza, *resto = linea[len("package:") :].split()
    apk, _, paquete = cabeza.rpartition("=")
    if not _PAQUETE.match(paquete):
        return None
    campos: dict[str, str | None] = {"line": linea}
    for token in resto:
        usa_igual = "=" in token and (":" not in token or token.index("=") < token.index(":"))
        clave, sep, valor = token.partition("=" if usa_igual else ":")
        if sep:
            campos[clave] = valor
    instalador = campos.get("installer")
    return InstalledApp(
        package=paquete,
        apk_path=apk or None,
        version_code=to_int(campos.get("versionCode")),
        uid=to_int(campos.get("uid")),
        installer=None if instalador in {None, "null"} else instalador,
        is_system=is_system,
        sources=(fuente,),
        raw=campos,
    )


_BLOQUE = re.compile(r"^  Package \[(?P<pkg>[^\]]+)\] \([0-9a-f]+\):\s*$")


class DumpsysPackageParser(BaseParser):
    name = "dumpsys_package"
    version = "1.0"

    def detect_format(self, path: Path) -> str | None:
        return "adb_dumpsys_package" if adb_shell_argv(path) == ("dumpsys", "package") else None

    def _parse(self, path: Path, fmt: str, ctx: ParseContext) -> Result:
        texto, _ = read_text(path)
        lineas = texto.splitlines()
        try:
            inicio = lineas.index("Packages:")
        except ValueError:
            return [], [ParseIssue(message="no hay sección 'Packages:'")], []
        registros: list[ArtifactRecord] = []
        avisos: list[ParseIssue] = []
        actual: list[str] = []
        nombre: str | None = None
        for linea in lineas[inicio + 1 :]:
            if linea and not linea.startswith(" "):
                break  # siguiente sección de primer nivel (p. ej. "Hidden system packages:")
            m = _BLOQUE.match(linea)
            if m:
                if nombre:
                    registros.append(_app_de_bloque(nombre, actual, ctx))
                nombre, actual = m["pkg"], []
            elif nombre:
                actual.append(linea)
        if nombre:
            registros.append(_app_de_bloque(nombre, actual, ctx))
        if not ctx.device_timezone:
            avisos.append(
                ParseIssue(
                    message="zona horaria del dispositivo desconocida: fechas de instalación "
                    "interpretadas como UTC (inferencia)"
                )
            )
        return registros, [], avisos


def _app_de_bloque(paquete: str, lineas: list[str], ctx: ParseContext) -> InstalledApp:
    kv: dict[str, str | None] = {}
    fechas: dict[str, str] = {}
    solicitados: list[str] = []
    concedidos: list[str] = []
    seccion: str | None = None
    for linea in lineas:
        s = linea.strip()
        sangria = len(linea) - len(linea.lstrip())
        if s.endswith("permissions:") and sangria in (4, 6):
            seccion = s.removesuffix(":")
            continue
        if seccion and sangria > (4 if seccion != "runtime permissions" else 6):
            perm = s.split(":", 1)[0].strip()
            if perm and seccion != "declared permissions":
                if perm not in solicitados:
                    solicitados.append(perm)
                if "granted=true" in s and perm not in concedidos:
                    concedidos.append(perm)
            continue
        seccion = None
        for token in s.split():
            clave, sep, valor = token.partition("=")
            if sep and clave and clave not in kv:
                kv[clave] = valor
        if s.startswith(("timeStamp=", "lastUpdateTime=", "firstInstallTime=")):
            clave, _, valor = s.partition("=")
            fechas.setdefault(clave, valor)  # llevan un espacio interno; vale la primera
        if s.startswith("versionName="):
            kv["versionName"] = s.partition("=")[2]
    flags = (
        (kv.get("flags") or "")
        + " "
        + " ".join(ln.strip() for ln in lineas if ln.strip().startswith(("flags=", "pkgFlags=")))
    )
    primera, sup1 = local_to_utc(
        fechas.get("firstInstallTime") or fechas.get("timeStamp"), ctx.device_timezone
    )
    ultima, sup2 = local_to_utc(fechas.get("lastUpdateTime"), ctx.device_timezone)
    instalador = kv.get("installerPackageName")
    return InstalledApp(
        package=paquete,
        version_code=to_int(kv.get("versionCode")),
        version_name=kv.get("versionName"),
        uid=to_int(kv.get("appId") or kv.get("userId")),
        installer=None if instalador in {None, "null"} else instalador,
        apk_path=kv.get("codePath"),
        is_system=" SYSTEM " in f" {flags} ",
        first_install_utc=primera,
        last_update_utc=ultima,
        requested_permissions=tuple(solicitados),
        granted_permissions=tuple(concedidos),
        sources=("adb_dumpsys_package",),
        certainty=Certainty.INFERENCE if (sup1 or sup2) else Certainty.FACT,
        notes=("fechas locales sin zona horaria conocida: se asumió UTC",)
        if (sup1 or sup2)
        else (),
        raw={
            **{k: kv.get(k) for k in ("versionCode", "versionName", "codePath", "appId")},
            "installerPackageName": instalador,
            **fechas,
        },
    )


class AndroidQFPackagesParser(BaseParser):
    name = "androidqf_packages"

    def detect_format(self, path: Path) -> str | None:
        return "androidqf_packages_json" if path.name == "packages.json" else None

    def _parse(self, path: Path, fmt: str, ctx: ParseContext) -> Result:
        datos: Any = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(datos, dict):
            datos = datos.get("packages", [])
        registros: list[ArtifactRecord] = []
        errores: list[ParseIssue] = []
        for i, p in enumerate(datos if isinstance(datos, list) else []):
            if not isinstance(p, dict) or not p.get("name"):
                errores.append(ParseIssue(location=f"elemento {i}", message="paquete sin 'name'"))
                continue
            sistema = p.get("system")
            if sistema is None and p.get("third_party") is not None:
                sistema = not p["third_party"]
            fecha_raw = p.get("first_install_time") or p.get("timestamp")
            fecha, _ = (
                epoch_ms_to_utc(fecha_raw) if isinstance(fecha_raw, (int, str)) else (None, None)
            )
            archivos = p.get("files") or []
            apk = archivos[0].get("path") if archivos and isinstance(archivos[0], dict) else None
            registros.append(
                InstalledApp(
                    package=str(p["name"]),
                    installer=p.get("installer") or None,
                    uid=to_int(str(p["uid"])) if p.get("uid") is not None else None,
                    is_system=bool(sistema) if sistema is not None else None,
                    version_name=p.get("version_name") or p.get("versionName"),
                    first_install_utc=fecha,
                    apk_path=apk,
                    sources=("androidqf_packages_json",),
                    raw={k: None if v is None else str(v) for k, v in p.items() if k != "files"},
                )
            )
        return registros, errores, []


def merge_apps(fuentes: Iterable[InstalledApp]) -> list[InstalledApp]:
    """Une la información de varias fuentes por nombre de paquete.

    Para cada campo se conserva el primer valor no nulo en el orden recibido; las listas
    ``-3``/``-s`` de ``pm`` fijan ``is_system`` si la fuente detallada no lo indicaba.
    """
    por_paquete: dict[str, dict[str, Any]] = {}
    for app in fuentes:
        actual = por_paquete.setdefault(app.package, {"package": app.package, "sources": []})
        for campo, valor in app.model_dump(exclude={"kind", "package", "sources", "raw"}).items():
            if valor in (None, (), [], {}) or campo in {"certainty", "notes"}:
                continue
            actual.setdefault(campo, valor)
        for f in app.sources:
            if f not in actual["sources"]:
                actual["sources"].append(f)
        if app.certainty is Certainty.INFERENCE:
            actual["certainty"] = Certainty.INFERENCE
            actual["notes"] = tuple(set(actual.get("notes", ())) | set(app.notes))
        actual.setdefault("raw", {}).update(
            {f"{app.sources[0] if app.sources else '?'}.{k}": v for k, v in app.raw.items()}
        )
    return [InstalledApp(**{**d, "sources": tuple(d["sources"])}) for d in por_paquete.values()]
