# Glossary

The terms used in the learning track, in alphabetical order. Field names are in `code`; each entry says where the
term is introduced. The words of the mechanics side (members, fracture, networks, the elastic experiment) are in
[Mechanics words](../mechanics/glossary.md); where a word has a second meaning there, the entry here says so.

**allocation**: how much of the demand one route takes. `result.allocations` lists one per fallback route.
([page 3](03-reading-a-result.md))

**arc**: in a logistics model, one trip from a facility at one time to a facility at a later time, with a
capacity and a cost per unit. A flight or a truck is an arc. ([page 6](06-logistics.md))

**as_of**: the time a scenario is evaluated at. With `as_of`, a measurement with `observed_at` reports its age
(`age_s`) in `missing_inputs`. ([page 7](07-when-not-ok.md))

**assumptions**: the sentences in every result that state what the answer takes for granted. If one is false for
your system, the answer does not apply. ([page 3](03-reading-a-result.md))

**binding**: a constraint is binding when it has no slack left: raising it could raise the answer. Binding
constraints are listed in `limiting`. ([page 5](05-several-routes.md))

**bounds**: the range the true answer lies in: `recovered_at_least` and `recovered_at_most` (capacity), or
`on_time_at_least` and `on_time_at_most` (logistics). Equal when the answer is exact.
([page 5](05-several-routes.md))

**canonical JSON**: JSON written one fixed way: keys sorted, no spaces, non-ASCII characters escaped. The same
value always gives the same bytes, so its SHA-256 is stable. ([page 8](08-checking-a-seal.md))

**capacity**: the most a route can serve, in the model's unit. ([page 2](02-first-run.md))

**concurrency resource**: a shared resource measured in slots (connections, workers) instead of a rate. Each use
gives `occupancy_s`, the seconds one unit holds a slot. ([worker fleet](../applications/worker-fleet.md))

**constraint**: one limit in a multi-route problem: the demand, a route's capacity, or a shared resource.
`result.constraints` lists each with `used`, `capacity`, `slack` and `binding`. ([page 5](05-several-routes.md))

**decided_by**: which check settled the answer: `zero_demand`, `ineligible`, `no_eligible_route`,
`missing_measurement`, `capacity_bound`, `optimum`, `proved_by_bounds` (since 0.1.1) or `budget_exhausted`. ([page 3](03-reading-a-result.md))

**deadline**: in logistics, the latest arrival time that counts. Deadlines are inclusive, to the second.
([page 6](06-logistics.md))

**demand**: the amount that lost its route and needs a new one, in the model's unit. ([page 2](02-first-run.md))

**digest**: a SHA-256 fingerprint of an input or a result, written as 64 hexadecimal characters. The same input
gives the same digest on every machine. ([page 8](08-checking-a-seal.md))

**eligibility**: your approval of each fallback route, `True` or `False`. SAMYA never assumes it.
([page 4](04-first-capacity-question.md))

**excluded_late**: in a logistics result, the arcs that reach a delivery only after its deadline, with
`late_by_s`. ([page 6](06-logistics.md))

**facility**: in a logistics model, a place goods can be: a warehouse, an airport, a store.
([page 6](06-logistics.md))

**fallback route**: a route that may take the lost demand. Listed in the scenario's `fallback_routes`.
([page 2](02-first-run.md))

**holdover**: goods waiting at a facility between two times. SAMYA adds holdovers automatically.
([page 6](06-logistics.md))

**input_sha256**: the digest of the model's and the scenario's digests together. The same inputs give the same
`input_sha256` on every machine. ([page 8](08-checking-a-seal.md))

**limiting**: the constraints that bind, each with how much it had available. ([page 3](03-reading-a-result.md))

**measurement**: a number with the time it was observed: `samya.Measurement(value, observed_at=..., note=...)`.
([page 7](07-when-not-ok.md))

**missing_inputs**: the unknown inputs the answer depends on, each with a path and a reason (`unknown` or
`expired`). ([page 3](03-reading-a-result.md))

**model**: what exists and what was measured: routes, shared resources, the unit (`CapacityModel`), or
facilities and arcs (`LogisticsModel`). On the mechanics side a model holds members and nodes
([Mechanics words](../mechanics/glossary.md)). ([page 4](04-first-capacity-question.md))

**node** (search node): one step of the multi-route search. `search.nodes` counts them; `max_search_nodes` caps
them per solve (two solves when an input is unknown). Not the same as a node of a network, a point where members
meet ([Mechanics words](../mechanics/glossary.md)). ([page 7](07-when-not-ok.md))

**occupancy_s**: for a concurrency resource, the seconds one unit of demand holds one slot.
([worker fleet](../applications/worker-fleet.md))

**partial**: the status when some of the demand has a place and the rest is unmet. The numbers are exact.
([page 3](03-reading-a-result.md))

**recovered**: how much of the demand the fallback routes take. ([page 2](02-first-run.md))

**resource_limited**: the status when a work budget ran out before SAMYA could decide: the multi-route search
stopped at its node budget (the allocation found is valid; `bounds` gives the range of the best), or a logistics
run stopped at its flow work budget (no plan; `bounds` gives the range of the on-time total). The mechanics
solvers have their own budgets ([Mechanics words](../mechanics/glossary.md)). ([page 7](07-when-not-ok.md))

**result_sha256**: the digest of the result's canonical JSON without this field: the result's **seal**.
([page 8](08-checking-a-seal.md))

**route**: a path that can serve demand: a mirror, a region, a worker pool. ([page 1](01-what-samya-is.md))

**scenario**: what happened: the lost route, the demand, the fallbacks and their eligibility
(`OutageScenario`), or the supply and deliveries (`ShipmentScenario`). On the mechanics side, the load or stretch
applied to a model ([Mechanics words](../mechanics/glossary.md)). ([page 4](04-first-capacity-question.md))

**seal**: see `result_sha256`. A result is sealed when its `result_sha256` recomputes.
([page 8](08-checking-a-seal.md))

**shared resource**: a limit several routes draw on, such as an index or a connection pool. It is one
constraint, however many routes use it. ([page 4](04-first-capacity-question.md))

**slack**: how much of a constraint is left. A binding constraint has slack 0. ([page 5](05-several-routes.md))

**spare**: a route's capacity minus its used load. ([page 5](05-several-routes.md))

**status**: the first thing to read in a result: `complete`, `partial`, `unknown` or `resource_limited`
(logistics: `complete`, `partial` or `unknown`, and from 0.1.1 also `resource_limited`). ([page 3](03-reading-a-result.md))

**time-expanded network**: a network with one point per facility per time, so that trips and waiting are both
arcs. ([page 6](06-logistics.md))

**unit**: the one unit every capacity, load and demand in a capacity model uses, for example `reads/min`. SAMYA
never converts units. ([page 4](04-first-capacity-question.md))

**unknown**: the status when an input the answer needs is `None`. Unknown is never treated as zero.
([page 3](03-reading-a-result.md#unknown-is-not-zero))

**unmet**: how much of the demand has nowhere to go. `recovered + unmet == demand` when both are known.
([page 2](02-first-run.md))

**unmet_by_cutoff**: in logistics, the supply that does not arrive by the deadline. `on_time + unmet_by_cutoff`
is the total supply. ([page 6](06-logistics.md))

**unresolved_inputs**: unknown inputs the answer does not depend on. They are listed, but the answer is known.
([page 5](05-several-routes.md))

**used**: the load a route already carries, in the model's unit. ([page 2](02-first-run.md))

**ValidationError**: the exception raised for a refused input, with a stable `code` and a `path`.
([page 7](07-when-not-ok.md))
