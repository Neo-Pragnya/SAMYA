"""Paired comparison of a candidate against a declared simple baseline (packet SAM-BENCH).

The :class:`BenchmarkManifest` is written and frozen before any outcome is seen. :func:`evaluate_benchmark` keeps
every unit of the frozen population in its denominators (abstentions and missing units included), reports
per-unit wins and losses, the aggregate change and coverage, and retains negative results. A feature observed
after its unit's cut-off is rejected or excluded according to the declared leakage policy. All computation
happens in the Rust core.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from samya._bridge import call_text
from samya._common import Solver, document_reader, to_document

__all__ = [
    "AdoptionRule",
    "BenchmarkManifest",
    "BenchmarkObservations",
    "BenchmarkReport",
    "Feature",
    "UnitObservation",
    "UnitOutcome",
    "evaluate_benchmark",
]

BENCHMARK_MANIFEST_SCHEMA = "samya.benchmark-manifest/1"
BENCHMARK_OBSERVATIONS_SCHEMA = "samya.benchmark-observations/1"

#: An exact decimal: an integer, decimal text, or a :class:`decimal.Decimal`.
ExactDecimal = int | str | Decimal


def _dec(value: ExactDecimal | float) -> int | str | float:
    return str(value) if isinstance(value, Decimal) else value


@dataclass(frozen=True)
class AdoptionRule:
    """Thresholds declared before evaluation; every one that is set must be met to adopt the candidate."""

    min_aggregate_change: ExactDecimal | None = None
    min_win_fraction: str | None = None
    max_unit_loss: ExactDecimal | None = None
    min_coverage: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            k: _dec(v) if k in ("min_aggregate_change", "max_unit_loss") else v
            for k, v in self.__dict__.items()
            if v is not None
        }


@dataclass(frozen=True)
class BenchmarkManifest:
    """The frozen protocol: population, cut-off, baseline, metric, missing-data rule and leakage policy."""

    benchmark_id: str
    frozen_at: str
    population: tuple[str, ...]
    cutoff: str
    baseline_id: str
    candidate_id: str
    metric: str
    metric_unit: str
    direction: str = "higher_is_better"
    decision_unit: str = "incident"
    missing_data_rule: str = "abstain"
    leakage_policy: str = "reject"
    adoption_rule: AdoptionRule = field(default_factory=AdoptionRule)
    baseline_description: str | None = None
    candidate_description: str | None = None
    schema: str = BENCHMARK_MANIFEST_SCHEMA

    def to_dict(self) -> dict[str, Any]:
        def side(i: str, d: str | None) -> dict[str, Any]:
            return {"id": i} if d is None else {"id": i, "description": d}

        return {
            "schema": self.schema,
            "benchmark_id": self.benchmark_id,
            "frozen_at": self.frozen_at,
            "decision_unit": self.decision_unit,
            "population": list(self.population),
            "cutoff": self.cutoff,
            "baseline": side(self.baseline_id, self.baseline_description),
            "candidate": side(self.candidate_id, self.candidate_description),
            "metric": {"name": self.metric, "unit": self.metric_unit, "direction": self.direction},
            "missing_data_rule": self.missing_data_rule,
            "leakage_policy": self.leakage_policy,
            "adoption_rule": self.adoption_rule.to_dict(),
        }


@dataclass(frozen=True)
class Feature:
    """A feature the candidate used, with the instant it was observed."""

    id: str
    observed_at: str


@dataclass(frozen=True)
class UnitObservation:
    """One unit's paired outcomes; ``candidate=None`` is an abstention."""

    id: str
    baseline: ExactDecimal
    candidate: ExactDecimal | None
    abstain_reason: str | None = None
    cutoff: str | None = None
    features: tuple[Feature, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "baseline": _dec(self.baseline),
            "candidate": None if self.candidate is None else _dec(self.candidate),
        }
        if self.abstain_reason is not None:
            out["abstain_reason"] = self.abstain_reason
        if self.cutoff is not None:
            out["cutoff"] = self.cutoff
        if self.features:
            out["features"] = [{"id": f.id, "observed_at": f.observed_at} for f in self.features]
        return out


@dataclass(frozen=True)
class BenchmarkObservations:
    """Outcomes for (some of) the frozen population."""

    benchmark_id: str
    units: tuple[UnitObservation, ...]
    evaluated_at: str | None = None
    schema: str = BENCHMARK_OBSERVATIONS_SCHEMA

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "schema": self.schema,
            "benchmark_id": self.benchmark_id,
            "units": [u.to_dict() for u in self.units],
        }
        if self.evaluated_at is not None:
            out["evaluated_at"] = self.evaluated_at
        return out


@dataclass(frozen=True)
class UnitOutcome:
    """One row of the report: ``win``, ``loss``, ``tie``, ``abstained`` or ``missing``."""

    unit: str
    outcome: str
    baseline: str | None
    candidate: str | None
    improvement: str | None
    reason: str | None


@dataclass(frozen=True)
class BenchmarkReport:
    """Result of :func:`evaluate_benchmark`. ``to_dict()`` returns the exact document the core produced."""

    population: int
    compared: int
    wins: int
    losses: int
    ties: int
    abstained: int
    missing: int
    win_fraction: str
    coverage: str
    aggregate_change: str
    worst_unit_change: str | None
    verdict: str
    candidate_underperforms_baseline: bool
    units: tuple[UnitOutcome, ...]
    negative_results: tuple[UnitOutcome, ...]
    excluded_features: tuple[Mapping[str, Any], ...]
    solver: Solver
    input_sha256: str
    result_sha256: str
    schema: str
    _raw: Mapping[str, Any] = field(repr=False, compare=False)

    def to_dict(self) -> dict[str, Any]:
        return json.loads(json.dumps(self._raw))  # type: ignore[no-any-return]

    def to_json(self) -> str:
        return json.dumps(self._raw, sort_keys=True)

    @classmethod
    @document_reader("benchmark report")
    def from_dict(cls, data: Mapping[str, Any]) -> BenchmarkReport:
        return cls._from_owned(json.loads(json.dumps(data)))

    @classmethod
    @document_reader("benchmark report")
    def _from_owned(cls, data: dict[str, Any]) -> BenchmarkReport:
        """Build from a document nobody else holds (freshly decoded from the core): no defensive copy."""
        c = data["counts"]

        def rows(items: Any) -> tuple[UnitOutcome, ...]:
            return tuple(
                UnitOutcome(
                    r["unit"],
                    r["outcome"],
                    r["baseline"],
                    r["candidate"],
                    r["improvement"],
                    r["reason"],
                )
                for r in items
            )

        return cls(
            population=c["population"],
            compared=c["compared"],
            wins=c["wins"],
            losses=c["losses"],
            ties=c["ties"],
            abstained=c["abstained"],
            missing=c["missing"],
            win_fraction=data["win_rate"]["fraction"],
            coverage=data["coverage"]["fraction"],
            aggregate_change=data["aggregate_change"],
            worst_unit_change=data["worst_unit_change"],
            verdict=data["adoption"]["verdict"],
            candidate_underperforms_baseline=bool(data["candidate_underperforms_baseline"]),
            units=rows(data["units"]),
            negative_results=rows(data["negative_results"]),
            excluded_features=tuple(data["excluded_features"]),
            solver=Solver.from_dict(data["solver"]),
            input_sha256=str(data["input_sha256"]),
            result_sha256=str(data["result_sha256"]),
            schema=str(data["schema"]),
            _raw=data,
        )


def evaluate_benchmark(
    manifest: BenchmarkManifest, observations: BenchmarkObservations
) -> BenchmarkReport:
    """Evaluate paired outcomes against the frozen manifest."""
    request = {
        "manifest": to_document(manifest, BenchmarkManifest, "manifest"),
        "observations": to_document(observations, BenchmarkObservations, "observations"),
    }
    raw = call_text("evaluate_benchmark", request)
    return BenchmarkReport._from_owned(raw)
