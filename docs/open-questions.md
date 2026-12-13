# Open questions and assumptions (0.1.0)

Each item is a decision 0.1 makes where the specification leaves room, or a gap that is known.

## Assumptions

1. **"Largest overload" is absolute.** `sequential_largest_overload` removes the member with the largest
   `force − strength`, not the largest `force / strength`. Ties go to the smallest member ID. A ratio rule
   would change which member fails first when strengths differ.
2. **Conformance profile is stricter than the reference oracle** on inputs where the oracle crashes or
   gives non-exact answers:
   - an omitted route `capacity` or `used` is read as unknown (the oracle raises `KeyError`);
   - JSON floats for stiffness or strength are refused (the oracle silently computes in floats);
   - whitespace inside decimal text is refused;
   - integers above 2^64 − 1 are refused in counts;
   - IDs must be strings.
   None of these appear in the specification's vectors; the differential tests in `tests/test_oracle.py`
   generate only inputs the oracle handles.
3. **`resource_limited` comes from an equilibrium-solve budget.** The exact backend solves in one step, so it
   has no iteration count to exhaust. `budget.max_equilibrium_solves` caps the rounds instead. Exhaustion of an
   iterative backend is tested only in Rust, with a stub backend.
4. **Zero spare capacity gives `partial`, not `infeasible`.** The vectors fix this. The `infeasible` and
   `underdetermined` statuses named in the specification's outline are not produced in 0.1.
5. **One fallback route.** `fallback_routes` must hold exactly one route; more is `unsupported.feature`.

## Not in 0.1

- `solve_equilibrium`: finding the equilibrium configuration of a network. `evaluate_members` checks a
  configuration you supply.
- An iterative equilibrium backend (the trait and diagnostics are in place).
- `compare` for member reports.
- The `website/` docs site (a later stage).

## Questions for the specification owner

- Should "largest overload" be absolute or relative to strength?
- Should a fallback route with zero spare capacity be `partial` (as the vectors say) or `infeasible`?
- Is multi-route reallocation (splitting demand across several fallbacks) wanted, and with what priority rule?

<!-- discrete (Stage B) -->
## Discrete solvers (Stage B): decisions and open questions

Decisions made in Stage B:

1. **Several fallback routes are supported** (this supersedes item 5 above). With one fallback and no Stage B
   feature, the Stage A single-route path runs unchanged, and its results are byte-identical. The Stage A test
   that expected `unsupported.feature` for two fallbacks now expects the multi-route answer.
2. **Objective**: maximize completed units, then minimize cost, then fill routes in the declared
   `fallback_routes` order. Equal value per unit; no tenant priorities.
3. **`infeasible` and `underdetermined` are not produced.** Allocating nothing is always feasible, because every
   constraint is an upper bound. The tie rules make the optimum unique.
4. **Exhausted search gives `resource_limited`** with the incumbent and `bounds`, and never a claimed optimum.
   The default budget is 1,000,000 nodes.
5. **Slots are not a rate.** A concurrency resource needs `occupancy_s` per use: an absent occupancy is
   `validation.units`, and a `null` occupancy is unknown.
6. **Unknown inputs are bounded by two solves** (all unknowns at 0, then unlimited). Missing measurements are
   decided before bounds, as on the single-route path: the answer is known only when the pessimistic solve
   meets the whole demand (the unknowns are then listed in `unresolved_inputs`); otherwise it is `unknown`.
7. **Latency guarantee**: only declared `upper_bound` components count. Their sum is compared inclusively with
   `deadline_ms`. A mean or a distribution never qualifies.
8. **Logistics deadlines are inclusive at whole seconds, in UTC.** Ties after volume and cost are broken by
   `tie_order` (default: sorted arc IDs).
9. **Geometry distances are exact decimals**, and tied distances form one filtration level. Mechanical fields
   are validated and then ignored by the topology projection.
10. **Benchmark leakage** checks only the feature timestamps the observations declare.

Open questions:

- **Zero spare with an unknown shared headroom** (decided). Both paths return `unknown` and name the headroom:
  a missing measurement is reported before any bound, on the multi-route path as on the single-route path.
  The golden vectors are unchanged.
- **Search scale** (improved). An LP relaxation bound, dominance and a greedy floor now prove random
  instances optimal up to 16 routes within the default budget; from about 24 routes the answer is
  `resource_limited` with bounds. A stronger cost bound (an LP over cost) would be the next step.
- **Retry rates (INT-ROUTES)**: the latency projection has no probabilistic retry model; a retry multiplier
  would need its own declared model.
- **Time-varying dock throughput (SAM-LOGISTICS)**: a vertex capacity applies at one instant. A dock with a
  throughput per hour would need one vertex capacity per instant, or a rate model.
- **`sha2` versions**: Stage B uses `sha2` 0.11 (hardware SHA) beside the workspace's existing `sha2`.
  Unify on one version at merge.

<!-- --- mechanics (Stage B) --- -->
## Stage B mechanics: assumptions and open points

- `solve_equilibrium` and the network cascade now exist (the two "not yet" items above are done for networks).
- **Cascades on large lattices after heavy breakage.** Once many bonds have broken, dangling members and hinges
  leave near-zero-stiffness directions; Newton-CG then often stops at its iteration or line-search limit and the
  cascade ends `resource_limited` (honestly, without asserting further fracture). Dangling members and
  unloaded unsupported parts are now pruned between rounds; that adds one or two rounds on the 10^5 lattice
  but does not reach a terminal state (`benchmarks/mechanics-results.md`). Collective mechanisms remain; a
  multigrid preconditioner or a mechanism-aware step is open.
- **Floating-point threshold band.** A network member within `threshold_band_N` (default: the convergence
  threshold) of its strength is treated as exactly at it. Is that the intended convention?
- **Elastic experiment crowding law.** Crowding is a static load proportional to interpolated tracer mass, pointing
  away from the tracers' centre of mass, applied once. A density-following load (re-evaluated as the mesh moves)
  is a different experiment and is not implemented.
- **Duplicated vertices** separate only in reconstruction; the network solve keeps one position per node. A solve
  on the split mesh would let the two sides of a tear move apart physically.
- **Displayed modes** are counted as strict local maxima above 0.1 % of the peak on the display grid; other mode
  definitions would give other counts.
