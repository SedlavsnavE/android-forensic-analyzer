"""Modelos normalizados de los artefactos Android (Tema 5).

Cada registro conserva ``raw`` (valores originales tal como aparecían en la fuente) y
su ``certainty``: ``fact`` para lo leído literalmente, ``inference`` para lo deducido
(p. ej. una zona horaria supuesta o una columna de ALEAPP asignada por su nombre).
"""

from datetime import datetime
from enum import IntEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from afa.core.models import Certainty

RawValues = dict[str, str | None]


class ArtifactRecord(BaseModel):
    """Base de todo registro parseado."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: str
    raw: RawValues = Field(default_factory=dict)
    certainty: Certainty = Certainty.FACT
    notes: tuple[str, ...] = ()


class CallType(IntEnum):
    """Códigos de ``CallLog.Calls.TYPE``."""

    INCOMING = 1
    OUTGOING = 2
    MISSED = 3
    VOICEMAIL = 4
    REJECTED = 5
    BLOCKED = 6
    ANSWERED_EXTERNALLY = 7
    UNKNOWN = -1


class SmsDirection(IntEnum):
    """Códigos de ``Telephony.Sms.TYPE``."""

    RECEIVED = 1
    SENT = 2
    DRAFT = 3
    OUTBOX = 4
    FAILED = 5
    QUEUED = 6
    UNKNOWN = -1


class Property(ArtifactRecord):
    kind: Literal["property"] = "property"
    namespace: str  # getprop | settings_global | settings_secure | settings_system
    key: str
    value: str | None


class StorageInfo(ArtifactRecord):
    kind: Literal["storage"] = "storage"
    filesystem: str
    mount_point: str
    total_bytes: int
    used_bytes: int
    available_bytes: int


class ContactNumber(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    number_raw: str | None
    number_normalized: str | None
    type_code: int | None = None
    label: str | None = None


class Contact(ArtifactRecord):
    kind: Literal["contact"] = "contact"
    contact_id: str | None
    raw_contact_id: str | None = None
    display_name: str | None
    numbers: tuple[ContactNumber, ...] = ()
    source_rows: int = 1


class SmsMessage(ArtifactRecord):
    kind: Literal["sms"] = "sms"
    message_id: str | None
    thread_id: str | None = None
    address_raw: str | None
    address_normalized: str | None
    timestamp_utc: datetime | None
    timestamp_raw: str | None
    date_sent_utc: datetime | None = None
    direction: SmsDirection
    type_code: int | None
    read: bool | None = None
    body: str | None
    body_had_replacements: bool = False


class CallRecord(ArtifactRecord):
    kind: Literal["call"] = "call"
    call_id: str | None
    number_raw: str | None
    number_normalized: str | None
    timestamp_utc: datetime | None
    timestamp_raw: str | None
    duration_seconds: int | None
    call_type: CallType
    type_code: int | None
    name: str | None = None


class InstalledApp(ArtifactRecord):
    kind: Literal["app"] = "app"
    package: str
    version_code: int | None = None
    version_name: str | None = None
    uid: int | None = None
    installer: str | None = None
    apk_path: str | None = None
    is_system: bool | None = None
    first_install_utc: datetime | None = None
    last_update_utc: datetime | None = None
    requested_permissions: tuple[str, ...] = ()
    granted_permissions: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()


class BatteryStatus(ArtifactRecord):
    kind: Literal["battery"] = "battery"
    level: int | None
    scale: int | None
    status_code: int | None
    health_code: int | None
    ac_powered: bool | None
    usb_powered: bool | None
    temperature_c: float | None


class Uptime(ArtifactRecord):
    kind: Literal["uptime"] = "uptime"
    uptime_seconds: int | None
    text: str


class DeviceClock(ArtifactRecord):
    kind: Literal["device_clock"] = "device_clock"
    device_time_utc: datetime | None


class AcquisitionInfo(ArtifactRecord):
    kind: Literal["acquisition_info"] = "acquisition_info"
    tool: str
    tool_version: str | None
    started: str | None
    completed: str | None
    identifier: str | None


class DeviceInfo(ArtifactRecord):
    """Identificación consolidada (§5.2) a partir de propiedades, settings y df."""

    kind: Literal["device_info"] = "device_info"
    manufacturer: str | None = None
    brand: str | None = None
    model: str | None = None
    device: str | None = None
    device_name: str | None = None
    serial: str | None = None
    android_version: str | None = None
    sdk: int | None = None
    storage_total_bytes: int | None = None
    storage_available_bytes: int | None = None
    installed_apps: int | None = None
    unavailable: dict[str, str] = Field(default_factory=dict)


class SystemInfo(ArtifactRecord):
    """Información básica del sistema (Tema 5)."""

    kind: Literal["system_info"] = "system_info"
    build_fingerprint: str | None = None
    build_id: str | None = None
    security_patch: str | None = None
    timezone: str | None = None
    locale: str | None = None
    kernel_selinux: str | None = None
    bootloader: str | None = None
    battery_level_percent: int | None = None
    uptime_seconds: int | None = None
    device_time_utc: datetime | None = None
    unavailable: dict[str, str] = Field(default_factory=dict)


AnyRecord = (
    Property
    | StorageInfo
    | Contact
    | SmsMessage
    | CallRecord
    | InstalledApp
    | BatteryStatus
    | Uptime
    | DeviceClock
    | AcquisitionInfo
    | DeviceInfo
    | SystemInfo
)

RECORD_TYPES: dict[str, type[ArtifactRecord]] = {
    "property": Property,
    "storage": StorageInfo,
    "contact": Contact,
    "sms": SmsMessage,
    "call": CallRecord,
    "app": InstalledApp,
    "battery": BatteryStatus,
    "uptime": Uptime,
    "device_clock": DeviceClock,
    "acquisition_info": AcquisitionInfo,
    "device_info": DeviceInfo,
    "system_info": SystemInfo,
}
