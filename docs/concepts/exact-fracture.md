# Exact fracture of a bundle

This page explains what `samya.solve_fracture` does with a bundle of parallel members: how the load is shared,
how one break leads to the next, and why every number in the answer is an exact fraction. Read it when you want
the model behind the [beginner pages](../mechanics/01-a-rope-of-strands.md), or when you integrate the exact
engine and need every field of the record it returns.

If you have not run a fracture yet, start with [run your first fracture](../mechanics/02-first-fracture.md): it
reads the same record line by line on a three-strand rope.

## In one picture

![Three panels, one per round, of a rope of three strands A, B and C (stiffness 10 N/m each, strengths 3, 5 and 8 N) holding a 10.5 N load. Round 1: the plate moves 7/20 m, each strand carries 7/2 N, and A snaps because 7/2 is more than 3. Round 2: the plate moves 21/40 m, B and C carry 21/4 N each, and B snaps because 21/4 is more than 5. Round 3: the plate moves 21/20 m, C carries all 21/2 N and snaps. The result is no_load_path, removed_batches [A], [B], [C], nothing surviving, reaction 0, ledger applied 21/2 N, carried 0 N, unmet 21/2 N.](../assets/figures/mech-bundle-cascade.svg)

<!-- explainer: mech/bundle-cascade -->

## The words on this page

- A **member** is one load-carrying piece: a strand, a cable, a bond. Each has a **stiffness** `k` (newtons of
  force per metre of stretch, N/m) and a **strength** `T_max` (the largest force it can carry, N).
- A **bundle** (or **parallel model**) is a set of members that all run between the same two things: a fixed
  support at the top and one rigid **load plate** at the bottom. Because the plate is rigid, every member
  stretches by the same amount, the plate's **extension** `e`. You build one with
  `samya.ElasticModel.parallel(model_id, members)`.
- The **force** in member `i` is `k_i · e`. The **support reaction** is the total force the support feels, the
  sum of the member forces.
- A member is **overloaded** when its force is above its strength. The **overload rule** says what happens
  exactly at the strength: `strict` (the default) breaks only when force > strength, so a member exactly at its
  strength survives; `inclusive` breaks when force ≥ strength.
- A **round** is one equilibrium solve of the members still present, followed by the removal of the members
  that break. The whole run of rounds is the **cascade**.
- The **protocol** decides which overloaded members break in a round: `batch` (the default) removes every
  overloaded member at once; `sequential_largest_overload` removes only the member with the largest
  `force − strength` (the smallest ID on ties) and re-solves before looking again.
- The **control** is what the actuator holds fixed: `Control.force(P)` holds the total load `P` (a weight that
  keeps hanging), `Control.extension(e)` holds the plate where it is (a jack or a clamp).

## Equal load sharing

Under force control the plate settles where the members together carry the load:

    e = P / Σk        force_i = k_i · e = (k_i / Σk) · P

Each member takes a share of the load in proportion to its stiffness. When the stiffnesses are equal, the
shares are equal: three strands of 10 N/m under 10.5 N carry 7/2 N each. This is **equal load sharing**. Two
members of 10 and 30 N/m under 8 N carry 2 and 6 N (the plate moves 1/5 m); a run of that model returns exactly
those fractions.

The point that drives everything else: when one member breaks, the load it carried does not disappear. Under
force control the survivors share the same `P` with a smaller `Σk`, so each of them carries more. That can push
the next member over its strength, and so on. That chain is the **cascade**.

## The cascade, round by round

1. Solve: with the present members, compute `e` and every member's force.
2. Record the round: the extension, the reaction, each member's force against its strength, and which members
   are overloaded.
3. Remove members by the protocol. If none is overloaded, the run ends in `equilibrium`.
4. If no member is left, the run ends in `no_load_path`: nothing carries the load any more.
5. Otherwise go back to step 1 with the survivors.

The force is held while members break (the engine is **quasi-static**: no mass, damping or recoil). That is one
of the assumptions written into every result.

## Batch or sequential

The two protocols can give different histories when several members are overloaded at once. Here three strands
with limits 3, 3 and 8 N carry 9.6 N; A and B are overloaded together in round 1.

<!-- include: examples/mechanics/batch_vs_sequential.py -->
```python
"""Two strands equally weak: break them together (batch) or one at a time (sequential)?

Limits 3, 3 and 8 N, stiffness 10 N/m each, a load of 9.6 N held constant. The batch protocol removes every
overloaded strand at once; the sequential protocol removes only the most overloaded one (ties go to the
smallest ID) and re-solves before looking again. Both end with nothing left, by different histories.

    python batch_vs_sequential.py
"""

import samya

rope = samya.ElasticModel.parallel(
    "three-cables-weak",
    (
        samya.Member(id="A", stiffness=10, strength=3),
        samya.Member(id="B", stiffness=10, strength=3),
        samya.Member(id="C", stiffness=10, strength=8),
    ),
)

for protocol in (samya.Protocol.BATCH, samya.Protocol.SEQUENTIAL_LARGEST_OVERLOAD):
    scenario = samya.LoadScenario(
        scenario_id="force-9.6", control=samya.Control.force("9.6"), protocol=protocol
    )
    result = samya.solve_fracture(rope, scenario)
    print(f"{protocol.value}: {result.state.value} after {len(result.rounds)} rounds")
    for rnd in result.rounds:
        forces = ", ".join(f"{m.id} {m.force_n}" for m in rnd.members)
        print(f"  round {rnd.round}: {forces} (N) -> removed {list(rnd.removed)}")
    print(f"  removed_batches: {[list(b) for b in result.removed_batches]}")
    print(f"  equilibrium solves: {result.diagnostics['equilibrium_solves']}")
```

<!-- include: examples/mechanics/expected/batch_vs_sequential.txt -->
```text
batch: no_load_path after 2 rounds
  round 1: A 16/5, B 16/5, C 16/5 (N) -> removed ['A', 'B']
  round 2: C 48/5 (N) -> removed ['C']
  removed_batches: [['A', 'B'], ['C']]
  equilibrium solves: 2
sequential_largest_overload: no_load_path after 3 rounds
  round 1: A 16/5, B 16/5, C 16/5 (N) -> removed ['A']
  round 2: B 24/5, C 24/5 (N) -> removed ['B']
  round 3: C 48/5 (N) -> removed ['C']
  removed_batches: [['A'], ['B'], ['C']]
  equilibrium solves: 3
```

- `batch` removes A and B in one round (`removed_batches` `[['A', 'B'], ['C']]`), then C alone carries 48/5 N
  and breaks: 2 equilibrium solves.
- `sequential_largest_overload` removes A only (A and B tie at an overload of 1/5 N; A has the smaller ID),
  re-solves, finds B at 24/5 N, removes it, then C: 3 solves, `[['A'], ['B'], ['C']]`.

Both end in `no_load_path` here, but a sequential run re-solves between breaks, so a member that a batch run
would remove can survive once the load has moved. Choose the protocol that matches your question: batch for
"everything that is overloaded at this moment fails together", sequential for "the worst one fails first and
the rest re-balance".

## Force control or extension control

The same rope, the same first round, two different endings:

<!-- include: examples/mechanics/force_vs_extension.py -->
```python
"""Hold the load, or hold the stretch: the same rope, the same first round, two different endings.

Force control keeps the hanging load at 10.5 N while strands break, so the survivors must carry more.
Extension control holds the plate where it is (0.35 m of stretch, as a jack or a clamp would), so the
survivors keep their own force and the load the support feels drops instead.

    python force_vs_extension.py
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

for control in (samya.Control.force("10.5"), samya.Control.extension("0.35")):
    scenario = samya.LoadScenario(scenario_id=f"{control.mode.value}-hold", control=control)
    result = samya.solve_fracture(rope, scenario)
    print(f"{control.mode.value} control at {control.value} {control.unit}: {result.state.value}")
    for rnd in result.rounds:
        forces = ", ".join(f"{m.id} {m.force_n}" for m in rnd.members)
        print(
            f"  round {rnd.round}: {forces} (N); support {rnd.reaction_n} N; removed {list(rnd.removed)}"
        )
    print(f"  final support reaction: {result.reaction_n} N")
```

<!-- include: examples/mechanics/expected/force_vs_extension.txt -->
```text
force control at 10.5 N: no_load_path
  round 1: A 7/2, B 7/2, C 7/2 (N); support 21/2 N; removed ['A']
  round 2: B 21/4, C 21/4 (N); support 21/2 N; removed ['B']
  round 3: C 21/2 (N); support 21/2 N; removed ['C']
  final support reaction: 0 N
extension control at 0.35 m: equilibrium
  round 1: A 7/2, B 7/2, C 7/2 (N); support 21/2 N; removed ['A']
  round 2: B 7/2, C 7/2 (N); support 7 N; removed []
  final support reaction: 7 N
```

Under force control the load stays at 21/2 N while strands break, so B and C go from 7/2 to 21/4 N and the
cascade runs to the end. Under extension control the plate stays at 0.35 m, so each survivor keeps its force
of 7/2 N; what drops is the reaction, from 21/2 N to 7 N, and the run ends in `equilibrium`. Force control is a
weight; extension control is a clamp.

## Why exact arithmetic

A cascade turns on comparisons of a force with a strength. At the boundary, `T = T_max`, the strict rule says
"survives" and the inclusive rule says "breaks", so the comparison must be decided exactly, and rounding must
never decide it.

SAMYA's exact engine computes in **rational numbers**: every value is a fraction of two integers, with no
rounding anywhere. Inputs are integers or decimal or fraction text (`"10.5"`, `"21/2"`); a binary float in an
exact field is refused with `validation.invalid_number` (see
[`examples/mechanics/mechanics_mistakes.py`](../../examples/mechanics/mechanics_mistakes.py)). Outputs are written as reduced fractions: `7/2` means
exactly 3.5.

A run done for this page shows what is at stake. Three strands of strength `"0.7"` N and stiffness 10 N/m carry
a load of `"2.1"` N. Each strand carries exactly 7/10 N, which is exactly its strength:

| Overload rule | State | Removed |
|---|---|---|
| `strict` | `equilibrium` | nothing |
| `inclusive` | `no_load_path` | `[['A', 'B', 'C']]` |

The same division in binary floating point, `2.1 / 3`, gives `0.7000000000000001`, which is above `0.7`: a
floating-point engine would break all three strands under the strict rule, where the exact answer is that all
three hold.

Exactness also makes results **reproducible to the byte**. The result document is canonical JSON, and two
SHA-256 digests seal it: `input_sha256` (of the model and scenario) and `result_sha256` (of the whole result).
The same inputs give the same digests on every machine and every run. The [network cascade](network-fracture.md)
works in floating point instead, and its digests are not bit-identical across CPU architectures.

## The record it returns

`solve_fracture(model, LoadScenario(...))` returns a `FractureResult`, a sealed `samya.fracture-result/1`. The
command `samya fracture --model three-cables.json --scenario force-10.5.json` prints the same document as JSON
([`examples/mechanics/fracture_cli.cmd`](../../examples/mechanics/fracture_cli.cmd), with its output in
`expected/fracture_cli.txt`).

| Field (Python / JSON) | What it holds |
|---|---|
| `state` | `equilibrium`, `no_load_path` or `resource_limited`. Read it first. |
| `removed_batches` | The members removed in each round, in order: `(('A',), ('B',), ('C',))`. |
| `surviving` | Members still present at the end; `()` when none survive; `None` when the run is `resource_limited`. |
| `reaction_n` / `reaction_N` | The final support reaction as a fraction; `0` after `no_load_path`; `None` when equilibrium was not established. |
| `extension_m` | The final plate extension under extension control; `None` under force control. |
| `control` | The mode and the exact value the run held (`force`, `21/2`, `N`). |
| `protocol`, `overload_rule`, `record` | The settings used, defaults filled in (`batch`, `strict`, `full`). |
| `rounds` | One `FractureRound` per solve: `round`, `extension_m`, `reaction_n`, `members` (each `id`, `force_n`, `strength_n`, `overloaded`), `removed`, and `active` (the members present). Decoded only when read. |
| `ledger` | Force control: `applied_N`, `carried_N`, `unmet_N` and `rounds_conserve_load` (true when every recorded round's reaction equals the applied load). Extension control: `prescribed_extension_m`, `initial_reaction_N`, `final_reaction_N`. |
| `diagnostics` | `backend` (`exact-parallel`), `equilibrium_solves`, `max_equilibrium_solves`; after a budget stop also `reason` and `pending_active` (the members present when the budget ran out). From 0.1.1, a stop on a digit budget also writes `digit_budget`, between `backend` and `equilibrium_solves`. |
| `assumptions` | The three modelling assumptions as text: quasi-static, one rigid plate with equal rest lengths and no slack, linear elastic cables with brittle rupture. |
| `model_sha256`, `scenario_sha256`, `input_sha256`, `result_sha256` | The digests. |
| `arithmetic` (JSON only) | `{"kind": "exact_rational", "tolerance": null}`. |

Under force control, `carried_N + unmet_N = applied_N` always holds: every newton of load is either carried or
unmet.

### Record modes

`LoadScenario(record=...)` chooses how much of each round is kept:

- `full` (the default): every present member, every round.
- `summary`: only the overloaded members of each round, with the `active` list.
- `events`: only the removed members, with an `overloaded_count` and no `active` list. It grows with the number
  of removals rather than members × rounds; use it for large models ([performance](exact-fracture-performance.md)).

The record mode is part of the scenario, so it changes `scenario_sha256`, `input_sha256` and `result_sha256`.
The state, the batches and the reaction are the same in every mode.

## States and what each asks you to do

| State | When | What to do |
|---|---|---|
| `equilibrium` | A round removed nothing: the survivors carry the load. | Read `surviving` and `reaction_n`. Under force control `unmet_N` is `0`. |
| `no_load_path` | Every member broke. | The load cannot be carried. `unmet_N` equals `applied_N`; `removed_batches` tells you the order of failure. |
| `resource_limited` | `max_equilibrium_solves` ran out before equilibrium was established (from 0.1.1, also: a digit budget, `max_denominator_digits` or `max_scaled_digits`, would be passed; see [resource use](resource-use.md#work-budgets)). | Raise the budget or accept the partial history. `surviving` and `reaction_n` are `None`, and `diagnostics.pending_active` lists the members still present. No fracture is claimed beyond the recorded rounds. |

A budget of 2 solves on the 10.5 N rope gives `resource_limited` with `pending_active ['C']`
([limits](../mechanics/09-limits.md) runs it). Wrong input never gives a state: it raises
`samya.ValidationError` with a stable `code` and a `path`.

## Common mistakes

- **A binary float as a strength or stiffness** (`strength=3.5`): refused with `validation.invalid_number`. Write
  `"3.5"` or `"7/2"`.
- **A member without a strength**: every member of a fracture model needs one (`validation.field`, path
  `/model/members/<i>/strength`).
- **No control**: a `LoadScenario` for fracture needs `control` (`validation.field` at `/scenario/control`).
- **A `LoadScenario` on a network model**: refused; a network needs a `NetworkScenario` and runs the
  [network cascade](network-fracture.md).
- **Reading `surviving` without reading `state`**: `None` after `resource_limited` is not the same as `()`
  after `no_load_path`.

## Where this applies

The parallel model is the textbook fibre-bundle model: a rope of strands, a bundle of fibres in a composite, a
row of identical bolts or hangers sharing one load. Anything where parts share a load in proportion to their
stiffness and the load moves to the survivors when one gives way fits it; the
[load redistribution page](../applications/load-redistribution.md) works one such case. When the parts do not
share one rigid plate, use a network model instead.

## What you learned

- A bundle is members between one support and one rigid plate; the load is shared in proportion to stiffness.
- A break moves load to the survivors; rounds repeat until nothing more breaks or nothing is left.
- `batch` and `sequential_largest_overload` decide which overloaded members break per round; force and
  extension control decide what the actuator holds.
- Exact rationals decide `T = T_max` correctly and make the digests the same on every machine.
- The result carries the state, the batches, the rounds, a load ledger and the digests.

## Next

- [Exact fracture performance](exact-fracture-performance.md): how the engine stays fast on 10^5 members.
- [Network fracture](network-fracture.md): the same cascade on a network of cables, struts and springs.
