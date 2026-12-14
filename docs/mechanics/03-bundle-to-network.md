# 3. From a bundle to a network

This page takes the rope of [page 1](01-a-rope-of-strands.md) apart and puts it back together as a
**network**: members that run between named points, points that can move in a plane or in space, supports that
hold some points still, and loads that push in any direction. You will read a complete network model and its
load scenario, field by field, and learn why network numbers are decimals while the rope's were exact fractions.

You need [page 1](01-a-rope-of-strands.md) and about ten minutes. Nothing is solved on this page; the next page
solves the network built here.

## In one picture

![The two-bar truss under three real loads. Supports L at (0, 0) and R at (4, 0), joint T at (2, 1.5), bars a and b each 2.5 m long at 20,000 N/m. With 120 N straight down both bars push with -100.36 N (compression) and each support pushes back with 60.00 N upward. With 120 N down and to the right, bar a carries -44.10 N and bar b -156.50 N. With 120 N straight up both bars pull with +99.65 N (tension). Every panel ends with the status converged.](../assets/figures/mech-two-bar-truss.svg)

The picture shows the smallest useful network: two bars, `a` and `b`, leaning against each other like the two
sides of a roof. Their feet sit on two **supports**, `L` and `R`, that do not move. Their tops meet at one
**joint**, `T`, which is free to move. A load of 120 N pushes on `T`. Depending on its direction, the bars push
(compression) or pull (tension), and the supports push back. [Page 4](04-solve-a-truss.md) solves it and reads
every number; this page is about how to describe it.

## What changes from a bundle

In the rope, every strand ran from the same beam to the same plate, so one number, the plate's stretch,
described everything. That is why the rope needed no coordinates. A network drops that restriction.

| | Bundle (`topology: "parallel"`) | Network (`topology: "network"`) |
|---|---|---|
| Where members go | All from one fixed support to one rigid plate | Each from one named node to another |
| What moves | One plate, up or down | Every free node, in 1, 2 or 3 directions |
| Loads | One number: a force or a stretch | A force (or a fixed displacement) on any node, in any direction |
| How load is shared | Equal stiffness, equal share | Depends on geometry: angles and lengths decide |
| Arithmetic | Exact fractions | Binary floating point, with a stated tolerance |
| Solve function | `solve_fracture` with a `LoadScenario` | `solve_equilibrium` (no breaking) or `solve_fracture` with a `NetworkScenario` |

The rope is a special case of a network: three strands from one support node to one plate node, in one
dimension. SAMYA keeps a separate exact engine for bundles because exact arithmetic makes ties real ties
([page 1](01-a-rope-of-strands.md#why-exact-fractions)). Use the bundle form whenever your problem fits it.

## The words you need

- A **node** is a named point: a joint where member ends meet, a support, or a point where a load acts. Each has
  a **position**, a list of coordinates in metres: `(x, y)` in two dimensions.
- The **dimension** is how many coordinates each position has: 1, 2 or 3. It is set once for the model.
- A **support** is a node held still in every direction. Supports are what a network leans on; the forces they
  push back with are the **reactions**. A node that is not a support is **free**: the solver decides where it
  ends up.
- A **member** joins two nodes, `from` and `to`. It has a **rest length**, its length when it carries nothing,
  a **stiffness** in N/m, a **law** (below) and, if it can break, a **strength** in N.
- A **load** is a force on a node, given as one number per direction, in newtons. `(0, -120)` is 120 N
  straight down when `y` points up.
- A **prescribed displacement** holds a node at a fixed offset from its starting position, the way extension
  control held the rope's plate. A prescribed node counts as constrained, like a support.
- **Tension** means a member is stretched and pulls on its ends. **Compression** means it is squeezed and
  pushes. SAMYA writes tension as a positive force and compression as a negative one.

## Three member laws

A real rope pulls but cannot push: squeeze it and it goes slack. A prop pushes but cannot pull: pull it and it
simply lifts off. A steel bar does both. Each member's **law** says which:

| `law` | Carries | Its state when carrying | Its state when not |
|---|---|---|---|
| `cable` | tension only | `taut` | `slack` (not longer than its rest length) |
| `strut` | compression only | `compressed` | `inactive` (not shorter than its rest length) |
| `spring` | both | `tension` or `compression` | `neutral` (exactly at its rest length) |

The law matters even when nothing breaks. In runs of the two-bar truss with every bar's law changed and nothing
else (not committed as an example; the numbers are from those runs):

- **Struts, pressed down**: `converged`, both bars at -100.36 N, state `compressed`. The same answer as springs,
  because the bars only push.
- **Struts, pulled up**: `no_load_path` with `stop_reason` `unbounded_displacement`. Struts cannot pull, so
  nothing holds `T` down, and the solver reports that `T` can move without limit.
- **Cables, pulled up**: `converged`, both at +99.65 N, state `taut`.
- **Cables, pressed down**: cables cannot push, so the solver hunts for a position where the cables could carry
  the load (hanging below the supports). It ends `resource_limited` with `stop_reason` `line_search_stalled`.
  [Page 9](09-limits.md) explains this honest "could not finish" answer.

## The model file

[`examples/mechanics/two-bar.json`](../../examples/mechanics/two-bar.json) is the truss in the picture:

<!-- include: examples/mechanics/two-bar.json -->
```json
{
  "schema": "samya.elastic-model/1",
  "model_id": "two-bar",
  "units": {"force": "N", "length": "m"},
  "topology": "network",
  "dimension": 2,
  "nodes": [
    {"id": "L", "position": [0.0, 0.0]},
    {"id": "R", "position": [4.0, 0.0]},
    {"id": "T", "position": [2.0, 1.5]}
  ],
  "supports": [{"node": "L"}, {"node": "R"}],
  "members": [
    {"id": "a", "law": "spring", "from": "L", "to": "T", "rest_length": 2.5, "stiffness": 20000.0},
    {"id": "b", "law": "spring", "from": "R", "to": "T", "rest_length": 2.5, "stiffness": 20000.0}
  ]
}
```

| Line | What it says |
|---|---|
| `"schema": "samya.elastic-model/1"` | The same document kind as the rope's model. |
| `"topology": "network"` | Members join named nodes, instead of all sharing one plate. |
| `"dimension": 2` | Positions, loads and reactions have two components, `x` and `y`. |
| `"nodes"` | Three nodes. `T` at `(2.0, 1.5)` is 2 m right of `L` and 1.5 m up. |
| `"supports"` | `L` and `R` are held still in both directions. `T` is free. |
| member `a` | A `spring` from `L` to `T`. Its rest length, 2.5 m, is exactly the distance from `L` to `T` (a 2-1.5-2.5 right triangle), so it starts carrying nothing. |
| member `b` | The mirror image, from `R` to `T`. |
| `"stiffness": 20000.0` | 20,000 N per metre of stretch. A 120 N load therefore moves `T` by millimetres, as on the next page. |

No member has a `strength`, so nothing in this model can break. Add a strength to a member when you want to run
a fracture cascade on it ([page 5](05-network-fracture.md)).

The rest length need not equal the distance between the nodes. If it is shorter, the member starts stretched
(pre-tensioned); if longer, it starts squeezed or slack. Here they are equal, so the truss starts at rest.

The same model in Python is lines 13-41 of
[`examples/mechanics/two_bar_truss.py`](../../examples/mechanics/two_bar_truss.py):

<!-- include: examples/mechanics/two_bar_truss.py lines=13-41 -->
```python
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
```

In Python, `supports` is a tuple of node IDs, and the member's ends are `from_node` and `to_node` (`from` is a
reserved word in Python).

## The scenario file

A network scenario says what pushes on the network and when the solver may stop.
[`examples/mechanics/press-down.json`](../../examples/mechanics/press-down.json):

<!-- include: examples/mechanics/press-down.json -->
```json
{
  "schema": "samya.load-scenario/1",
  "scenario_id": "press-down",
  "loads": [{"node": "T", "force": [0.0, -120.0], "unit": "N"}],
  "tolerance": {"absolute_N": 1e-09, "relative": 1e-09, "reference_force_N": 100.0}
}
```

- `loads`: one load, on node `T`, of `(0, -120)` N: 120 N straight down. Give each node at most one load, the
  sum of everything pushing on it; loading a node twice raises `validation.duplicate_id`. A load on a support
  goes straight into that support.
- `tolerance`: when the solver may stop. This needs a section of its own.

### The tolerance rule

The solver moves the free nodes step by step until every free node is in balance: the member forces on it and
the load on it add up to zero. That leftover, unbalanced force on a free node is its **residual**. With
decimals a computer never reaches exactly zero, so you state how small is small enough:

    largest residual on any free node  ≤  absolute_N + relative × reference_force_N

Here that is 1e-9 + 1e-9 × 100 = 1.01e-7 N, about a ten-millionth of a newton, against a load of 120 N. The
`reference_force_N` is a force typical of your problem, so `relative` reads as "a fraction of the forces that
matter". The right-hand side must be greater than zero; a rule of zero is refused before solving with
`validation.domain` ([page 2](02-first-fracture.md#common-mistakes) shows the message).

### Every field of a network scenario

In Python the scenario is a `samya.NetworkScenario`. The fields after `tolerance` are optional:

| Field | Default | What it does |
|---|---|---|
| `scenario_id` | (required) | A name you choose. |
| `tolerance` | (required) | `samya.Tolerance(absolute_n, relative, reference_force_n)`: the rule above. |
| `loads` | none | `samya.NetworkLoad(node, force)`, one per loaded node. |
| `prescribed` | none | `samya.Prescribed(node, displacement)`: hold a node at an offset in metres. |
| `solver` | `SolverSettings(max_iterations=200, max_linear_iterations=20000)` | How much work the solver may do before it reports `resource_limited`. |
| `protocol` | `batch` | Fracture only: break all overloaded members together, or the worst one first. |
| `overload_rule` | `strict` | Fracture only: break when force > strength, or when force ≥ strength. |
| `record` | `full` | Fracture only: how much of each round to keep. |
| `max_equilibrium_solves` | none | Fracture only: a cap on the number of rounds' solves. |
| `threshold_band_N` | the tolerance threshold | Fracture only: how close to its strength a force counts as equal to it ([page 5](05-network-fracture.md)). |
| `model_sha256` | none | Pin the model: a different model is refused. |

A prescribed displacement works like a support that has been moved. In a run of the truss with no load and `T`
held 0.01 m above its start (`Prescribed("T", (0.0, 0.01))`), both bars stretch and pull with 120.26 N, and the
reaction at `T`, the force needed to hold it there, is 144.92 N upward.

## How the pieces fit

```mermaid
flowchart LR
  subgraph Model["Model: samya.elastic-model/1, topology network"]
    N["Nodes<br/>id + position (m)"]
    S["Supports<br/>nodes held still"]
    Mb["Members<br/>from, to, law,<br/>rest_length, stiffness,<br/>strength (optional)"]
  end
  subgraph Scenario["Scenario: NetworkScenario"]
    Ld["Loads<br/>force on a node (N)"]
    P["Prescribed<br/>displacement of a node (m)"]
    T["Tolerance<br/>when to stop"]
  end
  Model --> Eq["solve_equilibrium<br/>positions, forces,<br/>reactions, energy"]
  Scenario --> Eq
  Model --> Fr["solve_fracture<br/>rounds of breaks<br/>(needs strengths)"]
  Scenario --> Fr
  Eq --> St["status: converged · underdetermined ·<br/>no_load_path · resource_limited"]
  Fr --> Fs["state: equilibrium · no_load_path ·<br/>resource_limited"]
```

## Why decimals here, and fractions in the rope

In the rope, every strand stretched by the same amount, so the answer was one division: load over total
stiffness. Divisions of fractions are fractions, so SAMYA could keep every number exact.

In a network the answer depends on angles. When `T` moves, the bars change length and direction, and the force
in a bar depends on its new direction, which involves square roots: the length of a bar from `(0, 0)` to
`(x, y)` is √(x² + y²). Square roots of fractions are usually not fractions. So the network solver works in
**binary64** floating point (the standard 64-bit floating-point numbers of every computer, Python's `float`), takes steps toward the
balance point, and stops when the residual is below the tolerance. Its results say so: `arithmetic.kind` is
`binary64`, and the tolerance and its threshold are written in the result.

Two consequences follow. A network result is accurate to the tolerance, not exact; and the same inputs give the
same numbers on every run and every thread count on one kind of machine, but not necessarily the same last
digits on a different processor ([ADR 0002](../adr/0002-network-solver.md)). The docs print network numbers to
a fixed number of decimals for that reason.

## Larger networks without writing every node

Writing nodes by hand stops being practical after a few dozen. `samya.Lattice` (schema `samya.lattice/1`)
describes a regular grid or triangulated mesh by its size, spacing, stiffness and supports, and SAMYA builds the
nodes and members itself; node IDs are like `n00000_00000` (row, column). [Page 6](06-elastic-experiment.md)
uses a 10 × 10 triangulated lattice.

## What the solver can say

[Page 4](04-solve-a-truss.md) shows each of these from a real run. In short:

| Status | Plain meaning |
|---|---|
| `converged` | Every free node is in balance within the tolerance. The numbers are the answer. |
| `underdetermined` | Some node can move without any force resisting it (a **mechanism**), or a part is floating with nothing on it. The position there is not decided. |
| `no_load_path` | A load acts on a part that is not connected to any support, or it drives a node off without limit. |
| `resource_limited` | The solver ran out of its allowed iterations before balancing. The numbers are a partial state, not an answer. |

## Common mistakes

- **Leaving out `rest_length`.** Every network member needs one: `validation.field` at
  `/model/members/0/rest_length` ([page 2](02-first-fracture.md#common-mistakes)).
- **Giving a network a `LoadScenario`.** `solve_fracture` with the rope's kind of scenario on a network model
  raises `validation.field` at `/scenario` with the message "a LoadScenario drives the exact parallel-member
  engine; give a network model a NetworkScenario".
- **A position or load with the wrong number of coordinates.** In a 2D model, a node at `(0.0, 0.0, 0.0)`
  raises `validation.field` "expected 2 coordinates, found 3"; a load `(-120.0,)` raises the same with
  "found 1".
- **A support at a node that does not exist.** `supports=("L", "Q")` raises `validation.unknown_reference`
  "support at unknown node `Q`".
- **Expecting a cable to push.** A cable in compression is `slack` and carries nothing. If your part can push,
  make it a `strut` or a `spring`.
- **Reading a sign the wrong way.** Positive is tension (pulling), negative is compression (pushing).

## Where this applies

A roof truss, a crane jib, a bicycle frame, a tent held by guy ropes, or the cable net under a stadium roof are
all networks of members meeting at joints. Describing them this way answers "what does each part carry, and
what do the supports feel?" before anything is built or changed. Guy ropes are cables; tent poles are struts;
welded frame tubes are springs.

## What you learned

- A network model has nodes with positions, supports that hold some nodes still, and members between nodes with
  a law, a rest length, a stiffness and an optional strength.
- A network scenario has loads (forces on nodes), optional prescribed displacements, and a tolerance that says
  when the solver may stop: largest residual ≤ `absolute_N + relative × reference_force_N`, which must be
  positive.
- Cables only pull, struts only push, springs do both. Tension is positive, compression negative.
- Network numbers are binary64 decimals accurate to the tolerance; the bundle's are exact fractions.

## Next

[4. Solve a small truss and read forces and energy](04-solve-a-truss.md): run the two-bar truss under three
loads, read every field of the result, and see each of the four statuses happen.
