"""Two win rates from one benchmark report: over the units compared, and over the whole population.

`win_rate` (and the adoption rule `min_win_fraction`) count only the units that were compared. A report that
publishes its figures over the same held-out population also needs the rates over the population. They come
from `counts`: the win rate over the population is counts.wins / counts.population, the abstention rate is
counts.abstained / counts.population. The numbers are synthetic: the ten incidents of benchmark_compare.py, once
with every outcome known and once with incident i10 abstaining.

    python population_rates.py
"""

from fractions import Fraction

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
gains = [samya.UnitObservation(f"i{n:02d}", 100, 101) for n in range(1, 10)]
cases = {
    "all known": [*gains, samya.UnitObservation("i10", 100, 80)],
    "i10 abstains": [*gains, samya.UnitObservation("i10", 100, None, abstain_reason="timeout")],
}

for label, units in cases.items():
    report = samya.evaluate_benchmark(
        manifest, samya.BenchmarkObservations(benchmark_id="recovery-2026q1", units=tuple(units))
    )
    counts = report.to_dict()["counts"]
    print(f"{label}: counts {counts}")
    print(f"  win_rate, wins / compared:              {report.win_fraction}")
    print(f"  coverage, supported / population:       {report.coverage}")
    print(
        f"  wins / population:                      {Fraction(counts['wins'], counts['population'])}"
    )
    print(
        f"  abstained / population:                 {Fraction(counts['abstained'], counts['population'])}"
    )
