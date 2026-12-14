# Network fracture

This page explains the fracture cascade on a network: members that break, the load that moves to the members
left, and the members that are taken out because they can no longer carry anything. Read it when you run
`samya.solve_fracture(model, NetworkScenario(...))` and need to know what each round did and what every field of
the result means.

It builds on two pages: the [exact bundle cascade](exact-fracture.md) (the same protocol on parallel members)
and [network equilibrium](network-equilibrium.md) (the solver each round calls). The beginner version is
[break it: pruned versus fractured](../mechanics/05-network-fracture.md).

## In one picture

![Three drawings of the hanger network: a weight hangs from joint A; cables a and b run up to supports S1 and S2, and a third path runs from A through joint X (cable d) to support S3 (cable c). Strengths: a and b 65 N, c 25 N, d 200 N. At 100 N, round 1: a and b carry 44.12 N, c carries 26.50 N, more than 25, and breaks; d is pruned as dangling; the solve converged. At 100 N, round 2: a and b carry 60.00 N and hold; the solve is underdetermined; the run ends in equilibrium. At 115 N, round 2: a and b carry 68.99 N, more than 65, and both break; the run ends in no_load_path. A legend separates fractured members (in removed and removed_batches) from pruned ones (carry no force, listed apart, never broken).](../assets/figures/mech-network-fracture.svg)

<!-- explainer: mech/fracture-sequence -->

## The words on this page

- A **network** is nodes joined by members, in one, two or three dimensions. Some nodes are **supports**
  (held fixed); loads act on nodes. Each member follows a **law**: a **cable** pulls but goes slack when pushed,
  a **strut** pushes but goes slack when pulled, a **spring** does both.
- The **signed force** `T` of a member is positive in tension (pulling) and negative in compression (pushing).
- The **working force** is what is compared with the strength: `T` for a cable, `−T` for a strut, `|T|` for a
  spring. A member with no strength is never overloaded.
- The **threshold band** (`threshold_band_N`) is a small width around the strength. Network forces are
  floating-point numbers, so a working force within the band of the strength counts as exactly at it. By
  default the band is the convergence threshold of the equilibrium solve (1.01e-07 N in the examples here).
- A member is **at threshold** when its working force is within the band of its strength. Under the `strict`
  rule (the default) it survives; under `inclusive` it breaks. Each round marks it with `at_threshold`.
- **Fractured** members are removed because they were overloaded. **Pruned** members are removed because,
  after the fracture, they can carry no force at all. The two are recorded apart.

## The cascade, round by round

1. **Solve** equilibrium of the members present, starting from the positions the previous round ended at
   (a **warm start**: the first round starts from the model's positions).
2. If the solve ends `converged` or `underdetermined`, equilibrium is established: **measure** every present
   member's working force against its strength, and **record** the round.
3. **Remove** members by the protocol. If nothing is overloaded, the run ends in `equilibrium`.
4. **Prune** members that can no longer carry force (below), then go back to step 1. If no member is left, the
   run ends in `no_load_path`.

If a solve ends `no_load_path` (a loaded part has no support), the run ends `no_load_path`. If it ends
`resource_limited`, or the `max_equilibrium_solves` budget runs out, the run ends `resource_limited` and no
fracture is claimed from the unsolved state.

### Protocols

- `batch` (the default): every overloaded member breaks in the round.
- `sequential_largest_overload`: only the member with the largest overload (`working force − strength`)
  breaks; overloads within the threshold band of the largest count as tied, and ties go to the smallest ID.

On the hanger at 115 N, batch removes `[['c'], ['a', 'b']]` in two rounds; sequential removes
`[['c'], ['a'], ['b']]` in three (runs done for this page).

### Pruning

After a round's removals, two kinds of member are taken out before the next solve:

- `dangling`: a member whose end node is free, unloaded and joined by no other present member. Equilibrium at
  that node forces its force to zero. In the hanger, once `c` breaks, `X` hangs only on `d`, so `d` is dangling.
- `unsupported_part`: every member of a connected part that has no support and no load.

A loaded part with no support is not pruned: the next solve reports it as `no_load_path`. Pruning never runs
before the first round. The full rules are in [network equilibrium](network-equilibrium.md#pruning-between-rounds).

## A worked example

The hanger: a weight hangs from A, held by cables a and b and by the path d then c through X. Each cable
stretches 5,000 N per metre.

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

Reading it:

- **90 N**: no cable is overloaded (c carries 23.85 N of its 25), so round 1 removes nothing and the state is
  `equilibrium`.
- **100 N**: c carries 26.50 N, more than 25, and breaks (`!` marks `overloaded`). With c gone, X hangs on d
  alone, so d is pruned as `dangling`: it is not in `removed_batches` and not in `surviving`. In round 2 a and b
  carry 60.00 N each and hold. The state is `equilibrium`.
- **115 N**: the same first round, then a and b carry 68.99 N, more than 65, and both break. Nothing is left:
  `no_load_path`, with the whole load unmet.

Round 2's solve reports `underdetermined`, not `converged`. That is the node X: after c and d are gone it has no
member, so its position is not fixed by anything. The cascade accepts `underdetermined` as an established
equilibrium (every present member's force is still determined), so the final state is `equilibrium`. Read
the round's `equilibrium.status` when you want to know about such leftover nodes.

## The result (`samya.network-fracture-result/1`)

`solve_fracture` with a `NetworkScenario` returns a `NetworkFractureResult`. Every field below is checked
against a real run of the hanger at 100 N.

| Field | What it holds |
|---|---|
| `state` | `equilibrium`, `no_load_path` or `resource_limited` (a plain string). |
| `removed_batches` | Fractured members per round: `(('c',),)`. Pruned members never appear here. |
| `surviving` | Members present at the end: `('a', 'b')`. `()` after `no_load_path`; `None` after `resource_limited`. |
| `reactions_N` | Final reaction per support, `{"S1": [-33.17…, 50.00…], "S2": [33.17…, 50.00…], "S3": [-0.0, -0.0]}`; `{}` after `no_load_path`; `None` after `resource_limited`. |
| `rounds` | One `NetworkRound` per established equilibrium (below). |
| `ledger` | `applied_load_sum_N` (the vector sum of the loads, `[0.0, -100.0]`), `final_reaction_sum_N`, `unmet_load_N`, `prescribed_nodes`, `rounds_balance_load`. |
| `diagnostics` | `backend` (`newton_cg`), `equilibrium_solves`, `max_equilibrium_solves`, `newton_iterations` and `linear_iterations` summed over rounds, `threshold_band_N`. After a stop: `reason`, `pending_active`, and, when the solver stopped, `last_solve`, `backend_iterations`, `last_residual_N`. |
| `protocol`, `overload_rule`, `record` | The settings used. |
| `model_id`, `scenario_id`, `input_sha256`, `result_sha256` | Identity and digests. The JSON also has `model_sha256`, `scenario_sha256`, `arithmetic` (`binary64`, `tolerance_N`, `threshold_band_N`), `assumptions`, `solver` and `units`. |

Each `NetworkRound` has:

| Field | What it holds |
|---|---|
| `round` | 1, 2, … |
| `active` | The members present in this round (absent in the `events` record). |
| `members` | Per member: `id`, `force_N` (signed), `strength_N`, `overloaded`, `at_threshold`. All present members in `full`; the overloaded ones in `summary`; the removed ones in `events`. |
| `removed` | The members fractured in this round. |
| `pruned` | `{"id", "reason"}` per member pruned after this round, in pruning order; `()` when nothing was pruned (the key is then absent from the JSON). |
| `equilibrium` | The round's solve: `status`, `newton_iterations`, `linear_iterations`, `free_residual_inf_N`. |
| `reactions_N` | The support reactions in this round's equilibrium. |
| `overloaded_count` | The number overloaded (only in the `events` record). |

### The ledger

`unmet_load_N` is `[0.0, 0.0]` after `equilibrium` and equal to the applied load vector after `no_load_path`
(`[0.0, -115.0]` at 115 N: the vector, with its sign, not a magnitude). It is `None` after `resource_limited`.
`rounds_balance_load` is true when, in every round, the reactions balance the applied load within the
convergence threshold times the number of nodes.

## States and what each asks you to do

| State | When | What to do |
|---|---|---|
| `equilibrium` | A round removed nothing. | Read `surviving` and `reactions_N`. Check each round's `equilibrium.status` if `underdetermined` matters to you. |
| `no_load_path` | No member is left, or a solve found a loaded part with no support. | The load cannot be carried; `unmet_load_N` is the applied load. `removed_batches` gives the order of failure. |
| `resource_limited` | The `max_equilibrium_solves` budget ran out, or a solve hit its Newton or line-search limit. | `surviving`, `reactions_N` and `unmet_load_N` are `None`. Read `diagnostics.reason` and `pending_active`; raise the budget (`max_equilibrium_solves`, `SolverSettings`) or accept the partial history. |

With `max_equilibrium_solves=1` the hanger at 100 N ends `resource_limited` after one round, with
`pending_active ['a', 'b']` (d was already pruned) and the reason "equilibrium solve budget exhausted before
equilibrium was established for the active set" (a run done for this page).

## Common mistakes

- **Reading a pruned member as broken.** `pruned` and `removed` are different lists; only `removed` is fracture.
- **Expecting bit-identical digests across machines.** Network forces are floating point: the same inputs give
  the same document on one platform at any thread count, but not across CPU architectures. Compare forces with
  a tolerance, not digests, across machines.
- **A convergence rule of zero.** `Tolerance(0, 0, …)` is refused with `validation.domain`: a floating-point
  solve never reaches exactly zero.
- **Taking `underdetermined` in a round as a failure.** It means some node is not fixed (often one left with no
  members); the forces of the present members are still determined.
- **Giving a parallel model a `NetworkScenario`.** Parallel bundles run in the [exact engine](exact-fracture.md)
  with a `LoadScenario`.

## Where this applies

Load paths that branch and rejoin: cable nets, hangers and bracing, trusses with a weak member, lattices that
tear. The question is always the same: when one member gives way, where does its load go, and does the next
member hold? The [load redistribution page](../applications/load-redistribution.md) works a case with
four hangers, and the [elastic experiment](../guides/elastic-experiment.md) runs the cascade on a whole lattice.

## What you learned

- Each round solves equilibrium (warm-started), measures working forces against strengths, removes members by
  the protocol and prunes members that can carry nothing.
- Fractured members are in `removed_batches`; pruned ones are listed apart with a reason.
- The threshold band decides forces within rounding of the strength: strict keeps them, inclusive breaks them.
- The ledger says how much load is unmet; `resource_limited` never claims fracture from an unsolved state.

## Next

- [Network equilibrium](network-equilibrium.md): the solver behind each round, its statuses and its result.
- [The elastic experiment](../guides/elastic-experiment.md): a cascade on a lattice that carries data.
