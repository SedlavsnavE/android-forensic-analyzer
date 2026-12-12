"""Punto de entrada del análisis (sin base de datos ni interfaz)."""

from collections import Counter
from dataclasses import dataclass

from afa.analysis.config import AnalysisConfig
from afa.analysis.crossref import CrossReference, cross_reference
from afa.analysis.dataset import CaseDataset
from afa.analysis.findings import Finding, Rule, RuleContext, Severity, run_rules
from afa.analysis.rules import RULES
from afa.analysis.statistics import Statistics, compute_statistics
from afa.analysis.timeline import TimelineEvent, build_timeline


@dataclass(frozen=True)
class AnalysisResult:
    config: AnalysisConfig
    statistics: Statistics
    cross: CrossReference
    findings: list[Finding]
    timeline: list[TimelineEvent]

    def by_severity(self) -> dict[str, int]:
        conteo = Counter(f.severity for f in self.findings)
        return {s.value: conteo.get(s, 0) for s in Severity}

    def by_rule(self) -> dict[str, dict[str, int]]:
        salida: dict[str, dict[str, int]] = {}
        for f in self.findings:
            fila = salida.setdefault(f.rule_id, {})
            fila[f.severity.value] = fila.get(f.severity.value, 0) + 1
        return salida


def analyze(
    dataset: CaseDataset,
    config: AnalysisConfig | None = None,
    rules: tuple[Rule, ...] = RULES,
) -> AnalysisResult:
    cfg = config or AnalysisConfig()
    cross = cross_reference(dataset, cfg)
    estadisticas = compute_statistics(dataset, cross, cfg)
    hallazgos = run_rules(RuleContext(dataset, cfg, cross), rules)
    return AnalysisResult(cfg, estadisticas, cross, hallazgos, build_timeline(dataset))
