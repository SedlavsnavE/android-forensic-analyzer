"""Umbrales configurables del análisis (se guardan con cada ejecución)."""

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

PLAY_STORE = "com.android.vending"
PACKAGE_INSTALLERS = frozenset(
    {"com.android.packageinstaller", "com.google.android.packageinstaller", "com.android.shell"}
)


class AnalysisConfig(BaseModel):
    """Parámetros de reglas, estadísticas y cruces."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    phone_key_digits: int = Field(default=9, ge=6, le=15)
    recent_days: int = Field(default=30, ge=1)
    missed_burst_count: int = Field(default=3, ge=2)
    missed_burst_window_minutes: int = Field(default=60, ge=1)
    night_start_hour: int = Field(default=0, ge=0, le=23)
    night_end_hour: int = Field(default=5, ge=0, le=24)
    long_call_seconds: int = Field(default=1800, ge=60)
    patch_max_age_days: int = Field(default=90, ge=1)
    frequent_unknown_min: int = Field(default=5, ge=2)
    sensitive_groups_medium: int = Field(default=3, ge=1)
    top_n: int = Field(default=10, ge=1)
    max_support_items: int = Field(default=25, ge=1)
    trusted_installers: tuple[str, ...] = (PLAY_STORE,)
    include_system_apps: bool = False
    disabled_rules: tuple[str, ...] = ()

    @classmethod
    def from_file(cls, path: Path) -> "AnalysisConfig":
        return cls.model_validate(json.loads(path.read_text(encoding="utf-8")))

    def is_night(self, hour: int) -> bool:
        """``True`` si la hora local cae en la franja nocturna (admite cruzar medianoche)."""
        if self.night_start_hour <= self.night_end_hour:
            return self.night_start_hour <= hour < self.night_end_hour
        return hour >= self.night_start_hour or hour < self.night_end_hour
