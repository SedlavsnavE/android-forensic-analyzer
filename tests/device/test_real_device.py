"""Pruebas con un teléfono real conectado (excluidas por defecto: ``-m device``).

No comprueban ni imprimen contenido personal: solo estructura, recuentos e integridad.
Los casos se crean en ``tmp_path`` y pytest los elimina al terminar.
"""

import shutil
from pathlib import Path

import pytest

from afa.acquisition.adb_acquisition import acquire_logical
from afa.acquisition.device import identify_device
from afa.core.case_service import CaseService
from afa.core.models import EvidenceType
from afa.tools.adb import AdbClient, DeviceState, SubprocessAdbRunner
from afa.tools.discovery import Tool, find_tool

pytestmark = pytest.mark.device
ACTOR = "Prueba automática"


@pytest.fixture(scope="module")
def cliente() -> AdbClient:
    ruta = find_tool(Tool.ADB)
    if ruta is None:
        pytest.skip("adb no disponible")
    c = AdbClient(SubprocessAdbRunner(ruta))
    if not any(d.state is DeviceState.DEVICE for d in c.devices()):
        pytest.skip("no hay un teléfono autorizado conectado")
    return c


def test_identificacion_real(cliente: AdbClient) -> None:
    disp = cliente.require_device()
    ident = identify_device(cliente, disp.serial)
    assert ident.model
    assert ident.android_version
    assert ident.installed_apps and ident.installed_apps > 0
    assert ident.storage_total_bytes and ident.storage_total_bytes > 0
    assert ident.clock_skew_seconds is not None


@pytest.fixture
def casos(tmp_path: Path) -> Path:
    """Carpeta de casos temporal que se borra al terminar (contiene datos reales)."""
    from tests.conftest import make_writable

    raiz = tmp_path / "cases"
    yield raiz  # type: ignore[misc]
    if raiz.exists():
        make_writable(raiz)
        shutil.rmtree(raiz)


def test_adquisicion_real(cliente: AdbClient, casos: Path) -> None:
    disp = cliente.require_device()
    with CaseService(casos).create_case(
        case_number="DEVICE-TEST",
        name="Prueba con dispositivo",
        investigator=ACTOR,
        evidence_type=EvidenceType.ANDROID_ADB_LOGICAL,
    ) as sesion:
        res = acquire_logical(sesion, cliente, disp.serial, ACTOR)
        assert sesion.verify_evidence(res.evidence.evidence_id, ACTOR).ok
        assert sesion.verify_custody(ACTOR).valid
        pasos = {s.step.name: s for s in res.steps}
        assert pasos["getprop"].limitation is None
        for nombre in ("contacts", "sms", "call_log"):
            # O hay filas o la limitación quedó documentada; nunca un estado indefinido.
            assert pasos[nombre].rows is not None or pasos[nombre].limitation
