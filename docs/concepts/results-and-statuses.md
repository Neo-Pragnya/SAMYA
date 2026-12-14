# Results and statuses

SAMYA keeps "zero", "unknown" and "not modelled" apart, and every status says what decided it. This page is the
reference; [learn 3](../learn/03-reading-a-result.md) and [learn 7](../learn/07-when-not-ok.md) teach the same
ground with worked runs.

![Four real runs of 30 reads/min on the guide mirror (15 spare). Index not modelled: partial, recovered 15. Index headroom 6: partial, recovered 6. Index headroom 0: partial, recovered 0. Index headroom null: unknown, recovered null, missing resources/index/headroom.](../assets/figures/tri-state.svg)

## Measurements (capacity)

| In the model | Meaning |
|---|---|
| field omitted (resource) | not modelled: this limit does not apply |
| `null` | unknown: the limit exists but nobody measured it |
| `0` | known to be zero: a binding limit |

A route's `capacity` and `used` are required, but may be `null`. A measurement may be an object
`{"value": …, "observed_at": "…Z", "note": …}`; when the scenario has `as_of`, the result reports its age.
For example, `Measurement(None, observed_at="2026-03-02T11:45:00Z", note="expired")` with `as_of`
`2026-03-02T12:00:00Z` gives `unknown`, and `missing_inputs` reports reason `expired`, `age_s` 900
([`examples/when_not_ok.py`](../../examples/when_not_ok.py)).

## Allocation status

| Status | When | `decided_by`, one route | `decided_by`, several routes |
|---|---|---|---|
| `complete` | all displaced demand fits (also when demand is zero) | `zero_demand` or `capacity_bound` | `zero_demand`, `optimum` or `proved_by_bounds` |
| `partial` | some or none of it fits; `unmet` > 0; `limiting` names the binding limit | `ineligible` or `capacity_bound` | `no_eligible_route`, `optimum` or `proved_by_bounds` |
| `unknown` | a measurement needed to decide is `null`; `missing_inputs` lists it | `missing_measurement` | `missing_measurement`, with `bounds` |
| `resource_limited` | the search stopped at `max_search_nodes` before its bounds met; the best allocation found and `bounds` are reported | not produced | `budget_exhausted` |

Every leaf below is a real run, with the status and `decided_by` it returned:

![The capacity decision map. Five checks in order: demand zero, fallback approved, every needed number measured, search finished within its budget, all demand fits. Leaves: demand 0 gives complete, zero_demand; mirror not approved gives partial, ineligible; used null gives unknown, missing_measurement; eight routes with a budget of 5 nodes give resource_limited, budget_exhausted, bounds 26 to 29; demand 10 gives complete, capacity_bound; demand 30 gives partial, capacity_bound.](../assets/figures/status-map.svg)

<!-- explainer: statuses -->

Evaluation order: zero demand, eligibility, missing measurements, then bounds (route spare capacity and every
shared-resource headroom; the smallest binds). An ineligible fallback gives
`partial` with nothing recovered, whatever its measurements say.

A route whose `used` is above its `capacity` is a valid observation, not an error: its spare is 0
(`max(0, capacity − used)`), so it recovers nothing, and `assumptions` says by how much it is over capacity.

## Logistics status

`solve_logistics` returns `complete` (every unit of supply arrives on time), `partial` or `unknown` (a `null`
capacity changes the on-time total; `bounds` holds both totals). `decided_by` is `optimum` or
`missing_measurement`. Since 0.1.1 it can also return `resource_limited` with `decided_by: "work_budget"` when the
flow work budget `max_flow_work` runs out: the plan fields are `null`, `bounds` brackets the on-time total and
`budget` gives the work done ([logistics](logistics.md#statuses)). `complete` compares with the whole supply, not
with a delivery's `quantity`: to see whether an order was filled, compare `deliveries[].on_time` with its
`quantity` (see [stock before a deadline](../applications/stock-before-deadline.md)).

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
