"""Did a candidate method beat a simple baseline on a frozen set of ten incidents? Three versions of the answer.

The candidate completes one more request than the baseline on nine incidents and 20 fewer on the tenth. The
manifest (the rules) is frozen before any outcome is read; here it adopts the candidate only if the summed
change is at least 0. The numbers are synthetic.

1. All ten outcomes known.
2. Incident i10 has no candidate outcome (the candidate abstained).
3. On incident i09 the candidate used a feature observed after the incident's cut-off (it saw the future).

Then case 2 again under three adoption rules, to show what a declared min_coverage changes.

    python benchmark_compare.py
"""

import dataclasses

import samya

manifest = samya.BenchmarkManifest(
    benchmark_id="recovery-2026q1",
    frozen_at="2026-01-01T00:00:00Z",
    population=tuple(f"i{n:02d}" for n in range(1, 11)),
    cutoff="2026-02-01T00:00:00Z",
    baseline_id="eligible-spare-headroom",
    candidate_id="multi-route",
    metric="eligible_completions",
    metric_unit="requests",
    leakage_policy="exclude",
    adoption_rule=samya.AdoptionRule(min_aggregate_change="0"),
)


def observe(units: list[samya.UnitObservation]) -> samya.BenchmarkObservations:
    return samya.BenchmarkObservations(benchmark_id="recovery-2026q1", units=tuple(units))


gains = [samya.UnitObservation(f"i{n:02d}", 100, 101) for n in range(1, 10)]
late = samya.Feature("queue_depth", observed_at="2026-02-01T00:05:00Z")
cases = {
    "1. all known": [*gains, samya.UnitObservation("i10", 100, 80)],
    "2. i10 abstains": [*gains, samya.UnitObservation("i10", 100, None, abstain_reason="timeout")],
    "3. i09 saw the future": [
        *gains[:8],
        samya.UnitObservation("i09", 100, 101, features=(late,)),
        samya.UnitObservation("i10", 100, 80),
    ],
}

for label, units in cases.items():
    r = samya.evaluate_benchmark(manifest, observe(units))
    print(f"{label}: verdict {r.verdict}")
    print(
        f"  wins {r.wins}, losses {r.losses}, ties {r.ties}, abstained {r.abstained}, missing {r.missing}"
        f" (population {r.population})"
    )
    print(
        f"  win_rate {r.win_fraction}, coverage {r.coverage}, aggregate_change {r.aggregate_change}"
    )
    print(f"  negative_results: {[(n.unit, n.improvement) for n in r.negative_results]}")
    for check in r.to_dict()["adoption"]["checks"]:
        print(f"  check: {check}")
    for f in r.excluded_features:
        print(f"  excluded feature: {f['feature']} on {f['unit']}, late by {f['late_by_s']} s")

print("case 2 under three adoption rules:")
for rule in (
    samya.AdoptionRule(min_aggregate_change="0"),
    samya.AdoptionRule(min_aggregate_change="0", min_coverage="1/1"),
    samya.AdoptionRule(min_aggregate_change="0", min_coverage="9/10"),
):
    variant = dataclasses.replace(manifest, adoption_rule=rule)
    r = samya.evaluate_benchmark(variant, observe(cases["2. i10 abstains"]))
    coverage = [c for c in r.to_dict()["adoption"]["checks"] if c["rule"] == "min_coverage"]
    print(f"  min_coverage {rule.min_coverage}: verdict {r.verdict}, coverage check {coverage}")
