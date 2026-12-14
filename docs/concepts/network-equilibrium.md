# Network equilibrium and the network cascade

`samya.solve_equilibrium(model, scenario)` finds the static equilibrium of a pin-jointed network in one, two or
three dimensions. `samya.solve_fracture(model, NetworkScenario(...))` runs the rupture protocols on top of it.
Both take an explicit `samya.elastic-model/1` network or a generated `samya.lattice/1` specification.

## What is solved

Free node positions minimise the potential energy

    Π(x) = Σ_m U_m(d_m(x)) − Σ_free f · (x − x0)

with `U = ½·k·e²` on the engaged side of each law (cable: `e > 0`, strut: `e < 0`, spring: always) and
`e = d − L` the member extension. The gradient of `Π` is minus the free residual, so a minimiser is an
equilibrium. Supports and prescribed displacements hold their nodes in every axis; their residual is returned as
the support reaction. Large displacements are allowed (the geometry is updated); strains are assumed small.

## The convergence rule

    ‖r_free‖∞ ≤ absolute_N + relative · reference_force_N

The right-hand side must be positive: a floating-point solve never reaches an exact zero.

## Method

Newton's method on `Π`. Each step solves `(K + μD) Δ = r` where `K` is the tangent stiffness
(`k_t·u uᵀ + (T/d)(I − u uᵀ)` per member, assembled once per active member set into a block-sparse pattern
over free nodes), `D` the mean diagonal and `μ = 1e-10`. The linear solve is conjugate gradients preconditioned
by a zero-fill incomplete Cholesky factor of `K + μD`, stopped by an inexact-Newton forcing term or on negative
curvature. If a pivot is not positive the factor is retried with a raised diagonal, and block Jacobi is the last
fallback. A backtracking search on `Π` accepts the step; if none lowers the energy enough, the step with the
smallest residual is kept when it improves on the current one. Once the decrease the Armijo test asks for is
below the rounding error of `Π` (64 machine epsilons of its terms' magnitudes), comparing energies is decided by
rounding, so the step is judged by the free residual instead: the largest trial step that lowers it is taken.
Without this, a tolerance near the floating-point floor stalled trivial solves just above it.

Why this solver (see `docs/adr/0002-network-solver.md`): Newton converges in a handful of iterations whatever
the lattice size, the energy gives the line search a merit function that cannot be fooled by slack cables, and
incomplete-Cholesky CG keeps memory linear in the number of members. On generated lattices the incomplete
Cholesky factor cut CG iterations about five-fold against block Jacobi.

Reductions are summed in fixed chunks, in order, so a result is the same on every run and thread count.

## Statuses

| Status | When | What you get |
|---|---|---|
| `converged` | the rule holds, no zero-stiffness mode was found, and every reported number is finite | the equilibrium |
| `underdetermined` | a part has no support but no load either, or a node can move freely at no cost (a mechanism) | the state reached, with the floating parts or mechanism nodes listed |
| `no_load_path` | a loaded part has no support, or the load drives a node beyond any bounded configuration | the parts or nodes concerned |
| `resource_limited` | the Newton or line-search budget ran out first, or the numbers left the binary64 range (`diagnostics.stop_reason` is then `non_finite_values`; such values are written as `null`) | the partial state and its residuals; never a new fracture |

## Result (`samya.equilibrium-result/1`)

Node and member data are columns: `nodes.id[i]` goes with `nodes.reaction_N[i]`, and `members.id[j]` with
`members.signed_force_N[j]` (tension positive). Also reported: energy per member, total elastic and potential
energy, the free residual's max norm, the sums of reactions and external loads, the active set (members whose
law is engaged: a cable in tension or a strut in compression beyond the threshold band, and every spring, which
resists both ways even when it carries no force), the tolerance and solver diagnostics.

## The network cascade

Each round solves equilibrium of the present members (warm-started from the previous round), compares every
member's working force with its strength and removes members by the protocol: batch removes every overloaded
member, sequential removes the largest overload (smallest ID on ties). The working force is `T` for cables,
`−T` for struts and `|T|` for springs. Because forces are floating-point, a member within `threshold_band_N`
(default: the convergence threshold) of its strength counts as exactly at it: under the strict rule it survives,
under the inclusive rule it breaks. The cascade stops at equilibrium, at no load path, or at
`resource_limited` (budget or solver limit), in which case the unconverged state's overloads are not asserted
(SAM-CASCADE-AC04). Parallel members written as a one-dimensional network reproduce the exact engine's batches
on F01–F06; the exact engine stays the default for parallel models.

### Pruning between rounds

After a round's removals, members that can no longer carry any force are taken out before the next solve, so
it does not carry their zero-stiffness modes:

- `unsupported_part`: every member of a connected part that has no constrained node and no load on any node.
- `dangling`: a member whose end node is unconstrained, unloaded and joined by no other present member.
  Equilibrium at that node forces the member's axial force to zero for every member law and dimension.
  Removing it can leave another dangling member, which is peeled in turn. Only parts that hold a constrained
  node are peeled.

A loaded part with no constrained node is not pruned: the next solve reports it as `no_load_path`. Pruning
does not run before the first round. Pruned members are not fractured: they do not appear in `removed` or
`removed_batches`, and they are not listed in `surviving`. Each round that pruned anything carries a `pruned`
list of `{"id", "reason"}` objects in pruning order; rounds that pruned nothing have no `pruned` key, so
documents of cascades that never prune are unchanged. Nodes left with no members keep no unique position,
so later solves report `underdetermined`, as before.

Pruning does not remove collective mechanisms (for example a free node held by two members that can swing
into line). On generated lattices that tear apart, these, not dangling members, are what exhaust the Newton
budget; see `benchmarks/mechanics-results.md`.

## Scale

Members are stored as struct-of-arrays; the tangent is block-sparse; a `samya.lattice/1` specification is
expanded in the core so a million-member network never passes through JSON on the way in. See
`benchmarks/mechanics-results.md` for timings at 10^3–10^6 members.
