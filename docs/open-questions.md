# Open questions and assumptions (0.1.0)

Each item is a decision 0.1 makes where the specification leaves room, or a gap that is known.

## Capacity and allocation

Decisions:

1. **Zero spare capacity gives `partial`, not `infeasible`.** The golden vectors fix this. `infeasible` and
   `underdetermined` are never produced for allocation: allocating nothing is always feasible, because every
   constraint is an upper bound, and the tie rules make the optimum unique.
2. **Several fallback routes are supported.** With one fallback and no multi-route feature (`uses`, `cost`,
   `latency_ms`, a concurrency resource), the single-route path answers and its results are byte-identical to
   that path's.
3. **Objective**: maximize completed units, then minimize cost, then fill routes in the declared
   `fallback_routes` order. Equal value per unit; no tenant priorities.
4. **Exhausted search gives `resource_limited`** with the incumbent and `bounds`, never a claimed optimum, unless
   the search had already reached an incumbent its bounds prove optimal, ties included (`decided_by:
   proved_by_bounds`, since 0.1.1). The default budget is 1,000,000 nodes per solve.
5. **Unknown inputs are bounded by two solves** (all unknowns at 0, then unlimited). Missing measurements are
   decided before bounds on both paths: the answer is known only when the pessimistic solve meets the whole
   demand (the unknowns are then listed in `unresolved_inputs`); otherwise it is `unknown`. Zero spare with an
   unknown shared headroom is therefore `unknown` on both paths, naming the headroom.
6. **Slots are not a rate.** A concurrency resource needs `occupancy_s` per use: an absent occupancy is
   `validation.units`, and a `null` occupancy is unknown.
7. **Latency guarantee**: only declared `upper_bound` components count. Their sum is compared inclusively with
   `deadline_ms`. A mean or a distribution never qualifies.
8. **Logistics deadlines are inclusive at whole seconds, in UTC.** Ties after volume and cost are broken by
   `tie_order` (default: sorted arc IDs).
9. **Conformance profile is stricter than the reference oracle** on inputs where the oracle crashes or gives
   non-exact answers: an omitted route `capacity` or `used` is read as unknown (the oracle raises `KeyError`);
   JSON floats for stiffness or strength are refused (the oracle silently computes in floats); whitespace inside
   decimal text is refused; integers above 2^64 − 1 are refused in counts; IDs must be strings. None of these
   appear in the specification's vectors; the differential tests in `tests/test_oracle.py` generate only inputs
   the oracle handles.
10. **A route already over capacity is a valid observation.** `used` above `capacity` gives spare 0, as the
    specification's formula `max(0, C − U)` and golden vector C09 (capacity 4, used 9: `partial`, 0 recovered)
    fix; it is not a validation error. The result's `assumptions` names the route and by how much it is over.
11. **Logistics accounting is against the supply.** The goods in `supply` are the goods that need to arrive:
    `on_time + unmet_by_cutoff = supply`, and `complete` means every unit of supply arrived on time, as in the
    specification's fixture (30 pallets needing a route: 20 on time, 10 unmet). A delivery's `quantity` caps
    what that delivery accepts; it is not a separate demand. Supply that no delivery can accept is unmet, so an
    order that is filled while stock stays in a warehouse is `partial` (`deliveries[].on_time` shows the order
    was filled, and `limiting` lists the cap as `delivery_quantity`).
12. **Logistics unknowns that cannot change the on-time total** give a known result whose plan, `cost.total` and
    tie-rank sum come from the solve with every unknown capacity at 0: a plan that works whatever the unknown
    values are. Its cost can be higher than the least cost that the unknown capacity might allow.

Open:

- **Search scale.** An LP relaxation bound, dominance and a greedy floor prove random instances optimal up to
  16 routes within the default budget; from about 24 routes the answer is `resource_limited` with bounds
  (`benchmarks/search-results.md`). A stronger cost bound (an LP over cost) would be the next step.
- **Retry rates (INT-ROUTES)**: the latency projection has no probabilistic retry model; a retry multiplier
  would need its own declared model.
- **Time-varying dock throughput (SAM-LOGISTICS)**: a vertex capacity applies at one instant. A dock with a
  throughput per hour would need one vertex capacity per instant, or a rate model.

## Geometry and benchmarking

Decisions:

1. **Geometry distances are exact decimals**, and tied distances form one filtration level. Mechanical fields
   are validated and then ignored by the topology projection.
2. **Benchmark leakage** checks only the feature timestamps the observations declare.

## Mechanics

Decisions:

1. **"Largest overload" is absolute.** `sequential_largest_overload` removes the member with the largest
   `force − strength`, not the largest `force / strength`. Ties go to the smallest member ID. A ratio rule
   would change which member fails first when strengths differ.
2. **`resource_limited` in the exact engine comes from an equilibrium-solve budget.** The exact backend solves
   in one step, so it has no iteration count to exhaust; `budget.max_equilibrium_solves` caps the rounds. The
   network cascade can also stop on its solver's own iteration limit, which is tested through the public API.
3. **Floating-point threshold band.** A network member within `threshold_band_N` (default: the convergence
   threshold) of its strength is treated as exactly at it: under the strict rule it survives, under the
   inclusive rule it breaks.
4. **Pruning between cascade rounds** removes only members that equilibrium forces to zero force (dangling
   members, unloaded parts with no support); they are recorded apart from fractured members.
5. **Elastic experiment crowding law.** Crowding is a static load proportional to interpolated tracer mass,
   pointing away from the tracers' centre of mass, applied once. A density-following load (re-evaluated as the
   mesh moves) is a different experiment and is not implemented.
6. **Displayed modes** are counted as strict local maxima above 0.1 % of the peak on the display grid; other
   mode definitions would give other counts.

Open:

- **Cascades on large lattices after heavy breakage.** Once many bonds have broken, collective mechanisms
  (free nodes that can swing into line, pieces hanging by thin chains) leave near-zero-stiffness directions;
  Newton-CG then often stops at its iteration or line-search limit and the cascade ends `resource_limited`,
  without asserting further fracture. Pruning adds one or two rounds on the 10^5 lattice but does not reach a
  terminal state (`benchmarks/mechanics-results.md`). A multigrid preconditioner or a mechanism-aware step is
  open.
- **Duplicated vertices** separate only in reconstruction; the network solve keeps one position per node. A
  solve on the split mesh would let the two sides of a tear move apart physically.
- **`compare` for member reports** is not implemented.
- **Exact fracture with long denominators** grows with the number of members times the digits per member (the
  common denominators). 0.1.1 bounds it with digit budgets, and logistics with a flow work budget; past either the
  result is `resource_limited` (`docs/concepts/resource-use.md`). A solve that finishes inside them still costs
  more than linear time in the digits.

## Questions for the specification owner

- Should "largest overload" be absolute or relative to strength?
- Should a fallback route with zero spare capacity be `partial` (as the vectors say) or `infeasible`?
- Is the threshold-band convention for floating-point network forces the intended one?
- Should a logistics delivery be able to state a demand (a requested quantity) with supply that may stay where
  it is, so that `complete` means every order was filled? The specification's fixture has supply equal to
  demand, so it does not decide the case; 0.1 compares with the supply (decision 11).
- For logistics unknowns that cannot change the on-time total, should the reported plan be the one that works
  whatever the unknowns are (0.1, decision 12), or the least cost if the unknown capacity is available?
