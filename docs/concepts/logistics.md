# On-time delivery on a time-expanded network

`solve_logistics` answers: of the goods waiting at their origins, how many reach their destinations by the
deadline, at what cost, and what stops the rest?

![A time axis from 08:00 to 12:30 with lanes ORIGIN and DEST and a deadline at 12:00. Ground carries 8 pallets from 08:00 to 12:00:00, on time; 12 pallets wait at ORIGIN until the early flight at 09:00, which lands at 11:30; the late flight lands at 12:15 and is excluded. Status partial, on time 20, unmet by cutoff 10, cost 680 usd, limited by early-flight and ground.](../assets/figures/logistics-timeline.svg)

[Learn 6](../learn/06-logistics.md) teaches this solver step by step.

## The network

A vertex is a **facility at an instant** (UTC, whole seconds). Every declared arc runs from one facility-time
to another:

- `transport` arcs (a flight, a truck) with `capacity` and `cost` per unit;
- `handling` arcs inside a site;
- `holdover` arcs, if you declare them yourself.

Goods may also wait: consecutive instants of the same facility are joined automatically by holdover arcs. Their
capacity is the facility's `storage`, unlimited when storage is omitted.

A **vertex capacity** (for example a dock that can load 15 pallets at 08:00:01) is modelled by splitting that
facility-time into an in-vertex and an out-vertex joined by an arc of that capacity. Every route through the
dock then shares the one limit.

## Deadlines are inclusive, at seconds resolution

A delivery to facility F with deadline D accepts every arrival at F at an instant t ≤ D. An arrival exactly
at 12:00:00 for a noon deadline is on time; 12:00:01 is late. Arcs that reach a delivery facility only after
its deadline are listed in `excluded_late` with `late_by_s`, so a late route is excluded because of its time
and never because of its capacity.

## The objective and the algorithm

1. Maximize units delivered on time.
2. Then minimize total cost.
3. Then the declared stable tie rule: arcs earlier in `tie_order` are preferred. `tie_order` defaults to the
   arc IDs in sorted order; if you give it, it must list every arc.

This is solved exactly as an integer **min-cost max-flow**, by successive shortest paths with Dijkstra and
node potentials (Johnson reweighting). Each arc's cost is the pair (cost, tie rank), compared
lexicographically, so the tie rule never trades against real cost.

Why this algorithm: all capacities are integers, so successive shortest paths gives an integral optimum. Each
augmentation is one Dijkstra run on non-negative reduced costs. The number of augmentations is bounded by the
number of distinct shortest-path lengths, and on these fixtures it is small: 2 on the 30-pallet example, and
53 on a generated network with 1,000 arcs. A general LP solver would add a dependency and floating point;
cost scaling and network simplex are faster asymptotically but more code to get exactly right. The proptest
in `crates/samya-core/src/flow.rs` checks the result against brute-force enumeration on small networks.

## Accounting

- `on_time` and `unmet_by_cutoff` always add up to the total supply.
- `conservation` records the balance at every facility-time vertex: dispatched supply plus arrivals equals
  departures plus deliveries. It reports `balanced`, `max_vertex_imbalance`, and per supply how much was
  dispatched and how much is `held_at_origin`.
- `limiting` lists the minimum cut: arcs, vertex capacities, storage or delivery quantities that, if raised,
  could raise the on-time total.
- `flows` gives every declared arc's flow, and `holdovers` every automatic holdover with flow.
- `cost.total` and `tie_rule.tie_rank_sum` are JSON integers, written as exact decimal text when they
  exceed 2^64 - 1 (the Python `LogisticsResult.cost_total` is always an `int`).

## Limits

Every capacity, storage, vertex capacity, supply and delivery quantity, and the total supply, is at most
2^53 - 1; total supply times the sum of all arc costs must stay below 2^120. Larger values are
`validation.invalid_number`. Within these limits every flow and cost is computed exactly in 64- and 128-bit
integers.

## Unknown capacities

An arc, storage or vertex capacity given as `null` is unknown. As in multi-route allocation, the network is
solved with every unknown at 0 and with every unknown unlimited. Equal on-time totals give a known answer that
lists the unknowns in `unresolved_inputs`. Different totals give status `unknown`, with the two totals in
`bounds` and the unknowns in `missing_inputs`.

In a known answer with unresolved inputs, the plan (`flows`, `holdovers`), `cost.total` and the tie-rank sum
come from the solve with every unknown at 0, so the plan works whatever the unknown values are. Its cost is the
cost of that plan, not the least cost: if an unknown arc is cheaper, using it could cost less, but only if its
capacity turns out to be there. `assumptions` then says the plan uses known capacity only.

## Statuses

`complete`, `partial`, `unknown`, `resource_limited` (since 0.1.1). `complete` means every unit of supply arrives on time
(`on_time` equals `supply`); `partial` means some supply does not. The supply is what has to arrive: a
delivery's `quantity` only caps what that delivery accepts, it is not a demand. So a delivery that receives its
whole `quantity` while other supply stays at its origin is still `partial`, with that supply in
`unmet_by_cutoff`. To ask whether an order was filled, compare `deliveries[].on_time` with its `quantity`; when
the cap is what stops more arriving, `limiting` lists it as `delivery_quantity`.

The flow solves count the arcs their shortest-path searches examine. The scenario's `max_flow_work` (default
10^8) caps that count over both solves; once it is passed no new search starts, and the result is
`resource_limited` with `decided_by: "work_budget"`. Its `bounds` hold the flow reached so far (at least) and
the total supply (at most), `budget` gives `max_flow_work` and `work_done`, and the plan fields (`on_time`,
`flows`, `cost.total`) are `null`. Unknown inputs are then listed in `missing_inputs`.

[`examples/logistics_budget.py`](../../examples/logistics_budget.py) runs the cancelled-flight network of the
example below with `max_flow_work=20`:

<!-- include: examples/expected/logistics_budget.txt -->
```text
status:     resource_limited
decided by: work_budget
budget:     {'max_flow_work': 20, 'work_done': 22}
bounds:     {'on_time_at_least': 8, 'on_time_at_most': 30}
on_time: None, cost: None
flows: [('early-flight', None), ('ground', None), ('late-flight', None)]
default budget: partial, 20 of 30 on time
```

The first search examined 22 arcs, passing the budget of 20, so no second search started; `bounds` keeps the 8
pallets that search routed and the supply of 30. `work_done` can exceed `max_flow_work` by the work of the one
search that crossed it.

## Example

Thirty pallets at ORIGIN from 08:00, due at DEST by noon. An early flight carries 12 (arrives 11:30), ground
carries 8 (arrives 12:00:00), and a later flight carries 20 but lands at 12:15. Result: 20 on time, 10 unmet by
the cutoff, and the late flight in `excluded_late`. [`examples/logistics_flight.py`](../../examples/logistics_flight.py)
prints:

<!-- include: examples/expected/logistics_flight.txt -->
```text
status: partial
on time: 20 of 30 pallets
unmet by cutoff: 10
cost: 680 usd
  early-flight: carries 12
  ground: carries 8
  late-flight: carries 0
  late-flight is not used: it arrives 900 s after the deadline
  12 wait at ORIGIN from 08:00:00 to 09:00:00
limited by: arc 'early-flight' (capacity 12)
limited by: arc 'ground' (capacity 8)
```

Step through five variations of it (fewer pallets, one second late, an unknown capacity):

<!-- explainer: logistics -->

 Add a shared dock of 15 in front of both on-time routes:
15 on time, 15 unmet, and the dock in `limiting`. The fixtures are in `acceptance/fixtures/projects/models/`
(`logistics-*.json`).
