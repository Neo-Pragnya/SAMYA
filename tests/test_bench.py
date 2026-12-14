"""SAM-BENCH through the public API: paired comparison against a declared baseline."""

from __future__ import annotations

import dataclasses

import pytest

import samya
from samya import AdoptionRule, BenchmarkManifest, BenchmarkObservations, Feature, UnitObservation

IDS = tuple(f"i{k:02d}" for k in range(1, 11))


def manifest(policy: str = "reject", **rule: str) -> BenchmarkManifest:
    return BenchmarkManifest(
        benchmark_id="recovery-2026q1",
        frozen_at="2026-01-01T00:00:00Z",
        population=IDS,
        cutoff="2026-02-01T00:00:00Z",
        baseline_id="eligible-spare-headroom",
        candidate_id="multi-route",
        metric="eligible_completions",
        metric_unit="requests",
        leakage_policy=policy,
        adoption_rule=AdoptionRule(min_aggregate_change="0", **rule),
        baseline_description="eligible spare headroom with fixed priority",
    )


def observe(units: list[UnitObservation]) -> BenchmarkObservations:
    return BenchmarkObservations(
        "recovery-2026q1", tuple(units), evaluated_at="2026-03-01T00:00:00Z"
    )


def nine_up_one_down() -> list[UnitObservation]:
    return [UnitObservation(i, 100, 80 if i == "i10" else 101) for i in IDS]


def test_bench_ac01_nine_wins_aggregate_minus_eleven() -> None:
    """SAM-BENCH-AC01: +1 on nine incidents and -20 on the tenth: 9/10 incident wins and aggregate -11.

    Not proven: uncertainty intervals (no resampling is done; only paired counts and sums).
    """
    r = samya.evaluate_benchmark(manifest(), observe(nine_up_one_down()))
    assert (r.wins, r.compared, r.win_fraction) == (9, 10, "9/10")
    assert r.aggregate_change == "-11"
    assert r.worst_unit_change == "-20"


def test_bench_ac02_abstentions_stay_in_the_denominator() -> None:
    """SAM-BENCH-AC02: the candidate abstains on 5 of 10: coverage 5/10 and abstentions stay in the counts.

    Not proven: why the candidate abstained (the reason is carried verbatim, not checked).
    """
    units = [
        UnitObservation(
            i, 10, 12 if k < 5 else None, abstain_reason=None if k < 5 else "stale telemetry"
        )
        for k, i in enumerate(IDS)
    ]
    r = samya.evaluate_benchmark(manifest(), observe(units))
    assert (r.compared, r.population, r.abstained) == (5, 10, 5)
    assert r.coverage == "1/2"
    assert r.to_dict()["coverage"] == {"supported": 5, "population": 10, "fraction": "1/2"}
    assert [u.reason for u in r.units if u.outcome == "abstained"] == ["stale telemetry"] * 5


def test_bench_ac03_feature_after_cutoff_rejected_or_excluded() -> None:
    """SAM-BENCH-AC03: a feature observed after the cut-off rejects the run or is excluded, per the policy.

    Not proven: leakage through features the observations do not list (only declared timestamps are checked).
    """
    leaked = UnitObservation(
        "i01", 1, 2, features=(Feature("queue_depth", "2026-02-01T00:00:01Z"),)
    )
    on_time = UnitObservation(
        "i02", 1, 2, features=(Feature("queue_depth", "2026-02-01T00:00:00Z"),)
    )
    with pytest.raises(samya.ValidationError) as exc:
        samya.evaluate_benchmark(manifest("reject"), observe([leaked, on_time]))
    assert exc.value.code == "validation.temporal_leakage"
    r = samya.evaluate_benchmark(manifest("exclude"), observe([leaked, on_time]))
    assert r.excluded_features[0]["feature"] == "queue_depth"
    assert r.excluded_features[0]["late_by_s"] == 1
    assert [(u.unit, u.outcome) for u in r.units[:2]] == [("i01", "abstained"), ("i02", "win")]
    assert (r.population, r.missing) == (10, 8)
    # A per-unit cut-off overrides the manifest default.
    late_cutoff = dataclasses.replace(leaked, cutoff="2026-02-02T00:00:00Z")
    r = samya.evaluate_benchmark(manifest("reject"), observe([late_cutoff]))
    assert r.units[0].outcome == "win"


def test_bench_ac04_negative_result_is_retained() -> None:
    """SAM-BENCH-AC04: a candidate that underperforms the baseline is kept in full, with the verdict to retain it.

    Not proven: that the declared adoption thresholds are the right ones for an operator.
    """
    units = [UnitObservation(i, 10, 9) for i in IDS]
    r = samya.evaluate_benchmark(manifest(min_coverage="1/2"), observe(units))
    assert r.candidate_underperforms_baseline
    assert r.verdict == "retain_baseline"
    assert len(r.negative_results) == 10 and r.aggregate_change == "-10"
    doc = r.to_dict()
    assert len(doc["units"]) == 10 and doc["result_sha256"] == r.result_sha256
    checks = {c["rule"]: c["met"] for c in doc["adoption"]["checks"]}
    assert checks == {"min_aggregate_change": False, "min_coverage": True}


def test_input_order_and_frozen_population() -> None:
    """Two input orders give the same report; a unit outside the frozen population is refused."""
    a = samya.evaluate_benchmark(manifest(), observe(nine_up_one_down()))
    b = samya.evaluate_benchmark(manifest(), observe(list(reversed(nine_up_one_down()))))
    assert a.units == b.units and a.aggregate_change == b.aggregate_change
    with pytest.raises(samya.ValidationError) as exc:
        samya.evaluate_benchmark(manifest(), observe([UnitObservation("i99", 1, 1)]))
    assert exc.value.code == "validation.domain"
    early = dataclasses.replace(observe([]), evaluated_at="2025-12-31T00:00:00Z")
    with pytest.raises(samya.ValidationError):
        samya.evaluate_benchmark(manifest(), early)


def test_lower_is_better_and_adoption() -> None:
    """For a lower-is-better metric, improvement is baseline minus candidate; all rules met adopts."""
    m = dataclasses.replace(
        manifest(min_win_fraction="1/2", max_unit_loss="1", min_coverage="1/2"),
        direction="lower_is_better",
        metric="unmet_requests",
    )
    units = [UnitObservation(i, "10.5", "9.25") for i in IDS]
    r = samya.evaluate_benchmark(m, observe(units))
    assert (r.wins, r.aggregate_change, r.verdict) == (10, "12.5", "adopt")


def test_an_abstention_cannot_turn_the_verdict_to_adopt_without_a_declared_coverage() -> None:
    """Under the ``abstain`` rule an abstained or missing unit has no decision. A rule that declares no
    ``min_coverage`` asks for a decision on the whole frozen population, so it is not met while units abstain:
    the losing unit's abstention must not turn ``retain_baseline`` into ``adopt``. An implied ``min_coverage``
    check (``declared: false``) says why. Under ``fall_back_to_baseline`` the baseline decides the abstained unit
    (improvement 0) and the rule is judged on that, as declared."""
    units = [*nine_up_one_down()[:9], UnitObservation("i10", 100, None, abstain_reason="timeout")]
    r = samya.evaluate_benchmark(manifest(), observe(units))
    assert (r.wins, r.abstained, r.aggregate_change) == (9, 1, "9")
    assert r.verdict == "retain_baseline"
    checks = r.to_dict()["adoption"]["checks"]
    assert checks[-1] == {
        "rule": "min_coverage",
        "required": "1/1",
        "observed": "9/10",
        "met": False,
        "declared": False,
    }
    allowed = samya.evaluate_benchmark(manifest(min_coverage="9/10"), observe(units))
    assert allowed.verdict == "adopt"
    fallback = dataclasses.replace(manifest(), missing_data_rule="fall_back_to_baseline")
    r = samya.evaluate_benchmark(fallback, observe(units))
    assert r.verdict == "adopt"
    assert [c["rule"] for c in r.to_dict()["adoption"]["checks"]] == ["min_aggregate_change"]
    # Full coverage: no implied check, the report is as before.
    full = samya.evaluate_benchmark(manifest(), observe(nine_up_one_down()))
    assert [c["rule"] for c in full.to_dict()["adoption"]["checks"]] == ["min_aggregate_change"]
