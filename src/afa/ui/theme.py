"""Tema oscuro de AFA: paleta, colores de severidad/certeza y hoja de estilos."""

from importlib import resources

from afa.analysis.findings import Severity
from afa.core.models import Certainty

COLORS = {
    "bg": "#14171c",
    "panel": "#1b1f26",
    "panel_alt": "#222731",
    "border": "#2d3340",
    "text": "#d8dde6",
    "muted": "#8b93a3",
    "accent": "#4ea1d3",
    "ok": "#3fb37f",
    "warn": "#e0a43a",
    "error": "#e05561",
}

SEVERITY_COLORS: dict[Severity, str] = {
    Severity.HIGH: "#e05561",
    Severity.MEDIUM: "#e0a43a",
    Severity.LOW: "#d6c95a",
    Severity.INFO: "#5b9bd5",
}
SEVERITY_LABELS: dict[Severity, str] = {
    Severity.HIGH: "Alta",
    Severity.MEDIUM: "Media",
    Severity.LOW: "Baja",
    Severity.INFO: "Info",
}
CERTAINTY_LABELS: dict[Certainty, str] = {
    Certainty.FACT: "Hecho",
    Certainty.INFERENCE: "Inferencia",
    Certainty.SUSPICION: "Sospecha",
}
CERTAINTY_COLORS: dict[Certainty, str] = {
    Certainty.FACT: "#3fb37f",
    Certainty.INFERENCE: "#4ea1d3",
    Certainty.SUSPICION: "#c77dd9",
}
CHART_SERIES = ("#4ea1d3", "#3fb37f", "#e0a43a", "#c77dd9", "#e05561", "#8b93a3")


def stylesheet() -> str:
    """QSS del tema (``ui/resources/theme.qss``) con la paleta sustituida."""
    qss = resources.files("afa.ui").joinpath("resources/theme.qss").read_text(encoding="utf-8")
    # Los nombres más largos primero: «@panel_alt» no debe convertirse en «#…_alt».
    for nombre, color in sorted(COLORS.items(), key=lambda kv: -len(kv[0])):
        qss = qss.replace(f"@{nombre}", color)
    return qss
