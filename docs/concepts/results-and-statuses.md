# Results and statuses

SAMYA keeps "zero", "unknown" and "not modelled" apart, and every status says what decided it.

## Measurements (capacity)

| In the model | Meaning |
|---|---|
| field omitted (resource) | not modelled: this limit does not apply |
| `null` | unknown: the limit exists but nobody measured it |
| `0` | known to be zero: a binding limit |

A route's `capacity` and `used` are required, but may be `null`. A measurement may be an object
`{"value": …, "observed_at": "…Z", "note": …}`; when the scenario has `as_of`, the result reports its age.

## Allocation status

| Status | When | `decided_by` |
|---|---|---|
| `complete` | all displaced demand fits (also when demand is zero) | `zero_demand` or `capacity_bound` |
| `partial` | some or none of it fits; `unmet` > 0; `limiting` names the binding limit | `ineligible` or `capacity_bound` |
| `unknown` | a measurement needed to decide is `null`; `missing_inputs` lists it | `missing_measurement` |

Evaluation order: zero demand, eligibility, missing measurements, then bounds (route spare capacity and every
shared-resource headroom; the smallest binds). An ineligible fallback gives
`partial` with nothing recovered, whatever its measurements say.

A route whose `used` is above its `capacity` is a valid observation, not an error: its spare is 0
(`max(0, capacity − used)`), so it recovers nothing, and `assumptions` says by how much it is over capacity.

## Fracture state

| State | When |
|---|---|
| `equilibrium` | the survivors carry the load without any overload |
| `no_load_path` | every member was removed; reaction is 0 |
| `resource_limited` | the equilibrium-solve budget ran out before a decision, or a digit budget stopped the exact engine before its first solve (`diagnostics.digit_budget`); `reaction_N` and `surviving` are `null` |

Options: `protocol` is `batch` (remove every overloaded member each round) or `sequential_largest_overload`
(remove the one with the largest absolute overload, smallest ID on ties). `overload_rule` is `strict` (fail when
force > strength) or `inclusive` (force >= strength). `record` is `full` (every member in every round) or
`summary`. Control is by `force` (load held, shared again after each removal) or by `extension` (displacement
held).

The `ledger` checks conservation: in force mode, applied = carried + unmet in every round.

## Member report

`balanced` when the largest free-node residual is within the scenario's tolerance threshold, otherwise
`unbalanced`. Each member reports length, extension, signed force, energy and whether it is active (a cable
in compression and a strut in tension carry nothing). A configuration whose length, force or energy exceeds the
binary64 range is refused with `validation.domain` (the report never holds a non-number).

## Errors

Errors are not statuses. A bad input raises `ValidationError` (`validation.*`), an unknown schema major raises
`UnsupportedVersionError` (`unsupported.schema_version`), and a feature outside 0.1 raises
`UnsupportedFeatureError` (`unsupported.feature`). Each carries `code`, `message`, a JSON-pointer `path` and
`details`.
