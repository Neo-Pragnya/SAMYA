# Several fallback routes and shared resources

`allocate_capacity` takes the multi-route path when a scenario names more than one fallback route, or when the
model uses any multi-route feature (`uses`, `cost`, `latency_ms`, a concurrency resource). With one fallback and
none of these features it keeps the single-route path, and its results are byte-identical to that path's results.

![Thirty reads/min leave lost route A. Mirror B takes 10 and mirror C takes 1. The shared index is full at 12 of 12 calls/min and binds; C keeps 9 reads/min of its own spare. 19 reads/min are unmet. Status partial, decided by optimum.](../assets/figures/multi-route.svg)

The run behind the figure is [`examples/several_routes.py`](../../examples/several_routes.py); its output:

<!-- include: examples/expected/several_routes.txt -->
```text
status: partial (optimum)
recovered 11, unmet 19
  route B: spare 10, takes 10
  route C: spare 10, takes 1
  constraint demand 'demand': used 11 of 30 reads/min (slack 19)
  constraint route_capacity 'B': used 10 of 10 reads/min (binding)
  constraint route_capacity 'C': used 1 of 10 reads/min (slack 9)
  constraint shared_resource 'index': used 12 of 12 index-calls/min (binding)
status: unknown (missing_measurement)
  missing: resources/index/headroom (unknown)
  recovered is at least 0, at most 20
```

[Learn 5](../learn/05-several-routes.md) walks through it. Worked cases: a shared provider rate limit with
route costs ([shared rate limit](../applications/shared-rate-limit.md)) and a concurrency resource
([worker fleet](../applications/worker-fleet.md)).

## The model

- **Routes** have `capacity` and `used` (spare = capacity − used), optional `cost` per unit (in the model's
  `cost_unit`), and `uses`: the resources one unit on this route consumes.
- **Resources** have a stable `id` and a `headroom`. A resource referenced by two routes is **one** constraint
  with **two** incidences: modelling a shared index once is what keeps two independent endpoint estimates
  (10 + 10) from overstating what the index allows (12).
- **`uses`** entries give `resource`, `amount` per unit (default 1) and, for concurrency resources only,
  `occupancy_s` (how long one unit holds a slot).

| Resource `kind` | Headroom is | One unit consumes | Constraint |
|---|---|---|---|
| `rate` (default) | units per period of the model unit, e.g. `index-calls/min` | `amount` | Σ amount · x ≤ headroom |
| `concurrency` | free slots | `amount · occupancy_s` slot-seconds per period | Σ amount · occupancy_s · x ≤ slots · period_s |

### Units are checked, never guessed

- A concurrency resource used without `occupancy_s` is `validation.units`: slots are not a rate.
- `occupancy_s: null` is **unknown**: the answer is `unknown` (or known despite it, see below), and the
  missing input is named, for example `routes/B/uses/pool/occupancy_s`.
- `occupancy_s` on a rate resource, a rate unit over a different period from the model unit, and a `cost`
  without a model `cost_unit` are `validation.units`.
- A plain `resources: [...]` list that names a concurrency resource is `validation.units`.

## Eligibility and deadlines remove variables

An ineligible route gets no variable at all, so it can never receive demand, however much spare it has. Its
measurements are not consulted, so an unknown capacity on an ineligible route cannot make the answer unknown.

With a scenario `deadline_ms`, a route is **guaranteed on time** only when its `latency_ms` components are all
declared `upper_bound` and they sum to at most the deadline (inclusive). A route whose bounds exceed it, or
whose latency is a `mean` or `distribution`, or is missing, is excluded from the projection and reported with
`timeliness` and `excluded_by`. Example: deadline 250 ms, bounds summing to 270 ms: excluded.

## The objective

1. Maximize completed units (equal value per unit).
2. Then minimize total cost.
3. Then follow the declared `fallback_routes` order: among equal-total, equal-cost allocations, the earlier
   route gets as much as possible (the lexicographically largest vector in route order).

The answer is the exact integer optimum, found by depth-first branch and bound over the routes in declared
order, largest value first, so the first optimum found is the one the tie rule picks. Branches are cut by:

- the smaller of two upper bounds on the units still to place: a fractional knapsack bound per shared resource,
  and the LP relaxation bound over all shared resources together (dual prices from a small simplex, re-solved
  at the first ten depths and inherited below; any nonnegative prices give a valid bound, and it is rounded up
  with a margin, so it never cuts a feasible total);
- a greedy allocation found before the search: its total is a floor every branch must reach (it is never used
  to break cost ties, so the tie rule is unaffected);
- dominance: when an earlier route is no costlier and uses no more of every resource than a later one, the
  later route gets units only once the earlier one is at its capacity;
- a greedy lower bound on the cost of the units still needed, once the best total is reached.

`max_search_nodes` (default 1,000,000) caps each solve of the search; `search.nodes` never exceeds it in one
solve, and is the sum of both solves when an input is unknown (see below), so it can then reach twice the budget.
When the cap is reached first the status is
`resource_limited`: the result carries the best allocation found (the search's or the greedy one, whichever is
better) and `bounds` (`recovered_at_least`, `recovered_at_most`), and does not claim optimality. Equal bounds
prove the total only; the cost and the route order may still be improvable. The exception (since 0.1.1): when
the search itself has already reached an allocation whose total equals the upper bound and whose cost equals the
least cost of that total, the allocation is proved optimal, ties included, and the status is decided
(`complete` or `partial`) with `decided_by: "proved_by_bounds"` and `search.exhausted: true`. Property
tests check the optimum, ties included, against brute-force enumeration.

The search is exact but not polynomial. On random instances (`benchmarks/search-results.md`), every seed up to
16 routes and 8 shared resources is proved optimal within the default budget (at most about 0.1 s), 3 of 5
seeds at 20 routes, and none from 24 routes up, where the result is `resource_limited` with bounds.

## Unknown inputs

Unknown spare or headroom on an active route is bounded by solving twice: once with every unknown at 0
(pessimistic) and once with every unknown unlimited (optimistic). An unknown `used` on a route whose capacity is
known counts as 0 in the optimistic solve, so that route's spare stays within its capacity (since 0.1.1).

Missing measurements are decided before bounds, as on the single-route path:

- If the pessimistic allocation already meets the whole demand, the answer is **known** (`complete`). The
  pessimistic allocation is reported, and the unknowns that did not matter are listed in `unresolved_inputs`.
- Otherwise the status is `unknown`, `recovered` is `null`, `bounds` holds both totals, and the unknowns are in
  `missing_inputs`. This holds even when the two totals are equal: zero spare on every route with an unknown
  shared headroom is `unknown` (naming the headroom), exactly as the single-route path answers, and not
  `partial` with 0.
- When the search budget runs out first (`resource_limited`), the unknowns are listed in `missing_inputs` if
  the incumbent falls short of demand (they could still raise the total), and in `unresolved_inputs` only if
  it meets the demand.

## Statuses

`complete`, `partial`, `unknown` and `resource_limited`. The statuses `infeasible` and `underdetermined`, named
in the specification's outline, are not produced:

- `infeasible` cannot occur: every constraint is an upper bound, so allocating nothing is always feasible.
  Zero spare everywhere, with every input measured, gives `partial` with 0 recovered (as the golden vectors
  fix for one route).
- `underdetermined` cannot occur: the cost and route-order rules make the optimum unique.

## What the result explains

- `constraints`: the demand, each route's capacity, and each shared resource with its incidences (`route`,
  `amount`, `coefficient`, `active`), `used`, `slack` and `binding`.
- `limiting`: the binding constraints. A saturated route counts (raising its headroom would raise the total),
  and so does an exhausted shared resource.
- `routes`: per route `eligible`, `timeliness`, `latency_upper_ms`, `excluded_by`, `spare`, `cost_per_unit`
  and `recovered`.
- `objective`, `cost` (`total`, `unit`), `search` (`nodes`, `budget`, `exhausted`) and `deadline_ms`.

## Many single-route problems at once

`allocate_capacity_many` solves many independent single-route problems in one call. The inputs are columns
(Python lists, or packed `array('q')` / bytes); the result is read column by column through `memoryview`s.
Each row means a model with one route `fallback` and optionally one resource `shared`, and the scenario
`row-<i>`. With `seal=True` every row's sealed result is also produced, byte-identical to calling
`allocate_capacity(*batch.documents(i))`. See [the reference](../reference/discrete.md#allocate_capacity_many).
