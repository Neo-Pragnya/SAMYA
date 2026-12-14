# Where this applies: when one of several parallel supports fails

When several supports share one load and one of them fails, its share moves to the others. This page shows how
to ask SAMYA, with exact arithmetic, whether the others can take it, or whether the failure spreads until
nothing is left.

The example is a walkway hung from four hangers. The same question comes up wherever several parallel paths
share a load: cables, bolts, columns, pumps, servers behind a load balancer. The walkway, its hangers and every
number on this page are synthetic.

## In one picture

![A rope of three strands A, B and C (stiffness 10 N/m each, strengths 3, 5 and 8 N) carries a load of 10.5 N that stays the same while strands break. In round 1 all three carry 7/2 N each and A snaps; in round 2 the two left carry 21/4 N each and B snaps; in round 3 C carries all 21/2 N and snaps. The final state is no_load_path: nothing survives and the whole 21/2 N is unmet.](../assets/figures/mech-bundle-cascade.svg)

This picture is the rope from the [mechanics pages](../mechanics/01-a-rope-of-strands.md): when one strand breaks,
the same load is shared by fewer strands, each carries more, and the next weakest may break in turn. That chain
of breaks is a **cascade**. The walkway below works the same way, with four hangers instead of three strands.

## The words first

- A **parallel support** is one of several members that all carry the same load side by side and all stretch by
  the same amount. Here, each hanger runs from the ceiling to the walkway.
- **Stiffness** is how much force a member takes per metre of stretch. A hanger of 300,000 N/m carries 3,000 N
  when stretched by 1 cm.
- **Strength** is the force above which a member breaks. Here a hanger breaks when its force is strictly above
  its strength; exactly at its strength it holds (the **strict** rule).
- **Load redistribution** is what happens after a member fails: the load it carried is shared by the members
  left.
- A **round** is one step of the cascade: share the load, find the members that are overloaded, remove them.
- **Force control** holds the load fixed, like a weight hanging freely. **Extension control** holds the stretch
  fixed, like a walkway resting on a jack that keeps its height.

## How the load is shared

Parallel members stretch by the same amount, so each carries a share of the load in proportion to its stiffness.
The four hangers have stiffnesses 300,000, 300,000, 200,000 and 200,000 N/m, so H1 and H2 each take 3 parts in
10 and H3 and H4 each take 2 parts in 10. Under 18,000 N that is 5,400, 5,400, 3,600 and 3,600 N: the first line
of the output below.

```mermaid
flowchart TD
  W["walkway load"] --> H1["H1<br/>300,000 N/m<br/>breaks above 6,000 N"]
  W --> H2["H2<br/>300,000 N/m<br/>breaks above 7,500 N"]
  W --> H3["H3<br/>200,000 N/m<br/>breaks above 5,000 N"]
  W --> H4["H4<br/>200,000 N/m<br/>breaks above 6,000 N"]
```

Equal load sharing is the special case where every member has the same stiffness. Here they differ, so the
stiffer hangers take more, and a stiff hanger with a low rating (H1) is the first to reach its limit.

## The four questions

[`examples/mechanics/load_redistribution.py`](../../examples/mechanics/load_redistribution.py) asks four
questions, each answered by a real run:

1. At the normal load of 18,000 N, what does each hanger carry?
2. If H1 is taken away (it failed, or it is out for repair), does the rest hold the same load?
3. How close to a cascade is the full set? Exactly 20,000 N, then half a newton more.
4. The same overload, but the walkway sits on a jack that holds its height instead of hanging freely.

<!-- include: examples/mechanics/load_redistribution.py -->
```python
"""When one of several parallel supports fails, where does its load go, and does anything else fail?

A walkway is hung from four hangers H1..H4 that share its weight. The stiffer a hanger, the larger its share:
H1 and H2 stretch 300,000 N per metre, H3 and H4 200,000 N per metre. They are rated to break above 6,000,
7,500, 5,000 and 6,000 N. The numbers are synthetic. Four questions, each answered by a real run:

1. At the normal load of 18,000 N, what does each hanger carry?
2. If H1 is taken away (it failed, or it is out for repair), does the rest hold the same load?
3. How close to a cascade is the full set? Exactly 20,000 N, then half a newton more.
4. The same overload, but the walkway sits on a jack that holds its height instead of hanging freely.

    python load_redistribution.py
"""

from fractions import Fraction

import samya

STIFFNESS = {"H1": 300000, "H2": 300000, "H3": 200000, "H4": 200000}
STRENGTH = {"H1": 6000, "H2": 7500, "H3": 5000, "H4": 6000}


def newtons(value: Fraction) -> str:
    """An exact force as a decimal when it has one (6000.15), otherwise as a fraction (54000/7 ~ 7714.3)."""
    scaled = value * 10**6
    if scaled.denominator == 1:
        whole, part = divmod(int(scaled), 10**6)
        return f"{whole}.{part:06d}".rstrip("0").rstrip(".")
    return f"{value} ~ {float(value):.1f}"


def walkway(names: tuple[str, ...]) -> samya.ElasticModel:
    return samya.ElasticModel.parallel(
        "walkway",
        tuple(samya.Member(id=n, stiffness=STIFFNESS[n], strength=STRENGTH[n]) for n in names),
    )


def report(title: str, model: samya.ElasticModel, control: samya.Control) -> None:
    result = samya.solve_fracture(model, samya.LoadScenario(scenario_id="walkway", control=control))
    print(title)
    for rnd in result.rounds:
        shares = ", ".join(
            f"{m.id} {newtons(m.force_n)}{' (breaks)' if m.overloaded else ''}" for m in rnd.members
        )
        print(f"  round {rnd.round}: {shares}")
    print(
        f"  -> {result.state.value}; surviving {list(result.surviving or ())};"
        f" the supports carry "
        f"{'nothing' if result.reaction_n is None else newtons(result.reaction_n)} N"
    )


ALL = ("H1", "H2", "H3", "H4")
report("1. normal load, 18000 N, all four hangers:", walkway(ALL), samya.Control.force("18000"))
report(
    "2. normal load, 18000 N, H1 missing:",
    walkway(("H2", "H3", "H4")),
    samya.Control.force("18000"),
)
report(
    "   a lighter load, 14000 N, H1 missing:",
    walkway(("H2", "H3", "H4")),
    samya.Control.force("14000"),
)
report("3. exactly 20000 N, all four:", walkway(ALL), samya.Control.force("20000"))
report("   20000.5 N, all four:", walkway(ALL), samya.Control.force("20000.5"))
report(
    "4. on a jack, held at the stretch of 20000.5 N (0.0200005 m):",
    walkway(ALL),
    samya.Control.extension("0.0200005"),
)
```

- `walkway(names)` builds an `ElasticModel.parallel` from the hangers named, each a `samya.Member` with its
  stiffness and strength. Leaving H1 out of the names is how question 2 removes it.
- `samya.Control.force("18000")` holds the load at 18,000 N. `samya.Control.extension("0.0200005")` holds the
  stretch at 0.0200005 m instead. The values are strings so they are exact.
- `samya.solve_fracture(model, samya.LoadScenario(...))` runs the cascade with exact fractions and returns every
  round.
- `newtons(...)` prints an exact force as a decimal when it has one, otherwise as a fraction with its
  approximate value, for example `54000/7 ~ 7714.3`.

## The answers

<!-- include: examples/mechanics/expected/load_redistribution.txt -->
```text
1. normal load, 18000 N, all four hangers:
  round 1: H1 5400, H2 5400, H3 3600, H4 3600
  -> equilibrium; surviving ['H1', 'H2', 'H3', 'H4']; the supports carry 18000 N
2. normal load, 18000 N, H1 missing:
  round 1: H2 54000/7 ~ 7714.3 (breaks), H3 36000/7 ~ 5142.9 (breaks), H4 36000/7 ~ 5142.9
  round 2: H4 18000 (breaks)
  -> no_load_path; surviving []; the supports carry 0 N
   a lighter load, 14000 N, H1 missing:
  round 1: H2 6000, H3 4000, H4 4000
  -> equilibrium; surviving ['H2', 'H3', 'H4']; the supports carry 14000 N
3. exactly 20000 N, all four:
  round 1: H1 6000, H2 6000, H3 4000, H4 4000
  -> equilibrium; surviving ['H1', 'H2', 'H3', 'H4']; the supports carry 20000 N
   20000.5 N, all four:
  round 1: H1 6000.15 (breaks), H2 6000.15, H3 4000.1, H4 4000.1
  round 2: H2 120003/14 ~ 8571.6 (breaks), H3 40001/7 ~ 5714.4 (breaks), H4 40001/7 ~ 5714.4
  round 3: H4 20000.5 (breaks)
  -> no_load_path; surviving []; the supports carry 0 N
4. on a jack, held at the stretch of 20000.5 N (0.0200005 m):
  round 1: H1 6000.15 (breaks), H2 6000.15, H3 4000.1, H4 4000.1
  round 2: H2 6000.15, H3 4000.1, H4 4000.1
  -> equilibrium; surviving ['H2', 'H3', 'H4']; the supports carry 14000.35 N
```

### 1. The normal load holds

`round 1: H1 5400, H2 5400, H3 3600, H4 3600` and `-> equilibrium`: every hanger is under its rating, so nothing
breaks, and the supports carry the whole 18,000 N. The closest to its limit is H1, at 5,400 of 6,000 N.

### 2. Losing one hanger at the normal load collapses all of them

Without H1, three hangers share 18,000 N with stiffnesses 3 : 2 : 2. H2 gets 3/7 of the load,
`54000/7 ~ 7714.3` N, above its 7,500. H3 gets 2/7, `36000/7 ~ 5142.9` N, above its 5,000. Both break in the same
round. In round 2 the whole 18,000 N falls on H4, rated 6,000, and it breaks too. The state is `no_load_path`:
nothing is left and the supports carry 0 N.

The arithmetic is exact. `54000/7` is the force, not a rounded decimal, so the comparison with 7,500 cannot be
decided by rounding.

At 14,000 N the same three hangers hold: `H2 6000, H3 4000, H4 4000`, every one under its rating. So with H1
out, the walkway is safe at 14,000 N and not at 18,000 N. The limit is somewhere between; a run at a load in
between answers that.

### 3. The full set is on a knife-edge at 20,000 N

At exactly 20,000 N, H1 carries exactly 6,000 N: its rating. Under the strict rule a member at exactly its
strength holds, so `-> equilibrium`. At 20,000.5 N, H1 carries `6000.15` N and breaks. Its share moves to the
other three, `H2 120003/14 ~ 8571.6` and `H3 40001/7 ~ 5714.4` break, then H4 carries all `20000.5` N and breaks.
Half a newton, one part in 40,000, separates "everything holds" from "everything falls".

That is the useful number for the full set: its limit is 20,000 N, and it is set by H1, not by the strongest
hanger. Above that limit nothing stops the cascade, because each break makes the next more likely.

### 4. On a jack, the failure stops

The same overload under extension control: the walkway is held at the stretch it would have under 20,000.5 N,
0.0200005 m. In round 1 H1 again carries `6000.15` N and breaks. But now the stretch stays the same, so the
others do not take H1's share; their forces stay at `H2 6000.15, H3 4000.1, H4 4000.1`, all under their
ratings. The state is `equilibrium` with H2, H3 and H4 surviving, and the supports carry `14000.35` N: the
20,000.5 N minus H1's 6,000.15.

The difference between questions 3 and 4 is what holds the walkway. A freely hanging weight keeps pulling with
the same force after a failure, so the load moves to the survivors. A support that holds position (a jack, a
stiff frame, a prop) gives up the failed share instead.

## Reading a result

| Field | In the output | What it tells you |
|---|---|---|
| `result.rounds` | `round 1: ...`, `round 2: ...` | Every round: what each member carried and which ones broke. |
| `m.force_n`, `m.overloaded` | `H2 54000/7 ~ 7714.3 (breaks)` | The exact force, and whether it was above the strength. |
| `result.state` | `equilibrium`, `no_load_path` | Whether the survivors hold the load (`equilibrium`) or nothing is left (`no_load_path`). A third state, `resource_limited`, means a budget ran out first ([limits](../mechanics/09-limits.md)). |
| `result.surviving` | `['H2', 'H3', 'H4']` | The members left at the end. |
| `result.reaction_n` | `the supports carry 14000.35 N` | The load the supports carry at the end. Under force control it is the whole load or 0; under extension control it is whatever the survivors carry at the held stretch. |

## What a team would do with the answers

- **Rate the system by its weakest share, not its strongest member.** The full set's limit, 20,000 N, comes from
  H1. Raising H2's rating would not change it.
- **Plan maintenance with the reduced set.** With one hanger out, the walkway must be limited to a lower load.
  14,000 N holds and 18,000 N does not; a run at loads in between finds the limit for the plan.
- **Know the margin.** At the normal 18,000 N the full set has 2,000 N to spare (10 %). That is a statement about
  the model, and it is exact.
- **Prefer supports that hold position where a failure must not spread.** Question 4 shows the same failure
  stopping at one member when the walkway is held at its height.
- **Run the cascade for every single failure.** Removing each hanger in turn, at the design load, shows which
  loss the system survives and which it does not.

## What the model leaves out

The exact parallel model answers one static question precisely. It does not include:

- **Dynamics.** A real hanger that snaps drops its load suddenly, and the jolt can briefly push the others above
  the static force shown here.
- **Recoil.** A broken cable whipping into its neighbours is not modelled.
- **Different rest lengths and slack.** Every hanger here starts taut and stretches by the same amount. A hanger
  that is slightly long carries nothing until the others have stretched to take up its slack.
- **Geometry.** Hangers at different angles, or a walkway that tilts when one side loses a hanger, need a network
  model ([network fracture](../mechanics/05-network-fracture.md)).
- **Uncertainty.** Each strength is one exact number. A real rating is a range; run the cascade at its ends.

## What you learned

- Parallel supports share a load in proportion to their stiffness.
- When one fails under a fixed load, its share moves to the others, and they may fail in turn: here losing H1 at
  18,000 N brings down all four.
- The full set holds exactly 20,000 N and collapses at 20,000.5 N; SAMYA's exact arithmetic decides that tie
  without rounding.
- Holding the stretch instead of the load stops the cascade after the first failure.

## Next

The exact engine behind this page is explained from the start in [a rope made of
strands](../mechanics/01-a-rope-of-strands.md) and [your first fracture](../mechanics/02-first-fracture.md), and in
reference form in [exact fracture](../concepts/exact-fracture.md).
