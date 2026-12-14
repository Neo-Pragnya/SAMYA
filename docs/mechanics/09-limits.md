# 9. Limits, and what resource_limited means

This page explains every way a SAMYA mechanics run can stop before it reaches an answer, and what to do when it
does. Some stops come from a **budget**: a limit on work, such as the number of solves or iterations. Others
come from a **cap**: a limit on input size, checked before any work starts.

You need the cascade from [page 2](02-first-fracture.md) and the truss from [page 4](04-solve-a-truss.md).

## The words first

- **`resource_limited`** is a status, not an error. It means SAMYA stopped because a budget ran out before it
  could finish, and it says so instead of claiming an answer. Nothing after the stop is asserted: no survivors,
  no reaction, no further breaks.
- A **budget** is a number you can set (or leave at its default) that bounds the work: equilibrium solves in a
  cascade, Newton iterations in a network solve, inner linear steps per iteration, nodes in a search.
- A **cap** is a fixed limit on input size, such as the number of bonds a lattice may expand to. Going over it is
  a `samya.ValidationError` with the code `validation.domain`, raised before anything is allocated.
- The **stop reason** (`diagnostics["stop_reason"]` in a network solve) names which limit stopped the solver.
- The **residual**, or leftover force, is how far a node is from being balanced. A network solve has converged
  when the largest residual on a free node is under the threshold `absolute_N + relative · reference_force_N`.

## In one picture

![The leftover force on the free joint T of the two-bar truss, on a logarithmic scale, from four real runs: at the start 1.2e+02 N (unbalanced); after 1 iteration 0.64 N (resource_limited); after 2 iterations 1.9e-05 N (resource_limited); after 3 iterations 3.5e-12 N (converged). A dashed line marks the convergence threshold, 1.01e-07 N; only the third iteration is below it. Bar a's force settles at -100.36 N.](../assets/figures/mech-newton-convergence.svg)

With a budget of one or two Newton iterations the truss is not yet balanced, so the answer is
`resource_limited`. With three it is under the threshold and the answer is `converged`. The truss did not change;
only the budget did.

## Every budget, in one table

| Where | Budget | Default | When it runs out |
|---|---|---|---|
| Exact fracture (`solve_fracture` with a `LoadScenario`) | `max_equilibrium_solves` | none: no limit | state `resource_limited`; `surviving` and `reaction_n` are `None`; `diagnostics["pending_active"]` lists the members still in play |
| Exact fracture, since 0.1.1 | `max_denominator_digits` | 20,000 decimal digits per common denominator | state `resource_limited` before the first solve; `diagnostics["digit_budget"]` names the budget and the digits reached |
| Exact fracture, since 0.1.1 | `max_scaled_digits` | 10^8 (members × digits of stiffness and strength denominators) | as above |
| Network equilibrium (`solve_equilibrium`) | `SolverSettings(max_iterations=...)` | 200 Newton iterations | status `resource_limited`, stop reason `iteration_budget_exhausted` |
| Network equilibrium | `SolverSettings(max_linear_iterations=...)` | 20,000 inner (conjugate-gradient) steps per Newton iteration | not a stop by itself: each Newton step is less exact, so more Newton steps are needed |
| Network equilibrium | the line search | built in | status `resource_limited`, stop reason `line_search_stalled`: no step along the Newton direction lowered the energy or the residual |
| Network equilibrium | the binary64 number range | built in | status `resource_limited`, stop reason `non_finite_values`; such values are written as `null` |
| Network cascade (`solve_fracture` with a `NetworkScenario`) | `max_equilibrium_solves`, plus the solver's own budgets in every round | none, and the solver defaults above | the cascade ends `resource_limited`; the unconverged round's overloads are not asserted |
| Multi-route capacity search | `max_search_nodes` | 1,000,000 | status `resource_limited`, with the best allocation found and bounds ([multi-route allocation](../concepts/multi-route-allocation.md)) |

The exact engine solves each round in one step with exact fractions, so it has no iteration count to run out.
Its budgets are the number of rounds (equilibrium solves) and, since 0.1.1, two digit budgets. Every round with an
overload removes at least one member, so even with no round budget an exact cascade ends; but each round can be
slow when the numbers carry thousands of digits, and the digit budgets bound that cost (see
[digit budgets](#digit-budgets-since-011) below).

## The example

[`examples/mechanics/resource_limited.py`](../../examples/mechanics/resource_limited.py) runs out of budget on
purpose, three ways:

<!-- include: examples/mechanics/resource_limited.py -->
```python
"""Run out of budget on purpose: what resource_limited looks like in the exact engine and in a network solve.

resource_limited is a status, not an error: SAMYA stopped because a budget you set (or its default) ran out
before it could finish, and it says so instead of claiming an answer. Nothing after the stop is asserted.

    python resource_limited.py
"""

import samya

rope = samya.ElasticModel.parallel(
    "three-cables",
    (
        samya.Member(id="A", stiffness=10, strength=3),
        samya.Member(id="B", stiffness=10, strength=5),
        samya.Member(id="C", stiffness=10, strength=8),
    ),
)

# 1. The exact engine: allow only two equilibrium solves for a cascade that needs three.
capped = samya.LoadScenario(
    scenario_id="force-10.5-budget-2", control=samya.Control.force("10.5"), max_equilibrium_solves=2
)
r = samya.solve_fracture(rope, capped)
print(f"exact cascade, budget 2 solves: {r.state.value}")
print(f"  rounds recorded:  {len(r.rounds)}")
print(f"  removed_batches:  {[list(b) for b in r.removed_batches]}")
print(f"  surviving:        {r.surviving}")
print(f"  reaction_n:       {r.reaction_n}")
print(f"  diagnostics:      {dict(sorted(r.diagnostics.items()))}")

# 2. A network solve: the two-bar truss with Newton's method allowed one iteration.
truss = samya.ElasticModel(
    model_id="two-bar",
    topology=samya.Topology.NETWORK,
    dimension=2,
    nodes=(samya.Node("L", (0.0, 0.0)), samya.Node("R", (4.0, 0.0)), samya.Node("T", (2.0, 1.5))),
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
tolerance = samya.Tolerance(1e-9, 1e-9, 100.0)
press = (samya.NetworkLoad("T", (0.0, -120.0)),)
for budget in (1, 2, 3):
    scenario = samya.NetworkScenario(
        "press-down", tolerance, loads=press, solver=samya.SolverSettings(max_iterations=budget)
    )
    e = samya.solve_equilibrium(truss, scenario)
    print(
        f"truss, max_iterations={budget}: {e.status.value}"
        f" ({e.diagnostics['stop_reason']}), leftover force {e.free_residual_inf_N:.1e} N"
    )

# 3. Cables cannot push: pressed down, two cables would have to snap through to hang below the supports.
cables = samya.ElasticModel(
    model_id="two-cables",
    topology=truss.topology,
    dimension=2,
    nodes=truss.nodes,
    supports=truss.supports,
    members=tuple(
        samya.Member(
            m.id,
            stiffness=m.stiffness,
            law=samya.MemberLaw.CABLE,
            from_node=m.from_node,
            to_node=m.to_node,
            rest_length=m.rest_length,
        )
        for m in truss.members
    ),
)
e = samya.solve_equilibrium(cables, samya.NetworkScenario("press-down", tolerance, loads=press))
print(
    f"two cables pressed down: {e.status.value} ({e.diagnostics['stop_reason']}),"
    f" leftover force {e.free_residual_inf_N:.1e} N, cable forces {e.forces_N}"
)
```

<!-- include: examples/mechanics/expected/resource_limited.txt -->
```text
exact cascade, budget 2 solves: resource_limited
  rounds recorded:  2
  removed_batches:  [['A'], ['B']]
  surviving:        None
  reaction_n:       None
  diagnostics:      {'backend': 'exact-parallel', 'equilibrium_solves': 2, 'max_equilibrium_solves': 2, 'pending_active': ['C'], 'reason': 'equilibrium solve budget exhausted before equilibrium was established for the active set'}
truss, max_iterations=1: resource_limited (iteration_budget_exhausted), leftover force 6.4e-01 N
truss, max_iterations=2: resource_limited (iteration_budget_exhausted), leftover force 1.9e-05 N
truss, max_iterations=3: converged (residual_within_tolerance), leftover force 3.5e-12 N
two cables pressed down: resource_limited (line_search_stalled), leftover force 1.2e+02 N, cable forces (0.0, 0.0)
```

### 1. The exact cascade with two solves

The rope of [page 1](01-a-rope-of-strands.md) under 10.5 N needs three solves: A breaks in round 1, B in round
2, C in round 3. With `max_equilibrium_solves=2`:

| Line | What it tells you |
|---|---|
| `exact cascade, budget 2 solves: resource_limited` | The budget ran out first. |
| `rounds recorded: 2` | The two rounds that ran are kept in full. |
| `removed_batches: [['A'], ['B']]` | What broke in them is reported: those breaks were decided. |
| `surviving: None`, `reaction_n: None` | Not `[]` and not `0`. SAMYA does not know whether C survives, so it says nothing. |
| `'equilibrium_solves': 2, 'max_equilibrium_solves': 2` | Work done and the budget. |
| `'pending_active': ['C']` | The member still in play when the budget ran out. |
| `'reason': 'equilibrium solve budget exhausted before equilibrium was established for the active set'` | The same, in words. |

### 2. The truss with one, two and three Newton iterations

These are the four runs drawn in the picture above. The leftover force goes 6.4e-01 N, 1.9e-05 N, then
3.5e-12 N, under the threshold of 1.01e-07 N (1e-9 + 1e-9 × 100). Near the answer each Newton step cuts the
leftover force by many orders of magnitude, which is why three steps are enough here. The default of 200 is far more than this
truss needs; it matters for large, nearly loose networks.

### 3. Two cables pressed down

The same truss with **cables** instead of springs. A cable carries tension only: pushed, it goes slack and
carries nothing. Pressing T down with 120 N squeezes both cables, so both go slack, `cable forces (0.0, 0.0)`,
and nothing holds the 120 N. The leftover force stays at `1.2e+02 N`.

A configuration that balances does exist: T could swing down through the line of the supports and hang below
them, with both cables in tension. That shape is far from where T starts. SAMYA's solver moves downhill from the
starting positions and does not search for far-away configurations. When no step lowers the energy or the leftover force, it stops with `line_search_stalled` and
reports `resource_limited`, rather than claiming either "no answer" or an answer it did not reach. To solve the
hanging case, start the model with T below the supports.

## Digit budgets (since 0.1.1)

Exact fractions can grow long. Three strengths written with three digits each are cheap; fifty stiffnesses whose
denominators have 4000 digits each are not, because the common denominator of a round grows with the number of
members times the digits per member. SAMYA 0.1.0 had no limit on this: on one machine, 50 members with 4000-digit
denominators took 115 s ([resource use](../concepts/resource-use.md#work-budgets)).

Since 0.1.1, a `LoadScenario` takes two more budgets:

- **`max_denominator_digits`** (default 20,000): the most decimal digits a common denominator may have.
- **`max_scaled_digits`** (default 100,000,000): members × (digits of the stiffness and strength denominators).

They are checked only when a run's numbers outgrow 128-bit integers; ordinary inputs such as `"10.5"` never reach
them. A run that would pass either stops `resource_limited` before its first equilibrium solve.
`diagnostics["digit_budget"]` names the budget and the digits reached; it is written only on a digit stop, between
`backend` and `equilibrium_solves`. `pending_active` and `reason` are written for both kinds of stop. A value of 0
for either budget is refused with `validation.domain`. Measured on one machine: the 50-member case above stops in
0.05 s in 0.1.1.

[`examples/mechanics/digit_budget.py`](../../examples/mechanics/digit_budget.py) writes the three-strand rope's
stiffnesses with 40 decimal places and sets a deliberately small `max_denominator_digits`:

<!-- include: examples/mechanics/digit_budget.py -->
```python
"""A digit-budget stop of the exact engine: long fractions, a deliberately small budget, resource_limited.

The three-strand rope of first_fracture.py at 10.5 N, but each stiffness is written with 40 decimal places
("10.0000000000000000000000000000000000000001" N/m). Exact fractions keep every digit, so the common denominator
has 41 digits, more than 128-bit integers hold. With the default budgets the cascade runs as usual. With
max_denominator_digits=30 SAMYA stops before its first equilibrium solve and says which budget stopped it.

    python digit_budget.py
"""

import samya

PLACES = "0" * 39
rope = samya.ElasticModel.parallel(
    "long-digits",
    (
        samya.Member(id="A", stiffness=f"10.{PLACES}1", strength=3),
        samya.Member(id="B", stiffness=f"10.{PLACES}3", strength=5),
        samya.Member(id="C", stiffness=f"10.{PLACES}7", strength=8),
    ),
)

default = samya.solve_fracture(
    rope, samya.LoadScenario("force-10.5", control=samya.Control.force("10.5"))
)
print(f"default budgets:            {default.state.value}")
print(f"  equilibrium solves:       {default.diagnostics['equilibrium_solves']}")

small = samya.solve_fracture(
    rope,
    samya.LoadScenario(
        "force-10.5", control=samya.Control.force("10.5"), max_denominator_digits=30
    ),
)
diag = small.diagnostics
budget = diag["digit_budget"]
print(f"max_denominator_digits=30:  {small.state.value}")
print(f"  limit:                    {budget['limit']}")
print(f"  denominator digits:       {budget['reached']['denominator_digits']}")
print(f"  equilibrium solves:       {diag['equilibrium_solves']}")
print(f"  pending_active:           {diag['pending_active']}")
print(f"  reason:                   {diag['reason']}")
print(f"  surviving: {small.surviving}, reaction_n: {small.reaction_n}")
```

It prints:

<!-- include: examples/mechanics/expected/digit_budget.txt -->
```text
default budgets:            no_load_path
  equilibrium solves:       3
max_denominator_digits=30:  resource_limited
  limit:                    max_denominator_digits
  denominator digits:       {'stiffness': 41, 'strength': 1}
  equilibrium solves:       0
  pending_active:           ['A', 'B', 'C']
  reason:                   exact digit budget exceeded before the first equilibrium solve
  surviving: None, reaction_n: None
```

With the default budgets the 41-digit denominators are allowed and the cascade runs its three rounds to
`no_load_path`, as on [page 2](02-first-fracture.md). With `max_denominator_digits=30` the run stops before any
round: `limit` names the budget that stopped it, `denominator digits` gives what was reached (41 for the
stiffnesses, 1 for the strengths), no equilibrium solve ran, all three members are still pending, and
`surviving` and `reaction_n` are `None`: not decided, not zero.

What to do: write strengths and stiffnesses with the digits you measured (`"10.5"`, not a fraction with
thousands of digits). Raise a digit budget only for inputs that really need the digits, and under a time limit.

## The inner linear budget

`max_linear_iterations` bounds the inner steps used to compute each Newton direction. A small value does not end
the solve; it makes each Newton step rougher. In
[`examples/mechanics/linear_budget.py`](../../examples/mechanics/linear_budget.py) a 20 by 20 lattice held on its
edge is pushed down at its middle node:

<!-- include: examples/mechanics/linear_budget.py -->
```python
"""The inner linear budget of a network solve: a small max_linear_iterations does not stop the solve, it makes
each Newton step rougher, so more Newton steps are needed.

A 20 by 20 triangulated lattice held on its edge, pushed down at its middle node with 5 N.

    python linear_budget.py
"""

import samya

mesh = samya.build_lattice(
    samya.Lattice(
        "mesh-20", samya.LatticeKind.TRIANGULATED, 20, 20, stiffness=100.0, supports="perimeter"
    )
)
push = (samya.NetworkLoad("n00010_00010", (0.0, -5.0)),)
for limit in (1, 3, 20000):
    scenario = samya.NetworkScenario(
        "push",
        samya.Tolerance(1e-9, 1e-9, 1.0),
        loads=push,
        solver=samya.SolverSettings(max_linear_iterations=limit),
    )
    e = samya.solve_equilibrium(mesh, scenario)
    d = e.diagnostics
    print(
        f"max_linear_iterations={limit}: {e.status.value} ({d['stop_reason']}),"
        f" {d['newton_iterations']} Newton steps, {d['linear_iterations']} linear steps"
    )
```

It prints:

<!-- include: examples/mechanics/expected/linear_budget.txt -->
```text
max_linear_iterations=1: converged (residual_within_tolerance), 67 Newton steps, 67 linear steps
max_linear_iterations=3: converged (residual_within_tolerance), 14 Newton steps, 39 linear steps
max_linear_iterations=20000: converged (residual_within_tolerance), 6 Newton steps, 34 linear steps
```

All three converge. With one inner step per iteration the solve needs 67 Newton steps instead of 6. Combined with
a small `max_iterations`, a small linear budget can turn a solvable case into `resource_limited`.

## Caps on input size

These limits are checked before any work starts. From [resource use](../concepts/resource-use.md):

| Input | Cap | Why |
|---|---|---|
| A generated lattice (`samya.lattice/1`) | at most 580,400 bonds | A few bytes of specification expand to a whole network; the cap is 2 GiB at the measured 3.7 KB per bond. Larger networks can be given as an explicit model, whose size you pay for in input. |
| A graph given as columns (`component_counts_columns`) | at most 2^25 (33,554,432) vertices | The vertex count is a bare integer. |
| An elastic display | at most 16 bandwidths; `grid` 8 to 512 | Each bandwidth costs tracers × grid² evaluations: about 14 s for 20,000 tracers at grid 512. |
| Exact decimal text | at most 4096 characters, exponents at most 4096 | The size of each exact number. |
| JSON nesting | 128 levels | The parser's own limit. |
| Logistics quantities | each quantity and the total supply at most 2^53 − 1; supply × the sum of arc costs below 2^120 | The flow arithmetic stays exact. |

A lattice over the cap is refused at once ([`examples/mechanics/lattice_cap.py`](../../examples/mechanics/lattice_cap.py)):

<!-- include: examples/mechanics/lattice_cap.py -->
```python
"""A generated lattice over the size cap is refused before any work starts.

A triangulated lattice of 500 by 500 nodes would expand to far more than 580,400 bonds (about 2 GiB of working memory).

    python lattice_cap.py
"""

import samya

big = samya.Lattice(
    "too-big", samya.LatticeKind.TRIANGULATED, 500, 500, stiffness=100.0, supports="perimeter"
)
try:
    samya.build_lattice(big)
except samya.ValidationError as err:
    print(err.code, err.path)
    print(err.message)
```

It prints:

<!-- include: examples/mechanics/expected/lattice_cap.txt -->
```text
validation.domain /model
the lattice would exceed 580400 bonds (about 2 GiB of working memory at 3700 bytes per bond)
```

## Costs that had no budget in 0.1.0

In 0.1.0 some work had no budget at all. 0.1.1 adds budgets to two of them. These were measured on one machine
and are orders of magnitude, from [resource use](../concepts/resource-use.md#work-budgets):

| Case | Before 0.1.1 | 0.1.1 |
|---|---|---|
| Exact fracture, 4000-digit stiffness and strength denominators | 5 members 0.18 s, 50 members 115 s | 5 members 0.28 s (inside the budget); 6 to 50 members `resource_limited` in 0.05 s |
| Logistics, N unit-capacity arcs into one facility | 2,000 arcs 0.4 s, 20,000 arcs 52 s | 2,000 arcs 0.4 s; 6,000 arcs `resource_limited` after 2.4 s, 20,000 arcs after 3.1 s |
| Multi-route, two routes with different costs, demand D (2·D + 2 nodes) | D = 10^6: `resource_limited` | unchanged: D = 10^6 stops at the node budget in 0.014 s |

If your program passes untrusted input to SAMYA, set your own limits too: a process memory limit, a time limit,
and limits on the number of members and the digits you accept.

## What to do

| What you see | What it asks you to do |
|---|---|
| Exact cascade `resource_limited`, `pending_active` listed | Raise `max_equilibrium_solves`, or leave it unset. The rounds already recorded stay valid. |
| Exact cascade `resource_limited` with `digit_budget` in the diagnostics (since 0.1.1) | Shorten the inputs to the digits you measured; raise `max_denominator_digits` or `max_scaled_digits` only under a time limit. |
| `iteration_budget_exhausted` with a falling residual | Raise `max_iterations`. Look at `free_residual_inf_N` first: if it is falling steadily, more iterations will likely finish. |
| `iteration_budget_exhausted` in a cascade round after heavy breakage | The network is nearly loose (pieces hanging by thin chains, nodes that can swing). More iterations often do not help; this is an open question ([open questions](../open-questions.md)). Report the cascade as stopped at that round. |
| `line_search_stalled` | The solver cannot move downhill from where it is. Check whether cables are being pushed, or whether the balanced shape is far from the starting one; start the model closer to it. |
| `non_finite_values` | The numbers overflowed. Check units and magnitudes (a stiffness in N/mm given as N/m, for example). |
| Multi-route `resource_limited` | Use the bounds it returns, or raise `max_search_nodes`. |
| `validation.domain` on a lattice | Use a smaller lattice, or pass the network as an explicit model. |

## Common mistakes

- **Treating `resource_limited` as a failure of the model.** It is a statement about the budget. The same model
  with a larger budget may finish, as the truss does at three iterations.
- **Reading `None` as zero.** `surviving: None` does not mean nothing survived; `[]` would. `None` means "not
  decided".
- **Raising budgets without looking at the residual.** If the leftover force is not falling, more iterations
  only cost time.
- **Expecting cables to push.** Pressed, a cable carries nothing. Use a spring or a strut for members that must
  resist compression.

## Where this applies

Any time a run must finish within a fixed time or memory, or must take untrusted input: set the budgets
deliberately, treat `resource_limited` as "not decided", and keep the rounds that were decided. A report that
says "stopped after round 2, C undecided" is more useful than one that claims an answer the solver never
reached.

## What you learned

- `resource_limited` is a status: a budget ran out, and nothing past the stop is claimed.
- The exact engine has `max_equilibrium_solves` (no default) and, since 0.1.1, the digit budgets
  `max_denominator_digits` (20,000) and `max_scaled_digits` (10^8); the network solver has
  `max_iterations` (200) and `max_linear_iterations` (20,000), and stops with `iteration_budget_exhausted`,
  `line_search_stalled` or `non_finite_values`.
- Caps such as 580,400 bonds per lattice and 2^25 column vertices refuse oversized input before any work starts.
- Cables pressed down go slack; the solver reports `line_search_stalled` rather than searching for a far-away
  hanging shape.

## Next

That ends the numbered mechanics pages. [Where this applies: when one of several parallel supports
fails](../applications/load-redistribution.md) uses the exact cascade on a question outside the lab, and the
[mechanics words](glossary.md) page collects every term these pages use.
