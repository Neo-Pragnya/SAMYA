# 4. Solve a small truss and read forces and energy

This page solves the two-bar truss built on [page 3](03-bundle-to-network.md) under three loads, and reads every
field of the result: where the joint moved, what each bar carries, what the supports push back with, and how
much energy is stored. Then it changes one thing at a time to make each of the four statuses happen, so you know
what each one looks like and what it asks you to do.

You need [page 3](03-bundle-to-network.md) and about fifteen minutes. The files are in
[`examples/mechanics/`](../../examples/mechanics/).

## In one picture

![The two-bar truss under three real loads. Supports L at (0, 0) and R at (4, 0), joint T at (2, 1.5), bars a and b each 2.5 m long at 20,000 N/m. With 120 N straight down both bars push with -100.36 N (compression) and each support pushes back with 60.00 N upward. With 120 N down and to the right, bar a carries -44.10 N and bar b -156.50 N. With 120 N straight up both bars pull with +99.65 N (tension). Every panel ends with the status converged.](../assets/figures/mech-two-bar-truss.svg)

Two bars lean together like the sides of a roof. Their feet stand on the supports `L` and `R`; their tops meet
at the joint `T`. A load of 120 N acts on `T` in three directions:

- **Straight down**: both bars are squeezed and push back with 100.36 N each. Their state is **compression**,
  written with a minus sign. Each support pushes up with 60.00 N, half the load each.
- **Down and to the right** (90 N right, 120 N down): the right-hand bar `b` takes most of it, -156.50 N, and
  `a` only -44.10 N.
- **Straight up**: both bars are stretched and pull with +99.65 N each: **tension**, written with a plus sign.

Step through the three cases yourself. Each step shows one part of a real result: the load, then the bar forces,
then the reactions and the status.

<!-- explainer: mech/truss-loads -->

## Solve it from the command line

![A terminal walkthrough in examples/mechanics. samya equilibrium --model two-bar.json --scenario press-down.json --indent 2 prints newton_iterations 3, stop_reason residual_within_tolerance, both member states compression and status converged. python two_bar_truss.py prints the down case: members a and b at -100.36 N in compression, length 2.4950 m, energy 0.2518 J, support L pushing back (+80.45, +60.00) N and R (-80.45, +60.00) N, then the up case with a at +99.65 N in tension. Last, samya equilibrium with zero-tolerance.json exits with status 2 and the error validation.domain at /scenario/tolerance.](../assets/flows/mech-network-solve.svg)

`samya equilibrium --model two-bar.json --scenario press-down.json` reads the two files from
[page 3](03-bundle-to-network.md) and prints a `samya.equilibrium-result/1` document. The last command in the
walkthrough shows that a tolerance of zero is refused before any solving, with exit status 2.

## Solve it in Python

[`examples/mechanics/two_bar_truss.py`](../../examples/mechanics/two_bar_truss.py) solves all three loads:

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

`samya.solve_equilibrium(truss, scenario)` returns an `EquilibriumResult`. Node data and member data come as
**columns**: `r.member_ids[i]` goes with `r.forces_N[i]`, `r.states[i]` and so on. `r.reaction(id)`,
`r.position(id)` and `r.force(id)` look one node or member up by its ID.

It prints:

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

Read the first case line by line:

| Printed | Field | What it means |
|---|---|---|
| `converged` | `r.status` | Every free node is in balance within the tolerance. Read this first: the numbers below are an answer only when it says `converged`. |
| `member a: -100.36 N` | `r.forces_N` | Bar `a` pushes with 100.36 N. Minus means compression. |
| `compression` | `r.states` | The same fact in words. A spring is `tension`, `compression` or `neutral`; cables are `taut` or `slack`; struts are `compressed` or `inactive`. |
| `length 2.4950 m` | `r.lengths_m` | The bar is now 2.4950 m long, about 5 mm shorter than its rest length of 2.5 m. |
| `energy 0.2518 J` | `r.energies_J` | The energy stored in the squeezed bar, in joules: ½ × stiffness × (change in length)². |
| `support L pushes back (+80.45, +60.00) N` | `r.reaction("L")` | What the support must push with to hold `L` still: 80.45 N to the right and 60.00 N up. |
| `support R pushes back (-80.45, +60.00) N` | `r.reaction("R")` | The mirror image: 80.45 N to the left, 60.00 N up. The two upward pushes add up to the 120 N load. |
| `joint T moved to (2.0000, 1.4916) m` | `r.position("T")` | `T` sank by about 8 mm and stayed centred. |
| `total elastic energy 0.5036 J` | `r.total_energy_J` | The energy in both bars together. |
| `Newton iterations 3` | `r.diagnostics["newton_iterations"]` | How many correction steps the solver took ([below](#how-the-solver-gets-there)). |
| `stop_reason residual_within_tolerance` | `r.diagnostics["stop_reason"]` | Why it stopped: the leftover force fell below the tolerance. |

The horizontal reactions, ±80.45 N, are the bars pushing the supports apart. In a real roof that outward push
is what a tie beam between the feet resists.

## Why 100.36 N and not 100 N

Draw the truss before the load: each bar rises 1.5 m over its 2.5 m length, so it leans at a slope where 1.5 /
2.5 = 0.6 of its force is vertical. To hold 60 N each (half of 120), a bar needs 60 / 0.6 = 100 N. That is the
textbook answer, which assumes the truss does not move.

SAMYA does not assume that. It lets `T` move until the forces balance in the **new** position, and the result
says where that is: `T` at height 1.4916 m and each bar 2.4950 m long. The bars are now slightly flatter: 1.4916
/ 2.4950 ≈ 0.5978 of their force is vertical, so each needs 60 / 0.5978 ≈ 100.36 N. Under the upward load the
bars are stretched and stand slightly steeper, so each needs less: +99.65 N. Updating the geometry like this
is what the concept page means by "large displacements are allowed"
([network equilibrium](../concepts/network-equilibrium.md#what-is-solved)). The difference is small here
because the bars are stiff; with soft members or a shallow truss it can be large.

## Every field of the result

These are the values of the straight-down case, read from `r` (forces and lengths to four decimals; the full
values carry more digits). The column on the right gives the key in the JSON document that `samya equilibrium`
prints and `r.to_dict()` returns.

**Nodes** (one entry per node, in the order `L`, `R`, `T`):

| Attribute | Value (down) | JSON key | Meaning |
|---|---|---|---|
| `node_ids` | `('L', 'R', 'T')` | `nodes.id` | The order of every node column. |
| `constrained` | `(True, True, False)` | `nodes.constrained` | Supports and prescribed nodes are `True`. |
| `positions_m` | `T`: (2.0000, 1.4916) | `nodes.position_m` | Where each node ended up. |
| `displacements_m` | `T`: (0.0000, -0.0084) | `nodes.displacement_m` | How far each node moved from its start. |
| `residuals_N` | `L`, `R`: `None`; `T`: (0.0, 3.5e-12) | `nodes.residual_N` | The leftover unbalanced force on each free node. `None` on constrained nodes, where it becomes the reaction. |
| `reactions_N` | `L`: (80.4494, 60.0000); `T`: `None` | `nodes.reaction_N` | What each constrained node pushes back with. `None` on free nodes. |

**Members** (in the order `a`, `b`):

| Attribute | Value (down) | JSON key | Meaning |
|---|---|---|---|
| `member_ids` | `('a', 'b')` | `members.id` | The order of every member column. |
| `laws` | `('spring', 'spring')` | `members.law` | Each member's law. |
| `lengths_m` | 2.4950 each | `members.length_m` | Current length. |
| `extensions_m` | -0.0050 each | `members.extension_m` | Current length minus rest length. Negative: shorter. |
| `forces_N` | -100.3598 each | `members.signed_force_N` | Signed force: + tension, - compression. |
| `energies_J` | 0.2518 each | `members.energy_J` | Stored energy, ½ × 20,000 × 0.0050². |
| `states` | `('compression', 'compression')` | `members.state` | The force in words. |

**The whole network:**

| Attribute | Value (down) | Meaning |
|---|---|---|
| `status` | `converged` | The four statuses are [below](#the-four-statuses). |
| `dimension` | `2` | From the model. |
| `active_set` | `('a', 'b')` | Members whose law is engaged: a cable in tension or a strut in compression beyond the threshold, and every spring (a spring resists both ways, even at zero force). A slack cable or an unloaded strut is left out. |
| `total_energy_J` | 0.5036 | Elastic energy stored in all members. |
| `potential_energy_J` | -0.5018 | Elastic energy minus the work the load did moving `T` (120 N × 0.0084 m = 1.0054 J). The solver finds the position that makes this as small as possible; that position is the equilibrium. |
| `free_residual_inf_N` | 3.5e-12 | The largest leftover force on any free node. Converged means this is at most the threshold. |
| `reaction_sum_N` | (0.0, 120.0000) | All reactions added up. |
| `external_sum_N` | (0.0, -120.0) | All loads added up. The two sums cancel: the supports hold exactly what is applied. |
| `diagnostics` | see below | How the solver got there. |
| `model_id`, `scenario_id` | `two-bar`, `down` | The names you gave. |
| `input_sha256` | `9ca1f4fa…1d31a` | The fingerprint of the model and scenario, as on [page 2](02-first-fracture.md#step-2-run-it-from-the-command-line). It depends only on the inputs. |
| `result_sha256` | (64 hex digits) | The fingerprint of the result. Floating-point results are reproducible on one kind of machine and independent of thread count, but not promised to be bit-identical across processor architectures ([ADR 0002](../adr/0002-network-solver.md)), so a result digest from another machine may differ in the last digits of a force. |

The JSON document also has `arithmetic` (`binary64`, with the threshold 1.01e-07 N), `tolerance` (the three
numbers you gave, the rule in words and `threshold_N`), `assumptions` (four sentences: static equilibrium of a
pin-jointed network with large displacements and small strains; the three member laws; constrained nodes held
in every axis; a member is engaged when its working force exceeds the threshold), `model_sha256`,
`scenario_sha256`, `solver` (`samya.equilibrium.newton_cg` and the SAMYA version that ran) and `units`. The last
assumption is about cables and struts: `active_set` lists every spring whatever its force.

**Diagnostics** of the down case:

| Key | Value | Meaning |
|---|---|---|
| `stop_reason` | `residual_within_tolerance` | Why the solver stopped. Other values appear below. |
| `newton_iterations` | 3 | Correction steps taken. |
| `linear_iterations` | 3 | Inner steps spent solving each correction. |
| `line_search_halvings` | 0 | How often a step had to be shortened because it overshot. |
| `max_displacement_m` | 0.0084 | The largest distance any node moved. |
| `divergence_limit_m` | 4272001.87 | A distance beyond which a node counts as running away (`no_load_path`). |
| `regularization` | 1e-10 | A tiny stiffness added inside the solver so steps stay defined; it is not added to your members. |
| `mechanism_nodes` | `[]` | Nodes that can move at no cost (see `underdetermined`). |
| `floating_parts` | `[]` | Groups of nodes connected to no support. |
| `unsupported_loaded_nodes` | `[]` | Loaded nodes in such a group (see `no_load_path`). |
| `unbounded_nodes` | `[]` | Nodes the load drives away without limit. |

## How the solver gets there

![Four real runs of the two-bar truss under 120 N straight down, each stopped after a different number of Newton iterations, on a log scale. Before any iteration the leftover force on T is 120 N (unbalanced). After 1 iteration it is 6.4e-01 N and after 2 it is 1.9e-05 N, both resource_limited because they were stopped early. After 3 it is 3.5e-12 N, below the threshold of 1.01e-07 N: converged.](../assets/figures/mech-newton-convergence.svg)

The solver starts with `T` where you put it. There the bars carry nothing and the whole 120 N is unbalanced.
**Newton's method** then repeats one step: estimate how the forces change when `T` moves, and move `T` to where
that estimate says they balance. The estimate is not perfect, because the bars turn as `T` moves, so the
leftover force is not zero after one step, but each step shrinks it enormously: from 120 N to 0.64 N, then to
0.000019 N, then to 0.0000000000035 N. After three steps it is far below the threshold of 1.01e-07 N and the
solver stops. The picture is four separate runs, each allowed one more iteration (`SolverSettings(max_iterations=…)`),
so every bar in it is a real result.

The method is described in [network equilibrium](../concepts/network-equilibrium.md#method), and why it was
chosen in [ADR 0002](../adr/0002-network-solver.md).

## The four statuses

[`examples/mechanics/truss_statuses.py`](../../examples/mechanics/truss_statuses.py) makes each status happen
with one small change to the truss:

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

What happened in each case:

- **As built**: the answer above. Converged in three iterations.
- **R not a support**: now `R` is a free node held only by bar `b`. Nothing stops `b` from swinging around `T`
  like a door on a hinge, and swinging it costs no energy. A node that can move like that, with no force
  resisting it, is a **mechanism**. The leftover force did fall below the threshold (3.7e-08 N), but `R`'s
  position is not decided by anything, so SAMYA will not call it converged. It lists `R` in
  `mechanism_nodes`.
- **No supports**: the truss floats. The load on `T` has nothing to push against, so the solver does not even
  start (0 iterations). It lists the floating group `[L, R, T]` and the loaded node in it, `T`.
- **One Newton iteration**: the truss is fine, but the solver was allowed only one step. The leftover force is
  still 0.64 N, far above the threshold. The numbers are a partial state, not an equilibrium.

| Status | `stop_reason` seen here | What it asks you to do |
|---|---|---|
| `converged` | `residual_within_tolerance` | Use the numbers. They are accurate to the tolerance. |
| `underdetermined` | `residual_within_tolerance_with_zero_stiffness_modes` | Look at `mechanism_nodes` and `floating_parts`. Add a support or a member that holds them, or accept that their positions are arbitrary. Forces in the rest of the network may still be meaningful, but SAMYA does not claim a unique state. |
| `no_load_path` | `load_on_unsupported_part` | A loaded part is connected to no support (`unsupported_loaded_nodes`), or the load drives a node away without limit (`unbounded_nodes`, `stop_reason` `unbounded_displacement`). Connect it to a support. |
| `resource_limited` | `iteration_budget_exhausted` | Do not use the numbers as an answer. Raise `SolverSettings(max_iterations=…)` (default 200) and solve again. Other reasons, such as `line_search_stalled`, are on [page 9](09-limits.md). |

Statuses are not errors. A wrong input, such as the zero tolerance in the walkthrough, gives no result at all
and raises `ValidationError`.

## Common mistakes

- **Using the numbers without reading the status.** A `resource_limited` result still has forces in it; they
  are just not an equilibrium. Check `r.status` first, every time.
- **Expecting exactly 100 N.** The textbook figure assumes the truss does not move. SAMYA solves the moved
  position, so it reports 100.36 N. That is not an error in either; they answer slightly different questions.
- **Printing every digit.** A force such as -100.35984529730868 is accurate only to about the tolerance, and
  its last digits can differ on another processor. Print a fixed number of decimals, as the examples do.
- **Comparing `result_sha256` across machines.** For a network solve, compare numbers within the tolerance
  instead. `input_sha256` is safe to compare anywhere.
- **Reading a negative force as an error.** Minus means compression, the bar is pushing.
- **Setting the tolerance far tighter than the forces need.** A threshold near the limits of 64-bit arithmetic
  costs iterations and gains nothing. Choose `reference_force_N` near your typical load and `relative` around
  1e-9.

## Where this applies

Checking what each bar of a roof truss, a signboard frame or a crane jib carries under a few load directions is
exactly this calculation: the forces tell you which parts are in tension (a rope or rod could do the job) and
which are in compression (they need to resist buckling), and the reactions tell you what the foundations must
hold. The `down-right` case is a load with a sideways part, such as wind on a sign.

## What you learned

- `solve_equilibrium(model, scenario)` returns where every free node ends up, every member's force, length,
  extension, energy and state, every support's reaction, and checks: the largest residual and the sums of loads
  and reactions.
- Forces are signed: + tension, - compression. Results are columns indexed like `node_ids` and `member_ids`.
- SAMYA solves the moved geometry, which is why the bars carry 100.36 N, not 100 N.
- Newton's method cut the leftover force from 120 N to 3.5e-12 N in three iterations.
- `converged`, `underdetermined`, `no_load_path` and `resource_limited` each say what to do next.
  `input_sha256` depends only on inputs; a float `result_sha256` is reproducible on one platform only.

## Next

[5. Break it: network fracture, pruned versus fractured](05-network-fracture.md): give members strengths and let
them break, and see why a member that stops carrying load is not always a member that broke.
