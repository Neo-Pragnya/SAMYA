# Open questions and assumptions

Each item is a decision 0.1 makes where the specification leaves room, or a gap that is known.

## Capacity and allocation

In plain words: when a route is lost, SAMYA decides how much demand fits on the approved fallback routes. The
specification leaves some choices open: what to call "no room at all", how to order routes, what to do when
the search runs long or a measurement is missing. These are the choices 0.1 made, then the gaps still open.

Decisions:

1. **Zero spare capacity gives `partial`, not `infeasible`.** The golden vectors fix this (confirmed on
   2026-12-14, see [Decided](#decided-on-2026-12-14)). `infeasible` and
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
11. **Logistics accounting is against the supply** (confirmed on 2026-12-14). The goods in `supply` are the goods that need to arrive:
    `on_time + unmet_by_cutoff = supply`, and `complete` means every unit of supply arrived on time, as in the
    specification's fixture (30 pallets needing a route: 20 on time, 10 unmet). A delivery's `quantity` caps
    what that delivery accepts; it is not a separate demand. Supply that no delivery can accept is unmet, so an
    order that is filled while stock stays in a warehouse is `partial` (`deliveries[].on_time` shows the order
    was filled, and `limiting` lists the cap as `delivery_quantity`).
12. **Logistics unknowns that cannot change the on-time total** (confirmed on 2026-12-14) give a known result whose plan, `cost.total` and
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

In plain words: two analysis tools sit beside the solvers. Component counts tell how many pieces a set of
points forms at each distance; the benchmark protocol compares a new method with a simple one on fixed cases.
These are the two choices made where the specification left room.

Decisions:

1. **Geometry distances are exact decimals**, and tied distances form one filtration level. Mechanical fields
   are validated and then ignored by the topology projection.
2. **Benchmark leakage** checks only the feature timestamps the observations declare.
3. **Benchmark win rate is on the compared units** (confirmed on 2026-12-14). `win_rate` is `wins / compared` (9 wins and one abstention
   out of 10 is `1/1`), and `min_win_fraction` uses it; coverage is `compared / population`. The rate over the
   population is `counts.wins / counts.population`. Under `abstain` with no declared `min_coverage`, a missing
   or abstained unit fails an implied `min_coverage` of 1/1 (since 0.1.1), so an abstention cannot turn the
   verdict to `adopt` by itself.

## Mechanics

In plain words: the mechanics solvers break members of a bundle or a network and follow the load. Where the
specification does not say exactly which member breaks first, how close to its strength counts as "at" it, or
how the elastic experiment pushes on its lattice, 0.1 made the choices below. The open items are what still
does not work well, mostly cascades on very large lattices after heavy breakage.

Decisions:

1. **"Largest overload" is absolute** (confirmed on 2026-12-14). `sequential_largest_overload` removes the member with the largest
   `force − strength`, not the largest `force / strength`. Ties go to the smallest member ID. A ratio rule
   would change which member fails first when strengths differ.
2. **`resource_limited` in the exact engine comes from an equilibrium-solve budget.** The exact backend solves
   in one step, so it has no iteration count to exhaust; `budget.max_equilibrium_solves` caps the rounds. The
   network cascade can also stop on its solver's own iteration limit, which is tested through the public API.
3. **Floating-point threshold band** (confirmed on 2026-12-14). A network member within `threshold_band_N` (default: the convergence
   threshold) of its strength is treated as exactly at it: under the strict rule it survives, under the
   inclusive rule it breaks.
4. **Pruning between cascade rounds** removes only members that equilibrium forces to zero force (dangling
   members, unloaded parts with no support); they are recorded apart from fractured members.
5. **Elastic experiment crowding law.** Crowding is a static load proportional to interpolated tracer mass,
   pointing away from the tracers' centre of mass, applied once. A density-following load (re-evaluated as the
   mesh moves) is a different experiment and is not implemented.
6. **Displayed modes** are counted as strict local maxima above 0.1 % of the peak on the display grid; other
   mode definitions would give other counts.
7. **Floating-point sums are not exact.** An elastic run's `mass.assigned` and `mass.retained` can read
   `0.9999999999999897` for 400 samples of mass 1/400; they equal 1 only up to rounding. `recovery.excluded_mass`
   is `0.0` when nothing is excluded (it was `-0.0` before 0.1.1). Other float fields can still be `-0.0` where
   the arithmetic gives it (the reaction at an unloaded support); it equals 0. The canonical writer keeps the
   sign: normalising it there would change the seal of every saved run that holds a `-0.0`, so 0.1 does not.
8. **`active_set` lists members whose law is engaged:** a cable in tension or a strut in compression beyond the
   threshold band, and every spring, even one that carries no force (a spring resists both ways). The
   unloaded two-bar spring truss has `active_set` `["a", "b"]`; with cables or struts it is empty.
9. **The two engines report differently.** `NetworkFractureResult.state` is a `str` (`"equilibrium"`), while
   `FractureResult.state` is the `FractureState` enum (a `StrEnum`, so it compares equal to the same text).
   The network `unmet_load_N` is the signed load vector left unbalanced (`[0.0, -115.0]`); the exact engine's
   `unmet_N` is a nonnegative amount.
10. **A network round can be `underdetermined` while the cascade ends in `equilibrium`.** When pruning leaves a
    joint with no members, that round's solve reports the floating joint as `underdetermined`; the cascade
    counts the round as established, so the final `state` is `equilibrium`.
11. **`ElasticExperiment` has no `from_dict`.** `run_elastic_experiment` accepts the manifest as a plain dict,
    so a saved manifest can be run without it.

Open:

- **Cables pressed against their supports.** Two cables from two supports with a load pushing their joint
  down and away (the two-bar truss with cable laws and a `(0, −120)` N load) end `resource_limited` with
  `line_search_stalled` (residual 1.2e+02 N), although a hanging equilibrium below the supports exists. The
  solver does not find it from the given start position; a load continuation or a different start is open.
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

## Decided on 2026-12-14

In plain words: seven of the choices above had been put back to the owner of the specification, because a
different answer would change results. The owner asked for sensible decisions to be taken. Each decision below
confirms what 0.1 already does, so no result and no seal changes because of them.

1. **"Largest overload" is absolute: `force − strength`.** Every sequential cascade computed so far follows it,
   and a ratio rule would change which member fails first when strengths differ.
2. **A fallback route with zero spare capacity is `partial`.** The golden vectors fix it (C09: capacity 4, used 9,
   `partial` with 0 recovered), and allocating nothing is always feasible because every constraint is an upper
   bound.
3. **The threshold band for floating-point network forces stays.** A member within `threshold_band_N` of its
   strength counts as exactly at it, so rounding noise cannot decide whether such a member breaks, and the strict
   and inclusive rules keep their meaning.
4. **A digest is taken over the document as written.** A digest names the document, not its meaning: two
   documents that differ only in a written-out default have different digests and equal results. Filling
   defaults in before hashing would change the digest and seal of every document already saved. A caller who
   wants one digest per meaning writes the defaults out before hashing;
   [`examples/mechanics/digests_as_written.py`](../examples/mechanics/digests_as_written.py) does it for the
   smallest load scenario:

<!-- include: examples/mechanics/expected/digests_as_written.txt lines=10-17 -->
```text
smallest load scenario, as written
  digest: e6ca568c17786d18226e909f1bf6e4c2ac0a710a9b2fc685b69c2870beefcd8e
the same with "protocol": "batch" written out
  digest: a7cd6592a4949e2865daf3bbb382aef28a5941def439fb420fb14598269381d9
both written out with their defaults
  digest: 8ceaaa33e06aa17ef69e261de0b6af84c2130f4d6130c4f7f0e394e0cc8cd3d8
  digest: 8ceaaa33e06aa17ef69e261de0b6af84c2130f4d6130c4f7f0e394e0cc8cd3d8
  same input_sha256 when solved: True
```

5. **`win_rate` stays on the compared units.** `min_win_fraction` is defined on it, so another denominator
   would change verdicts. The rate over the population is `counts.wins / counts.population`; the
   [benchmark protocol](concepts/benchmark-protocol.md#rates-over-the-population) shows both, so a report can
   publish the population figures the specification asks for.
6. **Logistics accounting stays against the supply.** The specification's fixture has supply equal to demand and
   does not ask for more. A delivery that states a demand of its own would be a new schema version; it is
   listed under [future work](#future-work-for-the-next-schema-major), not as an open question.
7. **For logistics unknowns that cannot change the on-time total, the reported plan stays the one that works
   whatever the unknowns are.** A plan that relies on capacity nobody has measured could fail when it is carried
   out; its cost can be higher than the least cost the unknown capacity might allow (decision 12 above).

## Future work for the next schema major

These change schemas, seals or the Python API, so they wait for the next major version. They are not open
questions.

- **A delivery with a demand of its own** (`samya.shipment-scenario/2`): a requested quantity per delivery, with
  supply that may stay where it is, so that `complete` can mean every order was filled.
- **One spelling for unit suffixes.** The wire format writes every unit as its SI symbol (`reaction_N`,
  `total_energy_J`), and so do most Python names, but the exact-engine and member-check classes spell force and
  energy in lower case (`reaction_n`, `total_energy_j`). The
  [Python API reference](reference/python-api.md#field-names) lists every such name and the name it would
  take.
