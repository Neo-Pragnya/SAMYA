# 2. Run your first fracture and read the record

This page runs the three-strand rope from [page 1](01-a-rope-of-strands.md) under 10.5 N, first from the
command line and then from Python, and reads every field of the record SAMYA returns. By the end you can open any
`samya.fracture-result/1` document and say what happened, why, and whether you can trust that it belongs to the
inputs you think it does.

You need SAMYA installed ([install and first run](../learn/02-first-run.md)) and about fifteen minutes. The
files are in [`examples/mechanics/`](../../examples/mechanics/); run the commands from that folder.

## The whole page in one picture

![A terminal walkthrough. In examples/mechanics, samya fracture --model three-cables.json --scenario force-10.5.json --indent 2 prints a JSON record with removed_batches, result_sha256 1f647dab…a60e, state no_load_path and an empty surviving list. Then python first_fracture.py prints round 1 with A at force 7/2 N against strength 3 N marked BREAKS, round 2 with B at 21/4 N marked BREAKS, state no_load_path and the same result_sha256. Last, python rope_three_strands.py shows 9 N in equilibrium, 9.6 N in equilibrium with A broken, and 10.5 N no_load_path with A then B then C broken and 0 N carried.](../assets/flows/mech-fracture-cli.svg)

Every command and every output line in that animation is real. The test suite re-runs them and fails if the
output changes.

## Step 1: the two input files

A fracture run takes two documents: a **model** (what exists) and a **scenario** (what happens to it). On the
command line they are JSON files.

The model, [`three-cables.json`](../../examples/mechanics/three-cables.json):

<!-- include: examples/mechanics/three-cables.json -->
```json
{
  "schema": "samya.elastic-model/1",
  "model_id": "three-cables",
  "units": {"force": "N", "length": "m"},
  "topology": "parallel",
  "members": [
    {"id": "A", "law": "cable", "stiffness": 10, "strength": 3},
    {"id": "B", "law": "cable", "stiffness": 10, "strength": 5},
    {"id": "C", "law": "cable", "stiffness": 10, "strength": 8}
  ]
}
```

- `schema` names the document kind and its major version. SAMYA 0.1 reads major 1 and refuses anything newer
  before reading any other field.
- `units` must be newtons and metres. SAMYA never converts units.
- `topology: "parallel"` makes this a bundle: members side by side between one fixed support and one rigid
  plate. [Page 3](03-bundle-to-network.md) introduces the other topology, `network`.
- Each member has a **law**: `cable` here, a member that pulls back when stretched. `stiffness` is in N/m and
  `strength` in N. Both are exact: an integer, or decimal or fraction text such as `"10.5"` or `"21/2"`.

The scenario, [`force-10.5.json`](../../examples/mechanics/force-10.5.json):

<!-- include: examples/mechanics/force-10.5.json -->
```json
{
  "schema": "samya.load-scenario/1",
  "scenario_id": "force-10.5",
  "control": {"mode": "force", "value": "10.5", "unit": "N"},
  "protocol": "batch",
  "overload_rule": "strict"
}
```

- `control` says how the rope is loaded: `force` mode holds a load of `"10.5"` N while strands break. The other
  mode, `extension`, holds the plate's displacement in metres.
- `protocol` is `batch` (every overloaded member breaks in the same round) or `sequential_largest_overload`
  (only the worst one, then look again).
- `overload_rule` is `strict` (break when force > strength) or `inclusive` (break when force ≥ strength).
- Two optional fields are not used here: `record` (how much of each round to keep, explained
  [below](#record-modes-full-summary-events)) and `budget` (`{"max_equilibrium_solves": N}`, a cap on the work).

## Step 2: run it from the command line

<!-- include: examples/mechanics/fracture_cli.cmd lines=2-2 -->
```bash
samya fracture --model three-cables.json --scenario force-10.5.json --indent 2
```

`samya fracture` prints one JSON document, the **record**, with keys sorted alphabetically. `--indent 2` makes
it readable; without it the document is one line. Here it is in three parts, starting with the top-level
fields:

<!-- include: examples/mechanics/expected/fracture_cli.txt lines=1-47 -->
```json
{
  "arithmetic": {
    "kind": "exact_rational",
    "tolerance": null
  },
  "assumptions": [
    "quasi-static: no mass, damping or recoil dynamics",
    "parallel members share one rigid load plate and one fixed support; equal rest lengths, no slack",
    "linear elastic cables with brittle rupture"
  ],
  "control": {
    "mode": "force",
    "unit": "N",
    "value": "21/2"
  },
  "diagnostics": {
    "backend": "exact-parallel",
    "equilibrium_solves": 3,
    "max_equilibrium_solves": null
  },
  "extension_m": null,
  "input_sha256": "08dd22ffad6dc9458f5e1a6ee50d304e587f696c33bf77c5f1b9e5d19f1c82e7",
  "ledger": {
    "applied_N": "21/2",
    "carried_N": "0",
    "mode": "force",
    "rounds_conserve_load": true,
    "unmet_N": "21/2"
  },
  "model_id": "three-cables",
  "model_sha256": "9e26e4b4bb08f6707c53628c815bba1b1b4646cbba01315ab0349284ba00be75",
  "overload_rule": "strict",
  "protocol": "batch",
  "reaction_N": "0",
  "record": "full",
  "removed_batches": [
    [
      "A"
    ],
    [
      "B"
    ],
    [
      "C"
    ]
  ],
  "result_sha256": "1f647dab5c70567533990362bacb9c6e2f37d4f7f9f4aed3ddcd790fbf73a60e",
```

Read the answer first, then the evidence. The fields that answer the question:

| Field | Value here | What it tells you |
|---|---|---|
| `state` | `no_load_path` (at the end of the document) | How the cascade ended. Always read this first. The three states are listed [below](#the-three-states). |
| `removed_batches` | `[["A"], ["B"], ["C"]]` | Which members broke, one list per round that removed anything, in order. |
| `surviving` | `[]` (at the end) | Members still present at the end. Empty: nothing survived. |
| `reaction_N` | `"0"` | What the support holds at the end, in N. 0: the load has no path to the support. |
| `extension_m` | `null` | The plate's final displacement in m. With no member left there is no position to report, so it is `null`. In the 9 N run it is `3/10`. |
| `ledger` | applied `21/2`, carried `0`, unmet `21/2` | The load bookkeeping, explained [below](#the-ledger). |

The fields that say what was asked, so the record can be read on its own:

| Field | Value here | What it tells you |
|---|---|---|
| `model_id`, `scenario_id` | `three-cables`, `force-10.5` | The names from the two input files. |
| `control` | force, `21/2` N | The control as SAMYA read it. `"10.5"` became the exact fraction `21/2`. |
| `protocol`, `overload_rule` | `batch`, `strict` | The cascade options used, including defaults you did not write. |
| `record` | `full` | How much of each round is kept. |

The fields that say how it was computed:

| Field | Value here | What it tells you |
|---|---|---|
| `arithmetic` | `exact_rational`, tolerance `null` | Every number is an exact fraction, so there is no tolerance. Network results ([page 4](04-solve-a-truss.md)) say `binary64` here and give a tolerance. |
| `assumptions` | three sentences | What the model takes as true. **Quasi-static**: the load is applied slowly enough that nothing swings, bounces or recoils when a strand snaps. Equal rest lengths and no slack: every strand starts just taut. Brittle rupture: a broken strand carries nothing afterwards. If any of these is false for your system, the result does not describe it. |
| `diagnostics` | backend `exact-parallel`, 3 solves, no budget | The engine that ran, how many times it shared the load (once per round), and the budget you set (`null`: none). |
| `solver` | `samya.fracture.parallel` and the version (at the end) | The solver name and the SAMYA version. |
| `units` | N, m, N/m (at the end) | The units of every number in the record. |
| `schema` | `samya.fracture-result/1` (at the end) | The document kind. |

And the fingerprints, which let anyone check later which inputs produced this record:

| Field | What it fingerprints |
|---|---|
| `model_sha256` | The model, as SHA-256 of its canonical JSON (keys sorted, no spaces). |
| `scenario_sha256` | The scenario, the same way. |
| `input_sha256` | Both together: the digest of `{"model": model_sha256, "scenario": scenario_sha256}`. |
| `result_sha256` | The whole record except this field. Edit any character of the record and it no longer matches. |

The rules are in [digests](../concepts/architecture.md#digests). Exact results give the same digests on every
machine.

### The rounds

The `rounds` list is the history. This is round 1:

<!-- include: examples/mechanics/expected/fracture_cli.txt lines=48-81 -->
```json
  "rounds": [
    {
      "active": [
        "A",
        "B",
        "C"
      ],
      "extension_m": "7/20",
      "members": [
        {
          "force_N": "7/2",
          "id": "A",
          "overloaded": true,
          "strength_N": "3"
        },
        {
          "force_N": "7/2",
          "id": "B",
          "overloaded": false,
          "strength_N": "5"
        },
        {
          "force_N": "7/2",
          "id": "C",
          "overloaded": false,
          "strength_N": "8"
        }
      ],
      "reaction_N": "21/2",
      "removed": [
        "A"
      ],
      "round": 1
    },
```

| Field | Value in round 1 | What it tells you |
|---|---|---|
| `round` | `1` | The round number, from 1. |
| `active` | A, B, C | The members present at the start of the round. |
| `extension_m` | `7/20` | How far the plate moved: 21/2 N over a combined stiffness of 30 N/m. |
| `reaction_N` | `21/2` | What the support holds during the round, before anything is removed. |
| `members` | one entry per member | For each: `force_N` (what it carries), `strength_N` (what it can carry) and `overloaded` (whether the rule says it breaks). |
| `removed` | A | The members that break at the end of the round. |

The forces in a round are measured before the round's removals. Round 2 (B and C at `21/4` N, B removed) and
round 3 (C at `21/2` N, C removed) follow the same shape. The document ends with the last few fields:

<!-- include: examples/mechanics/expected/fracture_cli.txt lines=127-142 -->
```json
  ],
  "scenario_id": "force-10.5",
  "scenario_sha256": "11509cdd0432b13433213b61edcd9ddccdb31e19c06878254f39b953d7ea9127",
  "schema": "samya.fracture-result/1",
  "solver": {
    "name": "samya.fracture.parallel",
    "version": "0.1.2"
  },
  "state": "no_load_path",
  "surviving": [],
  "units": {
    "force": "N",
    "length": "m",
    "stiffness": "N/m"
  }
}
```

## Step 3: the same run in Python

[`examples/mechanics/first_fracture.py`](../../examples/mechanics/first_fracture.py) builds the same model and
scenario in Python and prints every round:

<!-- include: examples/mechanics/first_fracture.py -->
```python
"""Run one exact fracture cascade and read every round of the record it returns.

The three-strand rope from rope_three_strands.py under a load of 10.5 N held constant (force control). Every
force is an exact fraction: 7/2 means exactly 3.5 N, with no rounding anywhere.

    python first_fracture.py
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
scenario = samya.LoadScenario(
    scenario_id="force-10.5",
    control=samya.Control.force("10.5"),
    protocol=samya.Protocol.BATCH,
    overload_rule=samya.OverloadRule.STRICT,
)

result = samya.solve_fracture(rope, scenario)

for rnd in result.rounds:
    print(f"round {rnd.round}: plate moved {rnd.extension_m} m, support carries {rnd.reaction_n} N")
    for m in rnd.members:
        mark = "BREAKS" if m.overloaded else "holds"
        print(f"  {m.id}: force {m.force_n} N, strength {m.strength_n} N -> {mark}")
    print(f"  removed: {', '.join(rnd.removed) or 'none'}")

print(f"state:           {result.state.value}")
print(f"removed_batches: {result.removed_batches}")
print(f"surviving:       {result.surviving}")
print(f"reaction_n:      {result.reaction_n}")
print(
    f"ledger:          applied {result.ledger['applied_N']} N, carried {result.ledger['carried_N']} N, "
    f"unmet {result.ledger['unmet_N']} N"
)
print(f"input_sha256:    {result.input_sha256}")
print(f"result_sha256:   {result.result_sha256}")
```

<!-- not-run: the same command as the walkthrough above, whose output the test suite re-runs -->
```bash
python first_fracture.py
```

<!-- include: examples/mechanics/expected/first_fracture.txt -->
```text
round 1: plate moved 7/20 m, support carries 21/2 N
  A: force 7/2 N, strength 3 N -> BREAKS
  B: force 7/2 N, strength 5 N -> holds
  C: force 7/2 N, strength 8 N -> holds
  removed: A
round 2: plate moved 21/40 m, support carries 21/2 N
  B: force 21/4 N, strength 5 N -> BREAKS
  C: force 21/4 N, strength 8 N -> holds
  removed: B
round 3: plate moved 21/20 m, support carries 21/2 N
  C: force 21/2 N, strength 8 N -> BREAKS
  removed: C
state:           no_load_path
removed_batches: (('A',), ('B',), ('C',))
surviving:       ()
reaction_n:      0
ledger:          applied 21/2 N, carried 0 N, unmet 21/2 N
input_sha256:    08dd22ffad6dc9458f5e1a6ee50d304e587f696c33bf77c5f1b9e5d19f1c82e7
result_sha256:   1f647dab5c70567533990362bacb9c6e2f37d4f7f9f4aed3ddcd790fbf73a60e
```

The digests are the ones the command line printed. The Python function and the `samya` command call the same
Rust core with the same documents, so the record is the same, byte for byte.

Python names follow Python style: the JSON key `reaction_N` is the attribute `reaction_n`, and `force_N` is
`force_n`. Exact values are `fractions.Fraction`, which print as `7/2`; lists become tuples. Fields that have
no attribute of their own (`arithmetic`, `units`) are in `result.to_dict()`, which returns the sealed document
exactly as the core produced it.

Each round is a `FractureRound` with `round`, `active`, `extension_m`, `reaction_n`, `members` (each a
`MemberForce` with `id`, `force_n`, `strength_n`, `overloaded`), `removed` and `overloaded_count`. The last one
is `None` here; it is filled only in the events record.

## The ledger

The ledger is SAMYA checking its own bookkeeping. Its fields depend on the control mode.

Under **force control** (this run):

| Key | Value here | Meaning |
|---|---|---|
| `mode` | `force` | Which kind of ledger this is. |
| `applied_N` | `21/2` | The load you asked SAMYA to hold. |
| `carried_N` | `0` | What the survivors carry at the end. |
| `unmet_N` | `21/2` | What has no path to the support. `carried_N + unmet_N = applied_N` always. |
| `rounds_conserve_load` | `true` | In every round, the members' forces add up to the applied load. If this were ever `false`, the record would be wrong; it is a check, not a choice. |

Under **extension control** nothing is "unmet", because no load is held; the support simply feels what the
survivors pull. Running the same rope with `Control.extension("0.35")`, as
[`force_vs_extension.py`](../../examples/mechanics/force_vs_extension.py) does, gives the ledger
`mode: extension`, `prescribed_extension_m: 7/20` (the displacement held), `initial_reaction_N: 21/2` (what the
support felt in round 1) and `final_reaction_N: 7` (what it feels at the end, after A broke).

## Record modes: full, summary, events

A cascade over thousands of members can produce an enormous record, because a full record lists every member in
every round. The scenario's `record` field chooses how much to keep:

| `record` | Each round keeps | Use it when |
|---|---|---|
| `full` (default) | `active`, and every active member's force, strength and `overloaded` flag | You want to see every force, as on this page. |
| `summary` | `active`, and only the members that are overloaded | You want the history but not every survivor's force. |
| `events` | no `active` list; only the members removed, plus `overloaded_count` | The model is large. On this rope each events round lists one member and `overloaded_count: 1`. |

All three give the same `state`, `removed_batches`, `surviving`, `reaction_N` and ledger. The `record` value is
part of the scenario, so the three records have different digests. Large cascades and their cost are on
[page 8](08-how-fast.md) and in [exact fracture performance](../concepts/exact-fracture-performance.md).

## The three states

| State | What happened | What it asks you to do |
|---|---|---|
| `equilibrium` | The survivors carry the load without any overload. `surviving`, `reaction_N` and `extension_m` describe the end. | Read `removed_batches`: members may have broken on the way, as at 9.6 N, where A broke and B and C hold 48/5 N between them. |
| `no_load_path` | Every member was removed. `reaction_N` is 0 and, under force control, `unmet_N` equals `applied_N`. | Accept that this load cannot be carried by this bundle. Lower the load or change the members, and run again. |
| `resource_limited` | The `budget` of equilibrium solves ran out before the cascade settled. `reaction_N`, `surviving` and the ledger's `carried_N` and `unmet_N` are `null`; `diagnostics` gives `pending_active` (the members still present) and a `reason`. | Raise `max_equilibrium_solves`, or leave it out. SAMYA does not claim an ending it did not compute. [Page 9](09-limits.md) shows a real one. |

None of these is an error. An error means the input was wrong, and then there is no record at all.

## Common mistakes

A wrong input raises `samya.ValidationError` instead of returning a record. Its `code` is stable, so your code
can test for it, and its `path` points at the field. On the command line the same error is printed as JSON and
the exit status is 2. [`examples/mechanics/mechanics_mistakes.py`](../../examples/mechanics/mechanics_mistakes.py)
makes three common mistakes on purpose:

<!-- include: examples/mechanics/expected/mechanics_mistakes.txt -->
```text
a binary float as an exact strength
  code:    validation.invalid_number
  path:    /model/members/0/strength
  message: 3.5 is a binary floating-point number; write exact values as an integer or a decimal string
a network member without a rest length
  code:    validation.field
  path:    /model/members/0/rest_length
  message: missing required field `rest_length`
a convergence rule of zero
  code:    validation.domain
  path:    /scenario/tolerance
  message: absolute_N + relative * reference_force_N must be positive for a floating-point solve
```

- **`strength=3.5`**: a Python float is refused where the value must be exact. Write `"3.5"` (text) or
  `Fraction(7, 2)`.
- **No `rest_length`**: members of a network model ([page 3](03-bundle-to-network.md)) need their unloaded
  length. Bundle members do not, because all their rest lengths are equal by assumption.
- **A tolerance of zero**: network solves use floating-point numbers and stop when the leftover force is below a
  threshold; a threshold of zero can never be reached, so it is refused before solving
  ([page 4](04-solve-a-truss.md)).

Two mistakes that do not raise an error:

- **Reading `removed_batches` without `state`.** `[["A"]]` can end in `equilibrium` (9.6 N) or be the start of
  a collapse. The state says which.
- **Comparing digests of scenarios written differently.** The digest fingerprints the scenario as written. The
  JSON file above states `protocol` and `overload_rule`, and so does `first_fracture.py`, which is why their
  digests match. Leave both out in Python (they default to the same `batch` and `strict`) and the cascade is
  the same, but the scenario digest, and with it `input_sha256` and `result_sha256`, is different: in a run
  without them, `input_sha256` begins `9d3f51c5` instead of `08dd22ff`
  ([`examples/mechanics/digests_as_written.py`](../../examples/mechanics/digests_as_written.py) runs both). Write
  the same fields when you mean to compare digests. A digest names the document, not its meaning (decided on
  2026-12-14, [open questions](../open-questions.md#decided-on-2026-12-14)); to get one digest per meaning, write
  every default out before hashing, as the last part of that example does.

## Where this applies

A record like this is what you keep when a decision depends on the answer. An engineer checking whether a
bundle of hangers survives the loss of one can store the model, the scenario and the record side by side; anyone
can later re-run the inputs, compare `result_sha256`, and see in `rounds` exactly which member was judged
overloaded and by how much. [Where load redistribution applies](../applications/load-redistribution.md) works
through such a case with synthetic numbers.

## What you learned

- `samya fracture --model M --scenario S` and `samya.solve_fracture(model, scenario)` produce the same record
  and the same digests.
- Read `state` first, then `removed_batches`, `surviving`, `reaction_N` and the `ledger`.
- `rounds` is the history: each round's forces are measured before its removals.
- `control`, `protocol`, `overload_rule`, `record`, `arithmetic`, `assumptions`, `solver` and `units` make the
  record readable on its own; four digests tie it to its inputs.
- The record mode trades detail for size. A wrong input raises `ValidationError` with a code and a path.

## Next

[3. From a bundle to a network](03-bundle-to-network.md): members that run between named points in a plane,
supports, and loads that push in any direction.
