# 7. When the answer is not "ok"

A tool that always returns a number is easy to use and easy to misuse. SAMYA returns a number only when it can
stand behind it. Otherwise it says why not, in a form your code can act on. This page covers every way an answer
can fall short of a plain `complete`: a partial answer, an unknown input, an expired measurement, a search that
ran out of budget, and an input that is refused outright. It takes about twenty minutes.

## Every status on one map

The checks run in a fixed order. Each leaf of this map is a real run, with the status and `decided_by` it
returned:

![The capacity decision map. Five questions in order: is demand zero, is the fallback approved, is every needed number measured, did the search finish within its budget, does all the demand fit. Six leaves, each a real run: demand 0 gives complete, zero_demand; mirror not approved gives partial, ineligible; used null gives unknown, missing_measurement; eight routes with a budget of 5 nodes give resource_limited, budget_exhausted, bounds 26 to 29; demand 10 gives complete, capacity_bound; demand 30 gives partial, capacity_bound.](../assets/figures/status-map.svg)

## Step through each status

Pick a status, then step from the input to what your code can do with it. Every value is from a real run.

<!-- explainer: statuses -->

## Unknown, expired and resource_limited in code

[`examples/when_not_ok.py`](../../examples/when_not_ok.py) runs the three harder cases:

<!-- include: examples/when_not_ok.py -->
```python
"""Answers that are not a plain yes: unknown, expired, and resource_limited.

Three cases with synthetic numbers; the third runs twice. Each run prints the status and the field that tells
your code what to do next.

    python when_not_ok.py
"""

import samya

outage = samya.OutageScenario(
    scenario_id="primary-lost",
    lost_route="primary",
    demand=30,
    unit="reads/min",
    fallback_routes=("mirror",),
    eligibility={"mirror": True},
)


def mirror(used: int | samya.Measurement | None) -> samya.CapacityModel:
    return samya.CapacityModel(
        model_id="guide-mirror",
        unit="reads/min",
        routes=(samya.Route(id="mirror", capacity=50, used=used),),
    )


# 1. Not measured: used is None.
r = samya.allocate_capacity(mirror(None), outage)
print(f"1. {r.status.value} ({r.decided_by}); recovered {r.recovered}")
for m in r.missing_inputs:
    print(f"   missing {m.input}: {m.reason}")

# 2. Measured, but the reading has expired. Keep its time with Measurement, and give the scenario's as_of time.
stale = samya.Measurement(None, observed_at="2026-03-02T11:45:00Z", note="expired")
at_noon = samya.OutageScenario(
    scenario_id="primary-lost",
    lost_route="primary",
    demand=30,
    unit="reads/min",
    fallback_routes=("mirror",),
    eligibility={"mirror": True},
    as_of="2026-03-02T12:00:00Z",
)
r = samya.allocate_capacity(mirror(stale), at_noon)
print(f"2. {r.status.value} ({r.decided_by}); recovered {r.recovered}")
for m in r.missing_inputs:
    print(f"   missing {m.input}: {m.reason}, observed {m.observed_at}, {m.age_s} s old")

# 3. A search that stops at its budget. Eight routes share three resources; max_search_nodes is 5.
routes = tuple(
    samya.Route(
        id=f"r{i}",
        capacity=7 + (i * 5) % 11,
        used=0,
        uses=tuple(
            samya.Use(f"res{j}", amount=1 + (i + j) % 3) for j in range(3) if (i + j) % 2 == 0
        ),
    )
    for i in range(8)
)
pool = samya.CapacityModel(
    model_id="pool",
    unit="jobs/min",
    routes=routes,
    resources=tuple(samya.Resource(f"res{j}", 20 + 3 * j, unit="calls/min") for j in range(3)),
)
for budget in (5, 1000):
    scenario = samya.OutageScenario(
        scenario_id=f"budget-{budget}",
        demand=200,
        unit="jobs/min",
        fallback_routes=tuple(route.id for route in routes),
        eligibility={route.id: True for route in routes},
        max_search_nodes=budget,
    )
    r = samya.allocate_capacity(pool, scenario)
    if r.bounds is None or r.search is None:
        raise SystemExit("a multi-route answer carries bounds and search")
    print(f"3. budget {budget}: {r.status.value} ({r.decided_by}); recovered {r.recovered}")
    print(f"   bounds {r.bounds.recovered_at_least} to {r.bounds.recovered_at_most}")
    print(
        f"   search: {r.search.nodes} nodes, budget {r.search.budget}, exhausted {r.search.exhausted}"
    )
```

<!-- include: examples/expected/when_not_ok.txt -->
```text
1. unknown (missing_measurement); recovered None
   missing routes/mirror/used: unknown
2. unknown (missing_measurement); recovered None
   missing routes/mirror/used: expired, observed 2026-03-02T11:45:00Z, 900 s old
3. budget 5: resource_limited (budget_exhausted); recovered 26
   bounds 26 to 29
   search: 5 nodes, budget 5, exhausted True
3. budget 1000: partial (optimum); recovered 29
   bounds 29 to 29
   search: 123 nodes, budget 1000, exhausted False
```

### 1. Not measured

`used=None` gives `unknown` with `decided_by: missing_measurement`, and `missing_inputs` names
`routes/mirror/used` with reason `unknown`. `recovered` and `unmet` are `None`: SAMYA does not report a number it
cannot stand behind.

### 2. Measured, but too old

A measurement can carry the time it was taken: `samya.Measurement(value, observed_at=..., note=...)`. When a
reading is too old to trust, keep its time and set the value to `None` with `note="expired"`. Give the scenario
an `as_of` time and the result reports how old the reading was: here reason `expired`, observed at 11:45:00,
900 s before the scenario's 12:00:00. SAMYA does not decide when a reading expires; your code does, and SAMYA
records the decision.

### 3. The search ran out of budget

Multi-route questions are solved by an exact search, which counts the **nodes** it explores. With
`max_search_nodes=5` the search stops early: status `resource_limited`, `decided_by: budget_exhausted`.
`recovered 26` is the best allocation found, and it is a valid allocation you can use. `bounds` says the true
best is between 26 and 29. With a budget of 1000 the same input finishes after 123 nodes and proves 29 is the
best: `partial`, `optimum`.

`max_search_nodes` is a budget per solve, and one solve never counts more nodes than the budget: here 5 nodes
for a budget of 5. When an input is unknown SAMYA solves twice (once for each assumption) and `search.nodes` is
the sum of both, so it can reach twice the budget.

A search can also run out after it has already proved the best answer: its bounds meet, so nothing better exists.
Since 0.1.1 that result keeps its decided status, with `decided_by: proved_by_bounds`, and `search.exhausted`
stays `True`. Two routes with spare 14 and 10, demand 30:

<!-- include: examples/proved_by_bounds.py -->
```python
"""A search that runs out of budget after it has already proved the best answer.

Two routes with spare 14 and 10 jobs/min, demand 30. With max_search_nodes=2 the search stops at its
budget, but its bounds already meet: nothing better than 24 exists. Since 0.1.1 the status is then the
decided one (partial here) with decided_by "proved_by_bounds", not resource_limited.

    python proved_by_bounds.py
"""

import samya

model = samya.CapacityModel(
    model_id="two-routes",
    unit="jobs/min",
    routes=(samya.Route(id="a", capacity=14, used=0), samya.Route(id="b", capacity=10, used=0)),
)
for budget in (2, 1000):
    scenario = samya.OutageScenario(
        scenario_id=f"budget-{budget}",
        demand=30,
        unit="jobs/min",
        fallback_routes=("a", "b"),
        eligibility={"a": True, "b": True},
        max_search_nodes=budget,
    )
    r = samya.allocate_capacity(model, scenario)
    if r.bounds is None or r.search is None:
        raise SystemExit("a multi-route answer carries bounds and search")
    print(f"budget {budget}: {r.status.value} ({r.decided_by}); recovered {r.recovered}")
    print(f"   bounds {r.bounds.recovered_at_least} to {r.bounds.recovered_at_most}")
    print(
        f"   search: {r.search.nodes} nodes, budget {r.search.budget}, exhausted {r.search.exhausted}"
    )
```

<!-- include: examples/expected/proved_by_bounds.txt -->
```text
budget 2: partial (proved_by_bounds); recovered 24
   bounds 24 to 24
   search: 2 nodes, budget 2, exhausted True
budget 1000: partial (optimum); recovered 24
   bounds 24 to 24
   search: 3 nodes, budget 1000, exhausted False
```

With a budget of 2 the search stops early, yet 24 is proved: `partial`, `proved_by_bounds`, the same 24 as the
full search. Only `resource_limited` means the answer is not proved.

### 4. Logistics: the flow work budget ran out

Since 0.1.1 logistics has a work budget too. The flow solves count the arcs their shortest-path searches
examine, and the scenario's `max_flow_work` (default 10^8) caps that count over both solves. Once it is passed no
new search starts and the result is `resource_limited` with `decided_by: "work_budget"`. Unlike the multi-route
search, a limited logistics result has no plan to use: `on_time`, `flows` and `cost.total` are `null`, and only
`bounds` and the top-level `budget` key carry numbers. Unknown inputs are then listed in `missing_inputs`.
[`examples/logistics_budget.py`](../../examples/logistics_budget.py) sets a budget of 20 on purpose
([page 6](06-logistics.md#statuses) walks through the same run):

<!-- include: examples/logistics_budget.py -->
```python
"""The cancelled flight again, with a deliberately small flow work budget: status resource_limited.

The flow solves count the arcs their shortest-path searches examine. max_flow_work caps that count (the default
is 10^8, far more than this network needs). Here it is 20: the first search examines more than 20 arcs, so no
second search starts. SAMYA reports what it reached as bounds and claims no plan. With the default budget the
same input finishes: partial, 20 of 30 on time (logistics_flight.py). The numbers are synthetic.

    python logistics_budget.py
"""

import samya

DAY = "2026-03-02T"

model = samya.LogisticsModel(
    model_id="cancelled-flight",
    quantity_unit="pallets",
    cost_unit="usd",
    facilities=(samya.Facility("ORIGIN"), samya.Facility("DEST")),
    arcs=(
        samya.Arc("early-flight", "ORIGIN", DAY + "09:00:00Z", "DEST", DAY + "11:30:00Z", 12, 40),
        samya.Arc("ground", "ORIGIN", DAY + "08:00:00Z", "DEST", DAY + "12:00:00Z", 8, 25),
        samya.Arc("late-flight", "ORIGIN", DAY + "10:00:00Z", "DEST", DAY + "12:15:00Z", 20, 30),
    ),
)


def shipment(max_flow_work: int | None) -> samya.ShipmentScenario:
    return samya.ShipmentScenario(
        scenario_id="cancellation",
        quantity_unit="pallets",
        supply=(samya.Supply("stranded", "ORIGIN", DAY + "08:00:00Z", 30),),
        deliveries=(samya.Delivery("noon", "DEST", DAY + "12:00:00Z"),),
        max_flow_work=max_flow_work,
    )


limited = samya.solve_logistics(model, shipment(20)).to_dict()
print(f"status:     {limited['status']}")
print(f"decided by: {limited['decided_by']}")
print(f"budget:     {limited['budget']}")
print(f"bounds:     {limited['bounds']}")
print(f"on_time: {limited['on_time']}, cost: {limited['cost']['total']}")
print(f"flows: {[(f['arc'], f['flow']) for f in limited['flows']]}")

finished = samya.solve_logistics(model, shipment(None))
print(f"default budget: {finished.status}, {finished.on_time} of {finished.supply} on time")
```

It prints:

<!-- include: examples/expected/logistics_budget.txt -->
```text
status:     resource_limited
decided by: work_budget
budget:     {'max_flow_work': 20, 'work_done': 22}
bounds:     {'on_time_at_least': 8, 'on_time_at_most': 30}
on_time: None, cost: None
flows: [('early-flight', None), ('ground', None), ('late-flight', None)]
default budget: partial, 20 of 30 on time
```

`work_done` (22) is more than `max_flow_work` (20): the search that passed the budget finishes, and no new one
starts. Act on it like the multi-route case: raise the budget and ask again, or work with `bounds` (here at
least 8 of 30 pallets on time).

## Refused inputs

Errors are not statuses. An input that breaks a rule never gets a result: SAMYA raises `samya.ValidationError`
before solving. [`examples/errors.py`](../../examples/errors.py) makes three mistakes:

<!-- include: examples/errors.py -->
```python
"""Inputs that SAMYA refuses, and how to read the error.

A refused input raises samya.ValidationError (a samya.SamyaError) before any solving. The error has a stable
``code`` for programs, a ``message`` for people and a ``path`` to the field. The numbers are synthetic.

    python errors.py
"""

import samya

outage = samya.OutageScenario(
    scenario_id="primary-lost",
    lost_route="primary",
    demand=30,
    unit="reads/min",
    fallback_routes=("mirror",),
    eligibility={"mirror": True},
)

bad_models = {
    "negative capacity": samya.CapacityModel(
        model_id="m", unit="reads/min", routes=(samya.Route(id="mirror", capacity=-50, used=35),)
    ),
    "units differ": samya.CapacityModel(
        model_id="m", unit="reads/s", routes=(samya.Route(id="mirror", capacity=50, used=35),)
    ),
    "fallback route not in the model": samya.CapacityModel(
        model_id="m", unit="reads/min", routes=(samya.Route(id="replica", capacity=50, used=35),)
    ),
}

for name, model in bad_models.items():
    try:
        samya.allocate_capacity(model, outage)
    except samya.ValidationError as error:
        print(name)
        print("  code:   ", error.code)
        print("  path:   ", error.path)
        print("  message:", error.message)
```

<!-- include: examples/expected/errors.txt -->
```text
negative capacity
  code:    validation.negative_quantity
  path:    /model/routes/0/capacity
  message: must be a nonnegative integer, found -50
units differ
  code:    validation.units
  path:    /scenario/unit
  message: demand is in `reads/min` but the model is in `reads/s`; convert before allocating
fallback route not in the model
  code:    validation.unknown_reference
  path:    /scenario/fallback_routes/0
  message: fallback route `mirror` is not in the model
```

Every error has:

- `code`: stable and machine-readable, such as `validation.negative_quantity`. Test for this in your code.
- `path`: a JSON pointer to the offending field, such as `/model/routes/0/capacity`.
- `message`: a sentence for people. It may change between versions; do not parse it.

All three error classes derive from `samya.SamyaError`:

| Exception | `code` starts with | Raised when |
|---|---|---|
| `ValidationError` | `validation.` | a value is outside its domain, units differ or are missing, an id is duplicated or unknown, the JSON is malformed |
| `UnsupportedVersionError` | `unsupported.schema_version` | a document names a schema major version this release does not read |
| `UnsupportedFeatureError` | `unsupported.feature` | the request is valid but uses something this release does not implement |

On the command line a refused input prints one JSON error object and exits with status 2
([page 9](09-command-line.md)).

## What your code should do with each status

| Status | Safe action |
|---|---|
| `complete` | Act on the allocation. Store `result_sha256` with the decision. |
| `partial` | Move what fits; shed, queue or escalate `unmet`. Raise the limit named in `limiting` if you can. |
| `unknown` | Do not treat `None` as 0. Measure what `missing_inputs` names and ask again, or, for a multi-route result, use `bounds.recovered_at_least` if you must act now (a single-route `unknown` has no `bounds`). |
| `resource_limited` | Capacity: the allocation is valid but may not be the best; use it, or raise `max_search_nodes` and ask again. Logistics (from 0.1.1): there is no plan, only `bounds`; raise `max_flow_work` or make the network smaller. |
| `ValidationError` | Fix the input at `path`. Nothing was computed. |

[Page 10](10-scripts-and-services.md) turns this table into a service handler.

## What you learned

- `partial` is an exact answer with unmet demand; `unknown` names the inputs to measure.
- An expired reading is `None` with its `observed_at` time; with `as_of` the result reports its age.
- `resource_limited` gives a valid allocation and a range; a larger budget can close the range.
- A refused input raises `ValidationError` with a stable `code` and a `path`; it never returns a result.

## Next

[8. Checking a seal](08-checking-a-seal.md): verify that a stored result is the one SAMYA produced.
