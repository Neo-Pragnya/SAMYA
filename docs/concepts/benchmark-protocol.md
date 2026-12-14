# Paired comparison against a declared baseline

`evaluate_benchmark` compares a candidate method with a simple baseline on a frozen population. The comparator,
the missing-data rule, the leakage policy and the adoption thresholds are all declared in a manifest before
any outcome is read.

In plain words: you have a simple method you use today (the **baseline**) and a new one you might adopt (the
**candidate**). You write down, before looking at any results, which cases count (the **population**, for
example ten incidents), how to score them, and what the candidate must achieve to be adopted. Then SAMYA
compares the two case by case (a **paired** comparison) and tells you `adopt` or `retain_baseline`, keeping
every loss in the report. The written-down rules are the **manifest**; the measured outcomes are the
**observations**.

## In one picture

![A terminal in examples/mechanics runs samya benchmark with incidents-manifest.json and incidents-observations.json. The report's adoption check min_aggregate_change has met false, observed -11, required 0, so the verdict is retain_baseline, with aggregate_change -11; the loss is kept, negative_results lists i10 with improvement -20. Then python benchmark_compare.py prints three cases: all known gives retain_baseline; when i10 abstains the verdict is still retain_baseline, with wins 9, losses 0, abstained 1, win_rate 1/1, coverage 9/10, aggregate_change 9 and an implied min_coverage check (declared False, observed 9/10, required 1/1, not met); when i09 used a late feature it gives retain_baseline and lists the excluded feature queue_depth on i09, late by 300 s.](../assets/flows/mech-benchmark-cli.svg)

## The manifest (`samya.benchmark-manifest/1`)

- `population`: the unit IDs (incidents, scenarios), frozen at `frozen_at`. Each unit counts once, whatever
  happens to it: it stays in `counts.population` and in the coverage denominator. The win rate's denominator is
  the compared units only (see the report below).
- `decision_unit`: what one unit is (for example `incident`); win rates count these, not requests.
- `cutoff`: the default scenario cut-off. A unit may override it.
- `baseline` and `candidate`: IDs and descriptions.
- `metric`: name, unit and `direction` (`higher_is_better` or `lower_is_better`). Improvement is candidate −
  baseline for higher-is-better metrics and baseline − candidate otherwise.
- `missing_data_rule`: `abstain` (a unit without a candidate value stays in the population as an abstention)
  or `fall_back_to_baseline` (also reports `aggregate_under_fallback`, scoring abstentions as the baseline).
- `leakage_policy`: `reject` or `exclude`.
- `adoption_rule`: any of `min_aggregate_change`, `min_win_fraction`, `max_unit_loss`, `min_coverage`.

## Observations (`samya.benchmark-observations/1`)

Per unit: `baseline`, `candidate` (or `null` with an `abstain_reason`), an optional `cutoff`, and the
`features` used, each with its `observed_at`. Values are exact decimals, written as in
[component counts](component-counts.md).

## Temporal leakage

A feature observed after its unit's cut-off would let the candidate see the future.

- Under `reject`, the whole run fails with `validation.temporal_leakage`, naming the first late feature.
- Under `exclude`, that unit becomes an abstention, and the feature is listed in `excluded_features` with
  `late_by_s`.

Only declared timestamps can be checked. Leakage through a feature the observations do not list is not
detected.

## The report (`samya.benchmark-report/1`)

- `counts`: population, compared, wins, losses, ties, abstained, missing.
- `win_rate` and `coverage` as reduced fractions with their numerators and denominators. Abstentions stay
  in the coverage denominator, so 5 abstentions out of 10 give coverage 5/10. The win rate is
  `wins / compared`, the rate on the compared units: 9 wins with one abstention out of 10 give 9/9, written
  `1/1`. `min_win_fraction` uses the same rate. The rate over the whole population is `counts.wins` over
  `counts.population`. Coverage is
  `supported / population` (`{"supported", "population", "fraction"}`).
- `aggregate_change` (the sum of improvements) and the worst and best unit changes.
- `units`: every unit's outcome. `negative_results`: every loss, kept in full. A candidate that loses is never
  dropped from the artifact.
- `adoption`: each declared check with `required`, `observed` and `met`, and the `verdict`. The verdict is
  `adopt` only when every check is met and the candidate does not underperform; otherwise it is
  `retain_baseline`. A check needs at least one compared unit to be met. Under `missing_data_rule: abstain`, a
  rule that declares no `min_coverage` needs every unit compared: while a unit abstains or is missing, the
  report adds an implied check `{"rule": "min_coverage", "required": "1/1", "declared": false, "met": false}`, so
  an abstention on a losing unit cannot turn the verdict to `adopt` (since 0.1.1). Declare `min_coverage` to
  allow abstentions, or use `fall_back_to_baseline`, where the baseline decides an abstained unit (improvement 0).
- `candidate_underperforms_baseline`: true when at least one unit was compared and the aggregate change is
  negative.

## Example

The candidate gains 1 on nine incidents and loses 20 on the tenth. The report shows 9/10 wins and an aggregate
change of −11, keeps the loss in `negative_results`, and gives the verdict `retain_baseline` under a
`min_aggregate_change` of 0.

The report computes no uncertainty interval: there is no resampling. It gives paired counts and sums only.

### The example, run three ways

[`examples/mechanics/benchmark_compare.py`](../../examples/mechanics/benchmark_compare.py) runs the case above,
then the same case with the losing incident abstaining, then with a late feature:

<!-- include: examples/mechanics/benchmark_compare.py -->
```python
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
```

<!-- include: examples/mechanics/expected/benchmark_compare.txt -->
```text
1. all known: verdict retain_baseline
  wins 9, losses 1, ties 0, abstained 0, missing 0 (population 10)
  win_rate 9/10, coverage 1/1, aggregate_change -11
  negative_results: [('i10', '-20')]
  check: {'met': False, 'observed': '-11', 'required': '0', 'rule': 'min_aggregate_change'}
2. i10 abstains: verdict retain_baseline
  wins 9, losses 0, ties 0, abstained 1, missing 0 (population 10)
  win_rate 1/1, coverage 9/10, aggregate_change 9
  negative_results: []
  check: {'met': True, 'observed': '9', 'required': '0', 'rule': 'min_aggregate_change'}
  check: {'declared': False, 'met': False, 'observed': '9/10', 'required': '1/1', 'rule': 'min_coverage'}
3. i09 saw the future: verdict retain_baseline
  wins 8, losses 1, ties 0, abstained 1, missing 0 (population 10)
  win_rate 8/9, coverage 9/10, aggregate_change -12
  negative_results: [('i10', '-20')]
  check: {'met': False, 'observed': '-12', 'required': '0', 'rule': 'min_aggregate_change'}
  check: {'declared': False, 'met': False, 'observed': '9/10', 'required': '1/1', 'rule': 'min_coverage'}
  excluded feature: queue_depth on i09, late by 300 s
case 2 under three adoption rules:
  min_coverage None: verdict retain_baseline, coverage check [{'declared': False, 'met': False, 'observed': '9/10', 'required': '1/1', 'rule': 'min_coverage'}]
  min_coverage 1/1: verdict retain_baseline, coverage check [{'met': False, 'observed': '9/10', 'required': '1/1', 'rule': 'min_coverage'}]
  min_coverage 9/10: verdict adopt, coverage check [{'met': True, 'observed': '9/10', 'required': '9/10', 'rule': 'min_coverage'}]
```

Reading it:

1. **All known**: 9 wins, 1 loss of 20, aggregate −11. The single check `min_aggregate_change` 0 is not met:
   `retain_baseline`. The loss is kept in `negative_results`.
2. **i10 abstains**: the losing incident has no candidate value, so it is not compared. The aggregate is now
   +9, so `min_aggregate_change` is met. The win rate reads `1/1` (9 of 9 compared) while coverage reads `9/10`.
   Because the rule declares no `min_coverage` and a unit abstained, the report adds an implied check
   (`"declared": False`, required `1/1`, observed `9/10`, not met), and the verdict is `retain_baseline`.
3. **i09 saw the future**: under `leakage_policy` `exclude`, i09 becomes an abstention and the late feature is
   listed with `late_by_s` 300. The loss on i10 decides (aggregate −12), and the implied coverage check fails too:
   `retain_baseline`.

### Abstentions and `min_coverage`

Case 2 is the trap the implied check closes. Without it, one abstention on the unit the candidate would have
lost removes that loss from the sum and would turn the verdict to `adopt`; SAMYA 0.1.0 did exactly that. Since
0.1.1, under `missing_data_rule: abstain` a rule that declares no `min_coverage` needs every unit compared. To
allow some abstentions, declare how many. The last lines of the output run case 2 under three rules:

| `adoption_rule` | `min_coverage` check | Verdict |
|---|---|---|
| `min_aggregate_change="0"` | implied (`declared: False`): observed `9/10`, required `1/1`, not met | `retain_baseline` |
| `min_aggregate_change="0", min_coverage="1/1"` | observed `9/10`, required `1/1`, not met | `retain_baseline` |
| `min_aggregate_change="0", min_coverage="9/10"` | observed `9/10`, required `9/10`, met | `adopt` |

`min_coverage` and `min_win_fraction` are fraction text `"p/q"` with `0 ≤ p ≤ q`; `"1"` is refused with
`validation.invalid_number`. The `fall_back_to_baseline` missing-data rule is the other guard: it also reports
`aggregate_under_fallback`, which scores abstentions as the baseline.

### Rates over the population

`win_rate` stays on the compared units (decided on 2026-12-14, [open questions](../open-questions.md#decided-on-2026-12-14)),
because `min_win_fraction` is defined on it. The specification asks a report to publish its aggregate change, win
rate and abstention rate over the same held-out population, and those rates come from `counts`: the win rate
over the population is `counts.wins / counts.population`, and the abstention rate is
`counts.abstained / counts.population`. Publish both win rates and say which is which.
[`examples/mechanics/population_rates.py`](../../examples/mechanics/population_rates.py) prints them for case 1 and
case 2:

<!-- include: examples/mechanics/population_rates.py -->
```python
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
```

<!-- include: examples/mechanics/expected/population_rates.txt -->
```text
all known: counts {'abstained': 0, 'compared': 10, 'losses': 1, 'missing': 0, 'population': 10, 'ties': 0, 'wins': 9}
  win_rate, wins / compared:              9/10
  coverage, supported / population:       1/1
  wins / population:                      9/10
  abstained / population:                 0
i10 abstains: counts {'abstained': 1, 'compared': 9, 'losses': 0, 'missing': 0, 'population': 10, 'ties': 0, 'wins': 9}
  win_rate, wins / compared:              1/1
  coverage, supported / population:       9/10
  wins / population:                      9/10
  abstained / population:                 1/10
```

With every outcome known, both win rates are `9/10`. When i10 abstains, `win_rate` reads `1/1` (9 wins out of 9
compared) while the rate over the population stays `9/10`, and the abstention rate is `1/10`.

## Verdicts and what each asks you to do

| Verdict | What to do |
|---|---|
| `adopt` | Every check is met (the declared ones, and the implied `min_coverage` check under `abstain`) and the candidate does not underperform. Still read `abstained`, `coverage` and `negative_results` before acting. |
| `retain_baseline` | At least one check failed (`adoption.checks` says which, with `observed` and `required`), or the aggregate change is negative. Keep the baseline; the report keeps the evidence. |

A late feature under `leakage_policy` `reject` gives no verdict: the run fails with
`validation.temporal_leakage`.

## Common mistakes

- **Declaring only `min_aggregate_change`.** Abstentions can then remove losses from the sum; add
  `min_coverage`.
- **Reading `win_rate` as wins out of the population.** It is wins out of compared units; the rate over the
  population is `counts.wins / counts.population` ([rates over the population](#rates-over-the-population)).
- **Writing `min_coverage="1"`.** Rates are fraction text: `"1/1"`.
- **Expecting leakage checks on undeclared features.** Only features listed with `observed_at` are checked.
- **Reading the aggregate as significant.** There is no interval; with ten units, one unit can decide.

## Where this applies

Deciding whether a new method (a routing rule, a forecasting model, a recovery plan) should replace a simple
one, on a fixed set of past cases, with the rules fixed before the outcomes are read and every loss kept in
the record.

## What you learned

- The manifest fixes the population, metric, missing-data rule, leakage policy and adoption checks in advance.
- The report gives paired counts, the aggregate change, every loss and a verdict.
- `win_rate` divides by compared units, `coverage` by the population; declare `min_coverage` so abstentions
  cannot flip the verdict. The win rate over the population is `counts.wins / counts.population`.

## Next

- [Component counts](component-counts.md): the other analysis tool in this area.
- [Open questions](../open-questions.md#geometry-and-benchmarking): decisions this release makes.
