# Paired comparison against a declared baseline

`evaluate_benchmark` compares a candidate method with a simple baseline on a frozen population. The comparator,
the missing-data rule, the leakage policy and the adoption thresholds are all declared in a manifest before
any outcome is read.

## The manifest (`samya.benchmark-manifest/1`)

- `population`: the unit IDs (incidents, scenarios), frozen at `frozen_at`. Each unit counts once, in every
  denominator, whatever happens to it.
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
  `counts.population`.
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
