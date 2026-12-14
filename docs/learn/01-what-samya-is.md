# 1. What SAMYA is, and when to use it

SAMYA is a Python package that answers one kind of question: when part of a system is lost or overloaded, how
much can the rest carry, and which limit decides the answer? This page explains that question in plain words,
shows one real answer, and helps you decide whether SAMYA fits your problem. It takes about ten minutes.

You need no background for this page. Words in **bold** are defined where they first appear.

## In one picture

![Two real runs of the guide-mirror case. The mirror serves 50 reads/min at most and already carries 35. With 30 reads/min of new demand, 15 are recovered and 15 are unmet: partial. With 10, all 10 are recovered: complete.](../assets/figures/capacity-fill.svg)

A service normally reads its data through a **route** called *primary*. The primary is lost. Its traffic, 30
reads per minute, has to go somewhere else. The only approved alternative is a **mirror** that can serve 50
reads per minute and already serves 35. The picture shows what SAMYA answers, twice:

- **Run 1**: 30 reads/min arrive, but the mirror has only 15 to spare. SAMYA recovers 15 and reports the other
  15 as **unmet**. The status is `partial`, and the answer names what stopped it: the mirror's own capacity.
- **Run 2**: 10 reads/min arrive. All 10 fit. The status is `complete` and nothing is unmet.

In both runs `recovered + unmet = demand`. SAMYA never loses or invents a unit of demand.

## The same two runs, in code

This is the script behind the picture. It is in the repository as
[`examples/capacity_two_runs.py`](../../examples/capacity_two_runs.py); you will run your own copy on the next
page.

<!-- include: examples/capacity_two_runs.py -->
```python
"""Ask SAMYA the same capacity question twice: once with more demand than spare, once with less.

The mirror can serve 50 reads/min and already serves 35. First 30 reads/min need a new route, then 10.
The numbers are synthetic. This is the run behind the figure docs/assets/figures/capacity-fill.svg.

    python capacity_two_runs.py
"""

import samya

model = samya.CapacityModel(
    model_id="guide-mirror",
    unit="reads/min",
    routes=(samya.Route(id="mirror", capacity=50, used=35),),
)

for demand in (30, 10):
    outage = samya.OutageScenario(
        scenario_id="primary-lost",
        lost_route="primary",
        demand=demand,
        unit="reads/min",
        fallback_routes=("mirror",),
        eligibility={"mirror": True},
    )
    result = samya.allocate_capacity(model, outage)
    print(
        f"demand {result.demand}: {result.status.value}, "
        f"recovered {result.recovered}, unmet {result.unmet}"
    )
```

It prints:

<!-- include: examples/expected/capacity_two_runs.txt -->
```text
demand 30: partial, recovered 15, unmet 15
demand 10: complete, recovered 10, unmet 0
```

Read it line by line:

| Printed | What it means |
|---|---|
| `demand 30` | The scenario moved 30 reads/min onto the mirror. |
| `partial` | Some of the demand fits, not all of it. |
| `recovered 15` | The mirror can take 15 more reads/min: 50 it can serve, minus 35 it already serves. |
| `unmet 15` | 15 reads/min have nowhere to go. SAMYA says so instead of hiding them. |
| `demand 10: complete` | With 10 reads/min, everything fits, so nothing is unmet. |

Step through the same calculation yourself. The explainer below replays five real runs, one check at a time, in
the order SAMYA applies them.

<!-- explainer: capacity -->

## What goes in and what comes out

Every SAMYA call has the same shape. You describe the system once, describe the event, and get back one
document.

```mermaid
flowchart LR
  M["Model<br/>what exists and what is measured<br/>(routes, capacities, loads)"] --> V{"Validate<br/>units, IDs, numbers"}
  S["Scenario<br/>what happened<br/>(demand to move, approved fallbacks)"] --> V
  V -- "bad input" --> E["Error<br/>ValidationError with a code and a path"]
  V -- "valid" --> C["Solver<br/>(Rust core)"]
  C --> R["Result<br/>status · numbers · limiting constraint<br/>assumptions · two SHA-256 digests"]
```

- The **model** describes what exists and what was measured: here, one route with its capacity and its current
  load.
- The **scenario** describes the event: the demand that lost its route, and which fallbacks the caller has
  approved (the **eligibility**).
- The **result** is a document. Its **status** says what kind of answer it is (`complete`, `partial`,
  `unknown` and a few more, each covered in [results and statuses](../concepts/results-and-statuses.md)). It also lists the **assumptions**
  SAMYA made and two **digests**, fingerprints that let anyone check later that the result belongs to exactly
  these inputs ([digests](../concepts/architecture.md#digests)).
- A bad input, such as a negative load or two different units, never produces a result. It raises an error
  with a stable code and the path of the field that is wrong.

## The questions SAMYA can answer

The capacity question above is one of several. All of them share the model → scenario → result shape.

| Question | Function | Beginner page |
|---|---|---|
| How much displaced demand can one fallback take? | `allocate_capacity` | [2. Install and first run](02-first-run.md) |
| How should demand split across several fallbacks that share a limit? | `allocate_capacity` (several routes) | [Several routes, shared resources](../concepts/multi-route-allocation.md) |
| The same capacity question for many rows at once | `allocate_capacity_many` | [Discrete solvers reference](../reference/discrete.md#allocate_capacity_many) |
| How many goods reach their destination by a deadline? | `solve_logistics` | [Time-expanded logistics](../concepts/logistics.md) |
| How many clusters does a set of points form at each distance? | `component_counts` | [Component counts](../concepts/component-counts.md) |
| Did a candidate beat a baseline on the same frozen population? | `evaluate_benchmark` | [Paired benchmark comparison](../concepts/benchmark-protocol.md) |
| What happens to the rest when parallel members fail one after another? | `solve_fracture`, `solve_equilibrium` | [Mechanics concepts](../concepts/network-equilibrium.md) |

This learning track follows the capacity side first, because it needs no physics. The mechanics side (bundles of
members that break and share load) has its own pages.

## When to use SAMYA, and when not to

Use it when you can write down your system as numbers you know (or know you do not know) and you want an exact,
repeatable answer that explains itself:

- "If this route fails, can the others carry its traffic, and if not, which limit is in the way?"
- "Which shipments still arrive by noon if a flight is cancelled?"
- "If one of these parallel parts fails, how is its load shared, and does anything else fail?"

It is the wrong tool when:

- **You want it to act.** SAMYA never touches a live system. It holds no credentials and runs offline. It reads
  the documents you pass and returns a document; nothing it computes is applied anywhere.
- **You want it to decide what is allowed.** Which fallback routes are approved comes from you, as the
  eligibility. SAMYA accepts that decision; it never makes it.
- **You want an observation.** A result is computed from the model as given, under the assumptions it lists. It
  is not a measurement of a running system.
- **Your inputs are guesses you want it to fill in.** SAMYA does not guess. A missing number gives the status
  `unknown` and names the missing input ([results and statuses](../concepts/results-and-statuses.md)).

## Three ideas you will meet on every page

1. **Every answer has a status.** Read the status before the numbers. `partial` with `recovered 15` means
   something different from `complete` with `recovered 15`.
2. **Unknown is not zero.** A capacity of `0` is a measured, binding limit. A capacity of `None` (`null` in JSON)
   means nobody measured it, and SAMYA reports `unknown` rather than pretending.
3. **Results are sealed.** Each result carries `input_sha256` (a fingerprint of the inputs) and `result_sha256`
   (a fingerprint of the result itself). Change one character and the fingerprint changes.

## What you learned

- SAMYA answers "how much can the rest carry, and which limit decides?" for a model and a scenario you give it.
- A result has a status, the numbers (`recovered + unmet = demand`), the limiting constraint, its assumptions
  and two digests.
- Bad input raises an error; a valid input with a bad outcome is a status.
- SAMYA computes and explains. It does not act, decide eligibility or guess.

## Next

[2. Install SAMYA and run your first example](02-first-run.md): five minutes from `pip install` to the
`partial` answer above, on your own machine.
