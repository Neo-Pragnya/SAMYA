# 5. Break it: network fracture, pruned versus fractured

This page runs a fracture cascade on a small network of cables: a weight hangs from a joint, the weakest cable
snaps, and the rest either hold or follow. It shows the one idea that makes network cascades different from the
rope of [page 1](01-a-rope-of-strands.md): a member can stop carrying load without breaking, and SAMYA records
those two things separately, as **fractured** and **pruned**.

You need [page 1](01-a-rope-of-strands.md) (cascades and rounds) and [page 4](04-solve-a-truss.md) (network
results and statuses), and about fifteen minutes.

## In one picture

![Three panels of real runs of the hanger network: supports S1, S2 and S3 along the top, joint X below S3 and joint A at the bottom, where the weight hangs. Cables a and b run from S1 and S2 down to A; cable c from S3 to X; cable d from X to A. Panel 1, 100 N, round 1: c carries 26.50 N against a strength of 25 N and fractures (drawn broken in red); d is pruned as dangling (drawn dotted in grey). Panel 2, 100 N, round 2: a and b carry 60.00 N each against 65 N and hold; the state is equilibrium. Panel 3, 115 N, round 2: a and b carry 68.99 N each, fracture, and the state is no_load_path.](../assets/figures/mech-network-fracture.svg)

A weight hangs from joint `A`. Two long cables, `a` and `b`, run up from `A` to the supports `S1` and `S2`. A
second path runs straight up: cable `d` from `A` to joint `X`, then cable `c` from `X` to the support `S3`.
All four cables stretch 5,000 N per metre. Their strengths are 65 N for `a` and `b`, 25 N for `c`, and 200 N for
`d`: the middle path is strong at the bottom and weak at the top.

- **100 N, round 1**: the middle path carries 26.50 N. Cable `c` can hold only 25 N, so it **fractures**:
  it breaks. Cable `d` is now attached to `X`, which hangs from nothing else. `d` can no longer carry any
  force, so SAMYA **prunes** it: takes it out before the next round. `d` did not break; its strength of 200 N
  was never reached.
- **100 N, round 2**: `a` and `b` share the whole weight, 60.00 N each, below their 65 N. Nothing else breaks.
  The state is `equilibrium`.
- **115 N**: the same first round happens, then `a` and `b` carry 68.99 N each, above 65 N. Both fracture.
  Nothing is left between the weight and the supports: `no_load_path`.

Step through the three weights yourself. Each step is one round: the forces measured before anything is removed,
what fractures, and what is pruned.

<!-- explainer: mech/fracture-sequence -->

## The words you need

- A member **fractures** when its working force passes its strength, as in the rope. It is listed in the round's
  `removed` and in `removed_batches`.
- A member is **pruned** when, after a round's fractures, it can no longer carry any force whatever the load.
  It is taken out quietly before the next solve so the solver does not have to deal with a part that has no
  stiffness left. It is listed in the round's `pruned`, with a reason, and never in `removed` or
  `removed_batches`.
- The **working force** is the force compared with the strength: the tension of a cable, the push of a strut,
  and the size of the force (either sign) for a spring.
- **Dangling** is the pruning reason for a member whose far end is a free node with no load and no other member:
  a cable tied to nothing at one end. Equilibrium at that loose end forces its force to zero.
- **Unsupported part** is the other pruning reason: every member of a connected group that touches no support
  and carries no load. The whole group is floating and empty, so it can carry nothing.

## The hanger in code

[`examples/mechanics/network_fracture.py`](../../examples/mechanics/network_fracture.py) builds the hanger and
hangs three weights from it:

<!-- include: examples/mechanics/network_fracture.py -->
```python
"""Break a small network: one cable snaps, a second is pruned (it can no longer carry anything), and the rest
either holds or follows.

A weight hangs from the joint A. Cables a and b run up to the supports S1 and S2; a third path runs from A up
through the joint X (cable d) to the support S3 (cable c). Cable c is the weakest (25 N). Each cable
stretches 5,000 N per metre. Forces are floating-point and printed to two decimals.

    python network_fracture.py
"""

import math

import samya

positions = {
    "S1": (0.0, 3.0),
    "S2": (4.0, 3.0),
    "S3": (2.0, 3.0),
    "X": (2.0, 1.5),
    "A": (2.0, 0.0),
}
cables = (
    ("a", "S1", "A", 65.0),
    ("b", "S2", "A", 65.0),
    ("c", "S3", "X", 25.0),
    ("d", "X", "A", 200.0),
)
hanger = samya.ElasticModel(
    model_id="hanger",
    topology=samya.Topology.NETWORK,
    dimension=2,
    nodes=tuple(samya.Node(name, xy) for name, xy in positions.items()),
    supports=("S1", "S2", "S3"),
    members=tuple(
        samya.Member(
            name,
            stiffness=5000.0,
            strength=strength,
            law=samya.MemberLaw.CABLE,
            from_node=start,
            to_node=end,
            rest_length=math.dist(positions[start], positions[end]),
        )
        for name, start, end, strength in cables
    ),
)
tolerance = samya.Tolerance(absolute_n=1e-9, relative=1e-9, reference_force_n=100.0)

for weight in (90.0, 100.0, 115.0):
    scenario = samya.NetworkScenario(
        f"hang-{weight:g}", tolerance, loads=(samya.NetworkLoad("A", (0.0, -weight)),)
    )
    r = samya.solve_fracture(hanger, scenario)
    print(f"weight {weight:g} N: {r.state}")
    for rnd in r.rounds:
        forces = ", ".join(
            f"{m['id']} {m['force_N']:.2f}{'!' if m['overloaded'] else ''}" for m in rnd.members
        )
        print(f"  round {rnd.round} ({rnd.equilibrium['status']}): {forces}")
        print(
            f"    removed: {list(rnd.removed)}  pruned: {[(p['id'], p['reason']) for p in rnd.pruned]}"
        )
    print(f"  removed_batches: {[list(b) for b in r.removed_batches]}")
    print(f"  surviving: {list(r.surviving or ())}")
    print(f"  unmet load: {r.ledger['unmet_load_N']} N")
```

What is new compared with the truss:

- Each `Member` now has a `strength`. On a network model the strength may be a Python float, because network
  arithmetic is floating point anyway.
- `rest_length=math.dist(...)` makes every cable exactly as long as the distance between its nodes, so the
  cables start just taut, carrying nothing.
- The same function as for the rope, `samya.solve_fracture`, runs the cascade. Given a `NetworkScenario` it
  returns a `NetworkFractureResult`.

It prints:

<!-- include: examples/mechanics/expected/network_fracture.txt -->
```text
weight 90 N: equilibrium
  round 1 (converged): a 39.71, b 39.71, c 23.85, d 23.85
    removed: []  pruned: []
  removed_batches: []
  surviving: ['a', 'b', 'c', 'd']
  unmet load: [0.0, 0.0] N
weight 100 N: equilibrium
  round 1 (converged): a 44.12, b 44.12, c 26.50!, d 26.50
    removed: ['c']  pruned: [('d', 'dangling')]
  round 2 (underdetermined): a 60.00, b 60.00
    removed: []  pruned: []
  removed_batches: [['c']]
  surviving: ['a', 'b']
  unmet load: [0.0, 0.0] N
weight 115 N: no_load_path
  round 1 (converged): a 50.73, b 50.73, c 30.47!, d 30.47
    removed: ['c']  pruned: [('d', 'dangling')]
  round 2 (underdetermined): a 68.99!, b 68.99!
    removed: ['a', 'b']  pruned: []
  removed_batches: [['c'], ['a', 'b']]
  surviving: []
  unmet load: [0.0, -115.0] N
```

Read the 100 N run line by line:

| Printed | Field | What it means |
|---|---|---|
| `weight 100 N: equilibrium` | `r.state` | The cascade ended with the survivors carrying the weight. |
| `round 1 (converged)` | `rnd.equilibrium["status"]` | The round's equilibrium solve converged, so its forces are trustworthy. |
| `a 44.12, b 44.12` | `rnd.members[i]["force_N"]` | The two long cables carry 44.12 N each. |
| `c 26.50!, d 26.50` | `force_N`, `overloaded` | The middle path carries 26.50 N through both of its cables (they hang in a straight line, so the same force runs through both). The `!` marks `overloaded`: `c` is above its 25 N. `d` carries the same force but its strength is 200 N. |
| `removed: ['c']` | `rnd.removed` | `c` fractures at the end of round 1. |
| `pruned: [('d', 'dangling')]` | `rnd.pruned` | `d` is taken out because its upper end, `X`, now holds nothing else. |
| `round 2 (underdetermined)` | `rnd.equilibrium["status"]` | Explained in the next section. |
| `a 60.00, b 60.00` | `force_N` | `a` and `b` now carry the whole 100 N between them. |
| `removed_batches: [['c']]` | `r.removed_batches` | Only `c` fractured. `d` is not here: it was pruned, not broken. |
| `surviving: ['a', 'b']` | `r.surviving` | `d` is not here either. A pruned member neither broke nor survives. |
| `unmet load: [0.0, 0.0] N` | `r.ledger["unmet_load_N"]` | All of the weight reaches the supports. |

In the 115 N run, round 1 is the same story at a higher load (`c` at 30.47 N fractures, `d` is pruned).
In round 2, `a` and `b` carry 68.99 N each, above their 65 N, so both are marked `!` and both fracture in the
same round, because the protocol is `batch`. The ledger's `unmet_load_N` is `[0.0, -115.0]`: the whole weight,
pointing down, has no path to a support.

## Why round 2 says underdetermined

After round 1, joint `X` has no cables left: `c` fractured and `d` was pruned. `X` is a free node with nothing
attached and nothing pushing on it, so nothing decides where it is. The equilibrium solve of round 2 reports that
honestly as `underdetermined` ([page 4](04-solve-a-truss.md#the-four-statuses)), the same way the truss did when
`R` was free to swing.

That does not make the cascade's answer doubtful. The weight hangs from `A`, and `A` is held by `a` and `b`,
whose forces are fully decided. The cascade's end state is `equilibrium` because no present member is overloaded
and the load reaches the supports. The rule is documented in
[network equilibrium](../concepts/network-equilibrium.md#pruning-between-rounds): nodes left with no members
keep no unique position, so later solves report `underdetermined`. Pruning removes the members that can carry no
force; it does not remove nodes.

So read two levels of status in a network cascade: the **cascade state** (`r.state`), which answers "does it
hold?", and each round's **equilibrium status** (`rnd.equilibrium["status"]`), which says how cleanly that
round's solve went.

## How a network cascade runs

```mermaid
flowchart TD
  S["Start: every member present"] --> E["Solve equilibrium of the present members<br/>(warm-started from the last round)"]
  E --> RL{"Solve ended<br/>resource_limited?"}
  RL -- "yes" --> X["state: resource_limited<br/>no overloads asserted"]
  RL -- "no" --> NL{"Load on a part<br/>with no support?"}
  NL -- "yes" --> N["state: no_load_path"]
  NL -- "no" --> C{"Any working force<br/>above its strength?"}
  C -- "no" --> Q["state: equilibrium"]
  C -- "yes" --> R["Fracture by the protocol<br/>(listed in removed)"]
  R --> P["Prune members that can carry nothing<br/>dangling · unsupported_part<br/>(listed in pruned)"]
  P --> B{"Solve budget left?"}
  B -- "yes" --> E
  B -- "no" --> X
```

Pruning never runs before the first round. A loaded part with no support is never pruned: the next solve reports
it, and the cascade ends `no_load_path`. That is what happens at 115 N: once `a` and `b` fracture, the weight on
`A` hangs from nothing.

## Close to the strength: the threshold band

In the rope, forces were exact fractions, so "force equals strength" was a real tie. Network forces are
floating-point numbers accurate to the tolerance, so a force a hair above its strength might really be equal to
it. SAMYA handles this with a **threshold band**: a working force within `threshold_band_N` of its strength
counts as exactly at it, and the member's `at_threshold` flag is `true`. Then the overload rule decides: under
`strict` a member exactly at its strength survives; under `inclusive` it fractures.

The default band is the tolerance threshold, 1.01e-07 N here, so in the runs above every `at_threshold` is
`false`. To see the band at work, the 100 N run was repeated with `threshold_band_N=2.0` (a band far wider than
you would normally use; the numbers are from those runs, not a committed example). Cable `c`'s 26.50 N is within
2 N of its 25 N strength, so `at_threshold` is `true`:

- with `overload_rule` `strict`, `c` is not overloaded, nothing is removed, and the state is `equilibrium` with
  all four cables;
- with `overload_rule` `inclusive`, `c` is overloaded and fractures, as before.

Set the band to the uncertainty you are willing to call "equal", and choose the rule that says which way a tie
should go for your problem.

## Every field of the result

A `NetworkFractureResult`, with the values of the 100 N run:

| Attribute | Value (100 N) | Meaning |
|---|---|---|
| `state` | `'equilibrium'` | `equilibrium`, `no_load_path` or `resource_limited`. In Python it is a plain string, so the script prints `r.state` directly (the rope's `FractureResult.state` is an enum, printed with `.value`). |
| `removed_batches` | `(('c',),)` | Fractured members, one tuple per round that fractured anything. Pruned members are never here. |
| `surviving` | `('a', 'b')` | Members present at the end. `None` when the state is `resource_limited`. |
| `protocol`, `overload_rule`, `record` | `batch`, `strict`, `full` | The options used. |
| `rounds` | two `NetworkRound`s | The history, below. |
| `reactions_N` | `S1` (-33.17, 50.00), `S2` (33.17, 50.00), `S3` (-0.0, -0.0) | What each support pushes back with at the end. `S3` holds nothing now that `c` is gone; `-0.0` is the floating-point negative zero and equals 0. At 115 N this is empty: no support holds anything. |
| `ledger` | see below | The load bookkeeping. |
| `diagnostics` | backend `newton_cg`, 2 equilibrium solves, 5 Newton and 5 linear iterations in all, no budget, `threshold_band_N` 1.01e-07 | How much work the cascade took. |
| `model_id`, `scenario_id` | `hanger`, `hang-100` | The names you gave. |
| `input_sha256`, `result_sha256` | 64 hex digits each | Fingerprints, as for every result. The result digest of a floating-point cascade is reproducible on one kind of machine, not across processor architectures ([ADR 0002](../adr/0002-network-solver.md)). |

`r.to_dict()` also holds `arithmetic` (`binary64`, with `tolerance_N` and `threshold_band_N`), four
`assumptions` (quasi-static; each round re-solves equilibrium warm-started from the previous round; brittle
rupture; a working force within the threshold band of its strength is treated as equal to it), `model_sha256`,
`scenario_sha256`, `solver` (`samya.fracture.network` and the SAMYA version that ran), `units` and `schema`
(`samya.network-fracture-result/1`).

Each round is a `NetworkRound`:

| Attribute | Round 1 of the 100 N run | Meaning |
|---|---|---|
| `round` | `1` | The round number. |
| `active` | `('a', 'b', 'c', 'd')` | Members present at the start of the round. |
| `members` | four dicts | For each member: `id`, `force_N` (working force), `strength_N`, `overloaded` and `at_threshold`. |
| `equilibrium` | status `converged`, residual 1.8e-12 N, 3 Newton and 3 linear iterations | How the round's solve went. |
| `reactions_N` | `S1` (-24.41, 36.75), `S2` (24.41, 36.75), `S3` (-0.0, 26.50) | The supports during the round, before removals. `S3` holds the 26.50 N of the middle path. |
| `removed` | `('c',)` | Members that fracture at the end of the round. |
| `pruned` | `({'id': 'd', 'reason': 'dangling'},)` | Members pruned after the fractures, in pruning order. Empty when nothing was pruned. |
| `overloaded_count` | `None` | Filled only in the events record. |

### The ledger

| Key | 100 N | 115 N | Meaning |
|---|---|---|---|
| `applied_load_sum_N` | [0.0, -100.0] | [0.0, -115.0] | All loads added up, per direction. |
| `final_reaction_sum_N` | [0.0, 100.00000000513357] | [-0.0, -0.0] | All support reactions at the end. At 100 N it matches the load within the tolerance; at 115 N nothing holds anything. |
| `unmet_load_N` | [0.0, 0.0] | [0.0, -115.0] | The load that does not reach any support, in the load's own direction: at 115 N the whole weight, pointing down. |
| `rounds_balance_load` | `true` | `true` | In every round the reactions balanced the loads. A check, not a choice. |
| `prescribed_nodes` | 0 | 0 | How many nodes had a prescribed displacement. |

### Record modes

The scenario's `record` works as for the rope ([page 2](02-first-fracture.md#record-modes-full-summary-events)).
In runs of the 100 N case with each mode: `full` lists every active member each round; `summary` keeps `active`
but lists only the overloaded members (round 1 lists `c` alone, round 2 lists none); `events` drops `active` and
adds `overloaded_count` (1 in round 1, 0 in round 2). All three keep each round's `equilibrium`, `reactions_N`
and `pruned`.

## The three cascade states

| State | What happened | What it asks you to do |
|---|---|---|
| `equilibrium` | The survivors carry the load and none is overloaded. Rounds may still say `underdetermined` for nodes left with nothing attached. | Read `removed_batches`, `surviving` and `reactions_N`. Check each round's `pruned` to see what stopped carrying load without breaking. |
| `no_load_path` | A loaded part is no longer connected to any support. `unmet_load_N` shows how much load has nowhere to go. | The network cannot carry this load after these failures. Strengthen the members that fractured first, or add another path to a support. |
| `resource_limited` | A round's solve ran out of iterations, or the `max_equilibrium_solves` budget ran out. `surviving`, `final_reaction_sum_N` and `unmet_load_N` are `None`; `diagnostics` gives `pending_active` and a `reason`. The unconverged state's overloads are not asserted. | Raise the budget or the solver's `max_iterations` and run again. In a run of the 100 N case with `max_equilibrium_solves=1`, round 1 fractured `c` and the state was `resource_limited` with `pending_active` `['a', 'b']`. [Page 9](09-limits.md) covers this state. |

## Common mistakes

- **Counting pruned members as broken.** `d` in this example never reached its strength. If you are counting
  failures, count `removed_batches`, not "members missing from `surviving`".
- **Reading a round's `underdetermined` as the cascade's answer.** The answer is `r.state`. A round's equilibrium
  status describes that round's solve.
- **Expecting a member exactly at its strength to break under `strict`.** It does not, and with floating-point
  forces "exactly" means "within `threshold_band_N`". Use `inclusive` if ties should break.
- **Using `r.state.value`.** On a `NetworkFractureResult`, `state` is already a string. On the rope's
  `FractureResult` it is an enum.
- **Giving a network a `LoadScenario`.** `solve_fracture` decides which engine to run by the scenario type; a
  `LoadScenario` on a network model raises `validation.field` ([page 3](03-bundle-to-network.md#common-mistakes)).

## Where this applies

A suspended walkway hung from a roof by several rods, a cable net, the stays of a mast, or a lifting frame with
several slings are networks where losing one member moves its load to others along new angles. The question
"if this sling snaps, does the rest hold, and which parts just go slack?" is this calculation. Pruned members are
the parts that would hang loose after the break: still there, still intact, carrying nothing.
[Where load redistribution applies](../applications/load-redistribution.md) works through a synthetic set of
hangers.

## What you learned

- `solve_fracture(model, NetworkScenario(...))` runs a cascade on a network: solve, find overloaded members,
  fracture them, prune what can carry nothing, solve again.
- Fractured members are in `removed` and `removed_batches`; pruned members are in `pruned` with a reason
  (`dangling` or `unsupported_part`) and in neither list, nor in `surviving`.
- A round can report `underdetermined` because a node was left with nothing attached, while the cascade's state
  is `equilibrium`.
- `threshold_band_N` and `at_threshold` handle forces within floating-point reach of a strength; the overload
  rule decides those ties.
- The ledger's `unmet_load_N` says how much load has no path; `reactions_N` says what each support holds.

## Next

[6. The elastic experiment, start to finish](06-elastic-experiment.md): a generated lattice of springs, crowded
by a cloud of tracer points, with fracture switched on.
