# 3. Reading a result

A SAMYA answer is more than one number. This page walks through every part of an `AllocationResult` in the
order you should read it, then explains the rule that runs through all of SAMYA: **unknown is not zero**. It
takes about fifteen minutes. You should have run [page 2](02-first-run.md) first.

## Read a result in this order

```mermaid
flowchart LR
  S["1 status<br/>how far to trust it"] --> D["2 decided_by<br/>which check settled it"]
  D --> N["3 recovered, unmet<br/>the numbers"]
  N --> L["4 limiting<br/>what stopped it"]
  L --> M["5 missing_inputs<br/>what it could not know"]
  M --> A["6 assumptions<br/>what it takes for granted"]
  A --> H["7 digests<br/>what it was computed from"]
```

[`examples/read_result.py`](../../examples/read_result.py) asks the guide-mirror question from page 2 and prints
each part with a comment. Here is the script:

<!-- include: examples/read_result.py -->
```python
"""Read every part of a capacity result, one field at a time.

The same question as first_run.py: 30 reads/min lose their route, and the mirror (capacity 50, used 35) is the
approved fallback. The numbers are synthetic.

    python read_result.py
"""

import samya

model = samya.CapacityModel(
    model_id="guide-mirror",
    unit="reads/min",
    routes=(samya.Route(id="mirror", capacity=50, used=35),),
)
outage = samya.OutageScenario(
    scenario_id="primary-lost",
    lost_route="primary",
    demand=30,
    unit="reads/min",
    fallback_routes=("mirror",),
    eligibility={"mirror": True},
)
result = samya.allocate_capacity(model, outage)

# 1. The verdict: how far to trust the numbers, and which check settled it.
print("status:", result.status.value)
print("decided_by:", result.decided_by)

# 2. The numbers. recovered + unmet == demand whenever both are known.
print("demand:", result.demand, result.unit)
print("recovered:", result.recovered)
print("unmet:", result.unmet)
for allocation in result.allocations:
    print(f"  route {allocation.route!r} takes {allocation.recovered}")

# 3. Why it stopped: each binding constraint and what it had left.
for limit in result.limiting:
    print(f"limiting: {limit.kind} {limit.id!r}, {limit.available} available")

# 4. What it could not know: empty here, because every input is measured.
print("missing_inputs:", list(result.missing_inputs))

# 5. What the answer takes for granted.
for assumption in result.assumptions:
    print("assumes:", assumption)

# 6. Who answered, and the seals that tie the answer to its inputs.
print("solver:", result.solver.name, result.solver.version)
print("input_sha256: ", result.input_sha256)
print("result_sha256:", result.result_sha256)

# 7. The same result as JSON, for a log or a file. The keys are sorted.
text = result.to_json()
print("JSON:", len(text), "characters, starts", text[:40])
```

And here is what it prints:

<!-- include: examples/expected/read_result.txt -->
```text
status: partial
decided_by: capacity_bound
demand: 30 reads/min
recovered: 15
unmet: 15
  route 'mirror' takes 15
limiting: route_capacity 'mirror', 15 available
missing_inputs: []
assumes: one approved fallback route; eligibility supplied by the caller
assumes: equal cost per request; every request on the route consumes one unit of each listed shared resource
assumes: integer rates in one unit over one frozen window
assumes: no observation window declared in the model
solver: samya.capacity.single-route 0.1.1
input_sha256:  82c8a001772b5c8adbd6ab747074fd2730cba1838ce27bdebca14e48e6e9eeda
result_sha256: 76e600937e0386fa874739da8c9196f330d0a62e190be9387c24c831f3d2804e
JSON: 1131 characters, starts {"allocations": [{"recovered": 15, "rout
```

## 1. `status`: how far to trust the numbers

The **status** is one of four words. Read it before anything else, because it tells you whether the numbers
below it are an exact answer, a range, or the best found so far.

| Status | Meaning | Are `recovered` and `unmet` known? |
|---|---|---|
| `complete` | All the demand has a place. | Yes. `unmet` is 0. |
| `partial` | Some of the demand has a place; the rest is unmet. | Yes, and no other allocation recovers more. |
| `unknown` | An input the answer depends on is missing. | No: both are `None`. Multi-route results add a range (`bounds`). |
| `resource_limited` | The search stopped at its budget before it could prove the best answer. | `recovered` is the best allocation found; `bounds` gives the range. |

`result.status` is an `AllocationStatus`, a string enum: `result.status.value` is the plain string, and
`result.status == "partial"` is also true. [Page 7](07-when-not-ok.md) shows a real run for each status.

## 2. `decided_by`: which check settled it

SAMYA checks a capacity question in a fixed order, and `decided_by` names the check that settled it:

| `decided_by` | Settled because |
|---|---|
| `zero_demand` | there was no demand to place |
| `ineligible` | one route: the fallback route is not approved |
| `no_eligible_route` | several routes: none of the fallback routes is approved |
| `missing_measurement` | a number the answer needs is `None` |
| `capacity_bound` | one route: the smallest limit was applied (or everything fit) |
| `optimum` | several routes: the search proved the best split |
| `proved_by_bounds` | several routes: the search ran out of nodes, but its bounds had already proved the best split (since 0.1.1) |
| `budget_exhausted` | several routes: the search ran out of nodes before it could prove the best split |

The same status can have different reasons. `partial` with `decided_by: ineligible` means *nothing was tried*,
because you did not approve the route. `partial` with `capacity_bound` means the route was tried and is full.

## 3. `recovered` and `unmet`: the numbers

`demand` is what lost its route. `recovered` is how much of it the fallbacks take, and `unmet` is how much has
nowhere to go. Whenever both are known, **`recovered + unmet == demand`**. `allocations` splits `recovered` by
route; with one route it holds one entry.

All three are whole numbers in the model's `unit`, here `reads/min`. SAMYA does not convert units: if the
demand is in another unit, the input is refused ([page 2](02-first-run.md#common-mistakes)).

## 4. `limiting`: what stopped it

`limiting` lists the constraints that bind, each with its `kind`, its `id` and how much it had `available`. In
the run above it is the mirror's own capacity: `route_capacity 'mirror', 15 available`. To recover more, that
is the number that would have to grow. When everything fits, `limiting` is empty.

There are three kinds in capacity results:

- `route_capacity`: a route's own spare, `capacity - used`.
- `shared_resource`: a resource several routes draw on, such as a search index or a connection pool
  ([page 4](04-first-capacity-question.md) adds one).
- `eligibility`: the fallback route is not approved, so it has 0 `available`.

## 5. `missing_inputs`: what it could not know

Empty here, because every number was given. When an input the answer needs is `None`, this list names it with a
path such as `routes/mirror/used` and a reason (`unknown`, or `expired` for a measurement that is too old).

## 6. `assumptions`: what it takes for granted

Every result carries the assumptions the answer rests on, as plain sentences. The single-route solver assumes,
for example, that "every request on the route consumes one unit of each listed shared resource". If an
assumption is false for your system, the answer does not apply to it, however exact the arithmetic is.

## 7. The digests: what it was computed from

- `input_sha256` identifies the inputs: the model and the scenario.
- `result_sha256` seals the result: it is the SHA-256 of the result's canonical JSON with this one field left
  out.
- `model_sha256` and `scenario_sha256` identify each input on its own.
- `solver` names the solver and the SAMYA version that answered, here `samya.capacity.single-route`.

The same inputs give the same digests on every machine. [Page 8](08-checking-a-seal.md) checks a seal by hand.

## Unknown is not zero

The rule behind `unknown`: **a number nobody measured is `None`, and SAMYA never replaces it with 0 or with a
guess.** The picture shows why it matters. The guide mirror has a shared index in front of it. The four cards
are four real runs with different index headroom:

![Four real runs of 30 reads/min on the guide mirror (15 spare). Index not modelled: partial, recovered 15. Index headroom 6: partial, recovered 6. Index headroom 0: partial, recovered 0. Index headroom None: unknown, recovered None, missing resources/index/headroom.](../assets/figures/tri-state.svg)

Headroom 0 is a measurement: the index is full, so nothing more fits, and SAMYA says so with `partial` and
`recovered 0`. Headroom `None` means nobody looked. Treating it as 0 would report "nothing fits", which may be
false. Treating it as "plenty" would report 15, which may be false too. SAMYA reports `unknown`, names the
missing input, and leaves the decision to you.

The same rule holds for a field you leave out. A route's `used` has no default: you must write a number or
`None`. A model with no shared index at all (the first card) is a different statement from an index whose
headroom is unknown (the last card).

## What you learned

- Read `status` first, then `decided_by`, then the numbers.
- `recovered + unmet == demand` whenever both are known.
- `limiting` names what would have to grow; `missing_inputs` names what to measure.
- `assumptions` say when the answer applies; the digests say what it was computed from.
- `None` means unknown, and unknown is never treated as zero.

## Next

[4. Your first capacity question](04-first-capacity-question.md): write your own model, add a shared resource,
and step through the checks.
