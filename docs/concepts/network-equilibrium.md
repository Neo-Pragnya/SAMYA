# Network equilibrium and the network cascade

`samya.solve_equilibrium(model, scenario)` finds the static equilibrium of a pin-jointed network in one, two or
three dimensions. `samya.solve_fracture(model, NetworkScenario(...))` runs the rupture protocols on top of it.
Both take an explicit `samya.elastic-model/1` network or a generated `samya.lattice/1` specification.

In plain words: you describe a structure as joints (**nodes**) connected by bars, cables or springs
(**members**), say which joints are held fixed (**supports**) and which forces push or pull on the others
(**loads**). SAMYA finds where the free joints settle, the force in every member and how hard each support
pushes back. This page is for both the first-time user (the picture, the worked example and the field-by-field
reading) and the engineer who integrates the solver (the method, the convergence rule and the statuses). The
beginner walk-through is [solve a small truss](../mechanics/04-solve-a-truss.md).

## In one picture

![Three panels of the same two-bar truss: supports L at (0, 0) and R at (4, 0), a free joint T at (2, 1.5), two springy bars a and b, each 2.5 m long and 20,000 N/m. With 120 N straight down on T both bars push (compression) with -100.36 N and L and R push back with (+80.45, +60.00) and (-80.45, +60.00) N. With (90, -120) N, bar a carries -44.10 N and bar b -156.50 N; L pushes back (+35.37, +26.33) N and R (-125.37, +93.67) N. With 120 N straight up both bars pull (tension) with +99.65 N; L pushes back (-79.56, -60.00) N and R (+79.56, -60.00) N. Every solve converged in 3 Newton iterations.](../assets/figures/mech-two-bar-truss.svg)

<!-- explainer: mech/truss-loads -->

The words used below:

- A **network** is nodes and members in one, two or three dimensions (`dimension`).
- Each member has a **stiffness** `k` (N/m), a **rest length** `L` (m, its length with no force) and a **law**:
  `cable` (carries only tension: it pulls, and goes slack when pushed), `strut` (carries only compression) or
  `spring` (both).
- The **extension** is `e = d − L`, the current length `d` minus the rest length. The **signed force** is `k·e`
  on the engaged side of the law: positive is **tension** (the member pulls on its ends), negative is
  **compression** (it pushes).
- A **support** holds its node fixed in every axis. A **prescribed displacement** moves a node by a given amount
  and holds it there. Both are **constrained** nodes. The force a constrained node needs to stay put is its
  **reaction**.
- The **residual** at a free node is the force left over when the member forces and the load are added up. At
  equilibrium it is zero; a floating-point solve gets it below a **tolerance** you declare.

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

In words: the largest leftover force on any free node must be at most `absolute_N` plus `relative` times a
force you name as typical (`reference_force_N`). With `Tolerance(absolute_n=1e-9, relative=1e-9,
reference_force_n=100.0)` the threshold is `1e-9 + 1e-9 × 100 = 1.01e-07` N, the `tolerance.threshold_N` every
example on this page reports.

![The leftover force on joint T of the two-bar truss under 120 N straight down, on a log scale, for runs stopped after 1, 2 and 3 Newton iterations. It starts at 120 N, falls to 6.4e-01 N after 1 iteration and 1.9e-05 N after 2 (both above the 1.01e-07 N threshold, so resource_limited), and to 3.5e-12 N after 3, below the threshold: converged, with bar a at -100.36 N.](../assets/figures/mech-newton-convergence.svg)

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

## A worked example: the two-bar truss

Two springy bars run from the supports L (0, 0) and R (4, 0) up to the free joint T (2, 1.5). A load of 120 N
acts on T in three directions.

<!-- include: examples/mechanics/two_bar_truss.py -->
```python
"""Solve a two-bar truss under three loads and read the forces, the reactions and the energy.

Two springy bars, a and b, run from the supports L (0, 0) and R (4, 0) up to the joint T (2, 1.5); each is
2.5 m long and stretches 20,000 N per metre. A load of 120 N acts on T: straight down, down and to the right,
and straight up. Forces are floating-point numbers; they are printed to two decimals (the solver stops when
the leftover force on T is below the tolerance, about 1e-7 N here).

    python two_bar_truss.py
"""

import samya

truss = samya.ElasticModel(
    model_id="two-bar",
    topology=samya.Topology.NETWORK,
    dimension=2,
    nodes=(
        samya.Node("L", (0.0, 0.0)),
        samya.Node("R", (4.0, 0.0)),
        samya.Node("T", (2.0, 1.5)),
    ),
    supports=("L", "R"),
    members=(
        samya.Member(
            "a",
            stiffness=20000.0,
            law=samya.MemberLaw.SPRING,
            from_node="L",
            to_node="T",
            rest_length=2.5,
        ),
        samya.Member(
            "b",
            stiffness=20000.0,
            law=samya.MemberLaw.SPRING,
            from_node="R",
            to_node="T",
            rest_length=2.5,
        ),
    ),
)
tolerance = samya.Tolerance(absolute_n=1e-9, relative=1e-9, reference_force_n=100.0)

for name, force in (("down", (0.0, -120.0)), ("down-right", (90.0, -120.0)), ("up", (0.0, 120.0))):
    scenario = samya.NetworkScenario(name, tolerance, loads=(samya.NetworkLoad("T", force),))
    r = samya.solve_equilibrium(truss, scenario)
    print(f"load {name} {force} N: {r.status.value}")
    for i, member in enumerate(r.member_ids):
        print(
            f"  member {member}: {r.forces_N[i]:+8.2f} N  {r.states[i]:<11}"
            f" length {r.lengths_m[i]:.4f} m  energy {r.energies_J[i]:.4f} J"
        )
    for node in ("L", "R"):
        rx, ry = r.reaction(node)
        print(f"  support {node} pushes back ({rx:+.2f}, {ry:+.2f}) N")
    x, y = r.position("T")
    print(f"  joint T moved to ({x:.4f}, {y:.4f}) m")
    print(
        f"  total elastic energy {r.total_energy_J:.4f} J;"
        f" Newton iterations {r.diagnostics['newton_iterations']};"
        f" stop_reason {r.diagnostics['stop_reason']}"
    )
```

<!-- include: examples/mechanics/expected/two_bar_truss.txt -->
```text
load down (0.0, -120.0) N: converged
  member a:  -100.36 N  compression length 2.4950 m  energy 0.2518 J
  member b:  -100.36 N  compression length 2.4950 m  energy 0.2518 J
  support L pushes back (+80.45, +60.00) N
  support R pushes back (-80.45, +60.00) N
  joint T moved to (2.0000, 1.4916) m
  total elastic energy 0.5036 J; Newton iterations 3; stop_reason residual_within_tolerance
load down-right (90.0, -120.0) N: converged
  member a:   -44.10 N  compression length 2.4978 m  energy 0.0486 J
  member b:  -156.50 N  compression length 2.4922 m  energy 0.6123 J
  support L pushes back (+35.37, +26.33) N
  support R pushes back (-125.37, +93.67) N
  joint T moved to (2.0035, 1.4916) m
  total elastic energy 0.6609 J; Newton iterations 3; stop_reason residual_within_tolerance
load up (0.0, 120.0) N: converged
  member a:   +99.65 N  tension     length 2.5050 m  energy 0.2482 J
  member b:   +99.65 N  tension     length 2.5050 m  energy 0.2482 J
  support L pushes back (-79.56, -60.00) N
  support R pushes back (+79.56, -60.00) N
  joint T moved to (2.0000, 1.5083) m
  total elastic energy 0.4965 J; Newton iterations 3; stop_reason residual_within_tolerance
```

Reading the first load: both bars are in compression at −100.36 N and have shortened from 2.5 m to 2.4950 m;
T has dropped from 1.5 m to 1.4916 m. Each support pushes up with 60.00 N (together the 120 N of the load) and
inward with 80.45 N, because the bars lean. Pushing T sideways (the second load) puts most of the force into
b; pulling it up (the third) turns both bars into tension. The forces are printed to two decimals because they
are floating-point numbers: the solver stops once the leftover force on T is below 1.01e-07 N.

The same model and scenario from the command line, with the files in `examples/mechanics/`:

<!-- not-run: the full document is long; the walkthrough on the truss page shows this command's real output -->
```bash
samya equilibrium --model two-bar.json --scenario press-down.json --indent 2
```

It prints the `samya.equilibrium-result/1` document read below, with `status` `converged`, signed forces
`-100.35984529730868` for both bars and 3 Newton iterations.

### Reading the result field by field

The JSON document (Python: `EquilibriumResult`, `to_dict()` gives the JSON) of the 120 N downward case:

| JSON field | Python | Value in this run | What it means |
|---|---|---|---|
| `status` | `status` | `converged` | Read first; the table above says what each status means. |
| `nodes.id`, `nodes.constrained` | `node_ids`, `constrained` | `L`, `R`, `T`; `true`, `true`, `false` | The node columns, in sorted ID order. |
| `nodes.position_m`, `nodes.displacement_m` | `positions_m`, `displacements_m`, `position(id)` | T at `[2.0, 1.4916…]`, moved `[0.0, -0.00837…]` | Where each node settled and how far it moved. |
| `nodes.reaction_N` | `reactions_N`, `reaction(id)` | L `[80.449…, 60.000…]`, R `[-80.449…, 60.000…]`, T `null` | What each constrained node needs to stay put; `null` at a free node. |
| `nodes.residual_N` | `residuals_N` | T `[0.0, 3.5385e-12]`, supports `null` | The leftover force at each free node. |
| `members.id`, `members.law` | `member_ids`, `laws` | `a`, `b`; `spring` | The member columns. |
| `members.length_m`, `members.extension_m` | `lengths_m`, `extensions_m` | `2.49498…`, `-0.00501…` | Current length and `length − rest length`. |
| `members.signed_force_N` | `forces_N`, `force(id)` | `-100.3598…` | Tension positive, compression negative. |
| `members.state` | `states` | `compression` | A word for the member's state: `taut` or `slack` for a cable, `compressed` or `inactive` for a strut, `tension`, `compression` or `neutral` for a spring. |
| `members.energy_J`, `total_energy_J` | `energies_J`, `total_energy_J` | `0.25180…` each, `0.50360…` | Elastic energy stored, per member and in total. |
| `potential_energy_J` | `potential_energy_J` | `-0.50179…` | Elastic energy minus the work of the loads: the `Π` that Newton minimises. |
| `free_residual_inf_N` | `free_residual_inf_N` | `3.5385e-12` | The largest leftover force on any free node; compare it with `tolerance.threshold_N`. |
| `reaction_sum_N`, `external_sum_N` | same names | `[0.0, 120.000…]`, `[0.0, -120.0]` | They cancel: the supports carry the whole load. |
| `active_set` | `active_set` | `a`, `b` | Members whose law is engaged: a cable or strut whose working force exceeds the convergence threshold, and every spring. |
| `tolerance` | in `to_dict()` | `threshold_N` `1.01e-07` and the rule as text | The convergence rule you declared, evaluated. |
| `diagnostics` | `diagnostics` | `newton_iterations` 3, `linear_iterations` 3, `stop_reason` `residual_within_tolerance` | Also `line_search_halvings`, `max_displacement_m`, `divergence_limit_m`, `regularization`, and the lists `mechanism_nodes`, `floating_parts`, `unsupported_loaded_nodes`, `unbounded_nodes`. |
| `input_sha256`, `result_sha256` | same names | | Digests. The JSON also has `model_sha256`, `scenario_sha256`, `arithmetic` (`binary64`), `assumptions`, `solver` and `units`. |

### Each status from one small change

<!-- include: examples/mechanics/truss_statuses.py -->
```python
"""The four statuses an equilibrium solve can return, each from a small change to the two-bar truss.

converged:        the truss as built, 120 N pressing down on the joint T.
underdetermined:  R is no longer a support, so bar b can swing about T for free (a mechanism).
no_load_path:     no supports at all: the load has nothing to push against.
resource_limited: the same good truss, but Newton's method may take only one iteration.

    python truss_statuses.py
"""

import samya


def two_bar(supports: tuple[str, ...]) -> samya.ElasticModel:
    return samya.ElasticModel(
        model_id="two-bar",
        topology=samya.Topology.NETWORK,
        dimension=2,
        nodes=(
            samya.Node("L", (0.0, 0.0)),
            samya.Node("R", (4.0, 0.0)),
            samya.Node("T", (2.0, 1.5)),
        ),
        supports=supports,
        members=(
            samya.Member(
                "a",
                stiffness=20000.0,
                law=samya.MemberLaw.SPRING,
                from_node="L",
                to_node="T",
                rest_length=2.5,
            ),
            samya.Member(
                "b",
                stiffness=20000.0,
                law=samya.MemberLaw.SPRING,
                from_node="R",
                to_node="T",
                rest_length=2.5,
            ),
        ),
    )


tolerance = samya.Tolerance(absolute_n=1e-9, relative=1e-9, reference_force_n=100.0)
press = (samya.NetworkLoad("T", (0.0, -120.0)),)
cases = (
    ("as built", two_bar(("L", "R")), samya.SolverSettings()),
    ("R not a support", two_bar(("L",)), samya.SolverSettings()),
    ("no supports", two_bar(()), samya.SolverSettings()),
    ("one Newton iteration", two_bar(("L", "R")), samya.SolverSettings(max_iterations=1)),
)

for label, model, settings in cases:
    scenario = samya.NetworkScenario("press-down", tolerance, loads=press, solver=settings)
    r = samya.solve_equilibrium(model, scenario)
    d = r.diagnostics
    print(f"{label}: {r.status.value}")
    print(f"  stop_reason:              {d['stop_reason']}")
    print(f"  mechanism_nodes:          {d['mechanism_nodes']}")
    print(f"  floating_parts:           {d['floating_parts']}")
    print(f"  unsupported_loaded_nodes: {d['unsupported_loaded_nodes']}")
    print(f"  newton_iterations:        {d['newton_iterations']}")
    print(
        f"  leftover force on free nodes: {r.free_residual_inf_N:.1e} N"
        f" (threshold {r.to_dict()['tolerance']['threshold_N']:.2e} N)"
    )
```

<!-- include: examples/mechanics/expected/truss_statuses.txt -->
```text
as built: converged
  stop_reason:              residual_within_tolerance
  mechanism_nodes:          []
  floating_parts:           []
  unsupported_loaded_nodes: []
  newton_iterations:        3
  leftover force on free nodes: 3.5e-12 N (threshold 1.01e-07 N)
R not a support: underdetermined
  stop_reason:              residual_within_tolerance_with_zero_stiffness_modes
  mechanism_nodes:          ['R']
  floating_parts:           []
  unsupported_loaded_nodes: []
  newton_iterations:        22
  leftover force on free nodes: 3.7e-08 N (threshold 1.01e-07 N)
no supports: no_load_path
  stop_reason:              load_on_unsupported_part
  mechanism_nodes:          []
  floating_parts:           [['L', 'R', 'T']]
  unsupported_loaded_nodes: ['T']
  newton_iterations:        0
  leftover force on free nodes: 1.2e+02 N (threshold 1.01e-07 N)
one Newton iteration: resource_limited
  stop_reason:              iteration_budget_exhausted
  mechanism_nodes:          []
  floating_parts:           []
  unsupported_loaded_nodes: []
  newton_iterations:        1
  leftover force on free nodes: 6.4e-01 N (threshold 1.01e-07 N)
```

| Status | What it asks you to do |
|---|---|
| `converged` | Use the forces and reactions. |
| `underdetermined` | Find what is free to move: `mechanism_nodes` (here `R`, which can swing about T at no cost) or `floating_parts` (an unloaded part with no support). Add a support or a member, or accept that those nodes have no unique position. |
| `no_load_path` | Something loaded is not held: `unsupported_loaded_nodes` and `floating_parts` name it. Add a support. |
| `resource_limited` | The budget ran out (`stop_reason` `iteration_budget_exhausted` here) or the line search stalled. Raise `SolverSettings(max_iterations=…)`, or read the partial state as unfinished. The leftover force tells you how far it got. |

## Common mistakes

- **A tolerance of zero.** `Tolerance(0, 0, …)` is refused with `validation.domain` at `/scenario/tolerance`:
  the right-hand side of the rule must be positive.
- **A member without `rest_length`.** Network members need one (`validation.field`); a member that should start
  unstressed has a rest length equal to the distance between its nodes.
- **A cable expected to push.** A cable pressed into compression goes slack and carries nothing; two cables
  pressed down from above can end `resource_limited` with `line_search_stalled`
  ([limits](../mechanics/09-limits.md) shows the run). Use springs or struts for members that must push.
- **Comparing digests across machines.** Network results are floating point: the same on one platform and any
  thread count, not bit-identical across CPU architectures. Compare numbers with a tolerance.
- **Giving `solve_equilibrium` a parallel model.** It needs a network model or a `Lattice`; a parallel bundle
  goes to the [exact fracture engine](exact-fracture.md).

## Where this applies

Any pin-jointed structure where you want forces and reactions under a load: trusses and frames reduced to bars,
cable nets, tension structures, spring lattices that model a material, mesh deformations in data analysis
([elastic experiment](../guides/elastic-experiment.md)). The solver also sits under every round of the
[network fracture cascade](network-fracture.md).

## The network cascade

The [network fracture page](network-fracture.md) explains the cascade in depth, with a worked example and
every field of its result. The reference summary:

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

## What you learned

- A network is nodes, members (cable, strut, spring) and supports; the solver finds positions, signed forces
  and reactions.
- Convergence is the largest leftover force on a free node at most `absolute_N + relative · reference_force_N`.
- `converged`, `underdetermined`, `no_load_path` and `resource_limited` each name what happened, with the nodes
  or the budget concerned in `diagnostics`.
- Results are columns: read `nodes.*[i]` and `members.*[j]` together.

## Next

- [Network fracture](network-fracture.md): break members and follow the load.
- [ADR 0002](../adr/0002-network-solver.md): why Newton with incomplete-Cholesky conjugate gradients.
