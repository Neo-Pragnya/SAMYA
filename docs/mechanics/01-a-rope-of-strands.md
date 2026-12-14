# 1. A rope made of strands

This page explains the simplest thing SAMYA's mechanics side can calculate: a rope made of a few strands that
share one load, and what happens when the weakest strand breaks. You will see three real runs on one small rope,
read every line they print, and learn the two choices that change how a break spreads: whether the load or the
stretch is held, and whether strands break together or one at a time.

You need no physics for this page and about ten minutes. Words in **bold** are defined where they first appear.

## In one picture

![Three rounds of a real run of the three-cables rope under 10.5 N held constant. Round 1: strands A, B and C each carry 7/2 N; A's strength is 3 N, so A snaps. Round 2: B and C each carry 21/4 N; B's strength is 5 N, so B snaps. Round 3: C carries 21/2 N against a strength of 8 N and snaps. The final chip reads no_load_path: nothing survives and the whole 21/2 N is unmet.](../assets/figures/mech-bundle-cascade.svg)

A rope hangs from a beam. It is made of three **strands**, A, B and C, side by side. At the bottom they are all
fixed to one stiff plate, and a weight of 10.5 newtons hangs from the plate. The picture shows what SAMYA
calculates, one **round** at a time:

- **Round 1**: the three strands share the weight equally, 7/2 N each (3.5 N). Strand A can hold only 3 N, so it
  snaps.
- **Round 2**: the weight is still there, so B and C now share it: 21/4 N each (5.25 N). B can hold 5 N, so it
  snaps.
- **Round 3**: C carries the whole 21/2 N (10.5 N) alone. It can hold 8 N, so it snaps too.

Nothing is left. SAMYA reports the end state as `no_load_path`: there is no longer any path for the weight to
reach the beam. This chain of breaks, each one caused by the one before, is a **cascade**.

Step through the same rope yourself. The explainer replays five real runs, one round per step: three loads, the
same rope held by its stretch instead of its load, and a rope with two equally weak strands broken one at a
time.

<!-- explainer: mech/bundle-cascade -->

## The words you need

A few physical words carry this whole page. Each has a plain meaning.

- A **newton** (N) is a unit of force. A 100 g apple resting in your hand pushes down with about 1 N. The
  weights on this page are a few newtons: small, so the numbers stay readable.
- **Extension** is how far a strand has stretched beyond its unloaded length, in metres (m).
- **Stiffness** says how hard a strand is to stretch: the force needed for each metre of extension, in newtons
  per metre (N/m). Every strand here has stiffness 10 N/m, so a strand stretched by 0.1 m pulls back with
  10 × 0.1 = 1 N. Force grows in a straight line with extension; this straight-line rule is called **linear
  elastic**.
- **Strength** is the largest force a strand can carry. Above it the strand breaks at once and carries nothing
  afterwards. Breaking without first stretching out or weakening is called **brittle**. A, B and C have
  strengths 3 N, 5 N and 8 N.
- **Equilibrium** means balance: everything is at rest, and the forces pulling up on the plate exactly match
  the weight pulling down.
- The **reaction** is the force with which the support (the beam) holds the rope. In equilibrium it equals the
  load the rope carries.
- A **member** is SAMYA's general word for one load-carrying part. In a rope the members are the strands; on
  later pages they are bars and cables. A rope whose members all hang side by side between one support and one
  plate is a **bundle**, or a **parallel** model.

Stiffness and strength are different things. Stiffness says how much a strand stretches under a force;
strength says how much force it survives. Two strands with the same stiffness, as here, always carry the same
force, whatever their strengths.

## Why equal strands share equally

The plate is stiff and does not tilt, so every strand stretches by the same amount. Equal stiffness and equal
stretch mean equal force. With three strands of 10 N/m, the rope as a whole stretches like one spring of
30 N/m, so a weight of 10.5 N stretches it by 10.5 / 30 = 7/20 m (0.35 m), and each strand pulls with
10 × 7/20 = 7/2 N. When a strand breaks, the same weight hangs on fewer strands: the rope becomes softer, the
plate drops further, and each survivor carries more. This rule, every survivor taking an equal share of the
whole load, is called **equal load sharing**. It is exact for a bundle whose plate stays level, which is the
model SAMYA's exact engine solves.

## The rope in code

This is the script behind the three loads. It is in the repository as
[`examples/mechanics/rope_three_strands.py`](../../examples/mechanics/rope_three_strands.py).

<!-- include: examples/mechanics/rope_three_strands.py -->
```python
"""A rope of three strands under three loads: nothing breaks, one strand breaks, all three break.

Three strands (cables) A, B and C hang side by side from one support and hold one rigid plate. Each stretches
10 N per metre (stiffness 10 N/m); they break above 3 N, 5 N and 8 N. The load hangs from the plate and stays
the same while strands break ("force control"). The numbers are the specification's own small fixture.

    python rope_three_strands.py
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

for load in ("9", "9.6", "10.5"):
    scenario = samya.LoadScenario(scenario_id=f"force-{load}", control=samya.Control.force(load))
    result = samya.solve_fracture(rope, scenario)
    broken = " then ".join("+".join(batch) for batch in result.removed_batches) or "nothing"
    print(f"load {load} N: {result.state.value}")
    print(f"  broke:     {broken}")
    print(f"  surviving: {', '.join(result.surviving or ()) or 'none'}")
    print(f"  carried:   {result.reaction_n} N")
```

What each part does:

- `samya.ElasticModel.parallel(...)` is the **model**: what exists. `"three-cables"` is a name you choose. Each
  `samya.Member` is one strand with an `id`, a `stiffness` in N/m and a `strength` in N.
- `samya.LoadScenario(...)` is the **scenario**: what happens to the rope. `samya.Control.force(load)` hangs a
  weight of `load` newtons and keeps it there while strands break.
- `samya.solve_fracture(rope, scenario)` runs the cascade in SAMYA's Rust core and returns a `FractureResult`.

The loads are written as text, `"9.6"`, not as the Python number `9.6`. The exact engine refuses binary
floating-point numbers, because `9.6` in binary is not exactly 9.6; the text `"9.6"` is read as exactly 96/10.
The next section shows why that matters.

It prints:

<!-- include: examples/mechanics/expected/rope_three_strands.txt -->
```text
load 9 N: equilibrium
  broke:     nothing
  surviving: A, B, C
  carried:   9 N
load 9.6 N: equilibrium
  broke:     A
  surviving: B, C
  carried:   48/5 N
load 10.5 N: no_load_path
  broke:     A then B then C
  surviving: none
  carried:   0 N
```

Read it line by line:

| Printed | Field | What it means |
|---|---|---|
| `load 9 N: equilibrium` | `result.state` | The rope holds 9 N. Each strand carries 3 N; A's strength is exactly 3 N, and a strand breaks only when its force is *above* its strength, so A holds. |
| `broke: nothing` | `result.removed_batches` | No strand was removed. |
| `surviving: A, B, C` | `result.surviving` | All three strands are still there. |
| `carried: 9 N` | `result.reaction_n` | The beam holds the full 9 N. |
| `load 9.6 N: equilibrium` | `result.state` | The rope ends up holding 9.6 N, but not with all its strands. |
| `broke: A` | `result.removed_batches` | At 16/5 N each (3.2 N), A was over its 3 N. Then B and C shared 24/5 N each (4.8 N), which both survive. |
| `surviving: B, C` | `result.surviving` | Two strands carry the load at the end. |
| `carried: 48/5 N` | `result.reaction_n` | 48/5 is exactly 9.6. SAMYA writes exact fractions in lowest terms; it is not a rounding of anything. |
| `load 10.5 N: no_load_path` | `result.state` | Every strand broke. |
| `broke: A then B then C` | `result.removed_batches` | Three rounds, one strand each. "then" separates rounds; a `+` would join strands that broke in the same round. |
| `surviving: none` | `result.surviving` | Nothing is left. |
| `carried: 0 N` | `result.reaction_n` | The beam holds nothing: the weight has fallen. |

## Why exact fractions

At 9 N strand A carries exactly 3 N against a strength of exactly 3 N. Whether it breaks depends on a tie.
In binary floating-point arithmetic, the kind most programs use, a force computed as 9 / 3 might come out a
hair above or below 3, and the answer to "does A break?" would depend on rounding. SAMYA's exact engine does
all the arithmetic with fractions, so the tie is a real tie and the rule decides it: by default
(`overload_rule` `strict`), a member breaks only when its force is greater than its strength. With the other
rule, `inclusive`, a member breaks when its force is greater than or equal to its strength; on the same rope at
9 N that removes A in round 1, after which B and C carry 9/2 N each and hold.

Exact arithmetic also means the same inputs give the same answer, digit for digit, on every machine.

## Hold the load, or hold the stretch

So far the weight stayed on the plate while strands broke. That is **force control**: the load is fixed, so
the survivors must take up the share of every broken strand. The other way to load a rope is **extension
control**: something holds the plate at a fixed position, as a clamp, a jack or a winch does. Then a broken
strand's share is not passed on. The survivors keep their own stretch and their own force, and the support
simply feels less.

[`examples/mechanics/force_vs_extension.py`](../../examples/mechanics/force_vs_extension.py) runs the same rope
both ways (in a clone, run `python force_vs_extension.py` from `examples/mechanics`). The extension, 0.35 m, is exactly the stretch the 10.5 N load causes in round 1, so the first round
is identical.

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

- Under force control the support carries 21/2 N in every round, because the load does not change. The
  survivors' share grows from 7/2 to 21/4 to 21/2 N until nothing is left.
- Under extension control round 1 is the same, and A breaks. In round 2 the plate has not moved, so B and C are
  still stretched by 0.35 m and still carry 7/2 N each. The support now feels 7 N instead of 21/2 N. Nothing
  else is overloaded, so the rope ends in `equilibrium`.

The same first break ends in total collapse under one control and in a stable rope under the other. A real
system is usually somewhere between: a hanging weight is force control, a bolted clamp is close to extension
control. Choose the one that matches how your load is applied.

## Break together, or one at a time

When several strands are overloaded in the same round, should they all break at once? SAMYA offers two
**protocols**. `batch`, the default, removes every overloaded member in the round together.
`sequential_largest_overload` removes only the one whose force is furthest above its strength (the smallest ID
wins a tie), then shares the load again before looking for the next break.

[`examples/mechanics/batch_vs_sequential.py`](../../examples/mechanics/batch_vs_sequential.py) uses a rope with
two equally weak strands (strengths 3, 3 and 8 N) under 9.6 N held constant (run it the same way):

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

- **Batch**: A and B both carry 16/5 N against a strength of 3 N, so both go in round 1. C then carries all
  48/5 N and breaks in round 2. Two equilibrium solves.
- **Sequential**: A and B are tied, so A (the smaller ID) goes first. B and C then carry 24/5 N each; B is still
  over 3 N and goes in round 2. C goes in round 3. Three solves.

Both protocols end the same way by different histories. In a bundle that is always so: under force control a
break only raises the survivors' shares, and under extension control it leaves them unchanged, so a strand that
was overloaded stays overloaded whichever goes first. The histories still differ, and so does the record: the
number of rounds, the batches and the solve count. In a network ([page 5](05-network-fracture.md)), removing one
member can lower the force in another, so the order can matter there. Use `batch` when breaks in one round
really happen together; use `sequential_largest_overload` when you want the most-overloaded part to fail first
and the rest to be judged again.

## How a cascade runs

Every cascade on this page, and on the next eight, follows the same loop.

```mermaid
flowchart TD
  S["Start: every member present"] --> E["Share the load<br/>(solve equilibrium of the present members)"]
  E --> C{"Is any member's force<br/>above its strength?"}
  C -- "no" --> Q["state: equilibrium<br/>the survivors carry the load"]
  C -- "yes" --> R["Remove the overloaded member(s)<br/>by the protocol: batch or sequential"]
  R --> L{"Any member left?"}
  L -- "no" --> N["state: no_load_path<br/>reaction 0, the whole load unmet"]
  L -- "yes" --> B{"Solve budget left?"}
  B -- "yes" --> E
  B -- "no" --> X["state: resource_limited<br/>no decision claimed"]
```

The forces in each round are measured before anything is removed. That is why the record of round 1 shows A
carrying 7/2 N even though A breaks in that round.

## The three end states

| State | When | What to do |
|---|---|---|
| `equilibrium` | The survivors carry the load and none is over its strength. Some members may have broken on the way. | Read `surviving` and `reaction_n`. Check `removed_batches`: an equilibrium after breaks is weaker than it looks. |
| `no_load_path` | Every member was removed. The reaction is 0 and the whole load is unmet. | The load is more than this rope can carry by any route. Lower the load, add members or raise strengths. |
| `resource_limited` | You set a budget of equilibrium solves (`max_equilibrium_solves`) and it ran out before the cascade settled. `surviving` and `reaction_n` are `None`. | Raise the budget. SAMYA does not guess the ending. [Page 9](09-limits.md) shows this state from a real run. |

## Common mistakes

- **Writing a strength as `3.5`.** The exact engine refuses a binary float with `validation.invalid_number` and
  tells you to write `3` or the text `"3.5"`. [Page 2](02-first-fracture.md#common-mistakes) shows the error.
- **Reading `48/5` as an error.** It is exactly 9.6. Every exact quantity in a `FractureResult` is a Python
  `fractions.Fraction`; `float(result.reaction_n)` gives 9.6 if you need a decimal.
- **Expecting the load to fall when a strand breaks.** Under force control it never does; that is what makes a
  cascade possible. If your load really is a fixed position, use `Control.extension`.
- **Confusing stiffness with strength.** Changing a strand's strength changes *when* it breaks, never what it
  carries before it breaks. Changing its stiffness changes how the load is shared.
- **Thinking `equilibrium` means nothing broke.** At 9.6 N the state is `equilibrium` with A gone. Always read
  `removed_batches` too.

## Where this applies

A steel wire rope on a crane is many wires sharing one load; if corrosion weakens one wire, the others take its
share. The same arithmetic describes the bolts in a row that hold a bracket, the fibres in a composite strap, or
the hangers that carry a walkway, where losing one hanger shifts its load onto the rest.
[Where load redistribution applies](../applications/load-redistribution.md) works through a synthetic set of
four hangers with different stiffnesses and strengths, where the shares are no longer equal.

## What you learned

- A bundle is members side by side between one support and one plate. Equal stiffness means equal shares.
- `solve_fracture` repeats: share the load, find the overloaded members, remove them, share again. Each repeat
  is a round, and the chain of breaks is a cascade.
- The state is `equilibrium`, `no_load_path` or `resource_limited`. Read it first, then `removed_batches`,
  `surviving` and `reaction_n`.
- Numbers are exact fractions, so a force exactly equal to a strength is a real tie, decided by the overload
  rule.
- Force control passes a broken member's share on; extension control does not. Batch breaks all overloaded
  members at once; sequential breaks the worst one and looks again.

## Next

[2. Run your first fracture and read the record](02-first-fracture.md): the 10.5 N cascade again, this time
reading every field of the record SAMYA returns, from the command line and from Python.
