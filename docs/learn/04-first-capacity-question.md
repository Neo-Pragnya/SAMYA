# 4. Your first capacity question

On page 2 you ran a script someone else wrote. On this page you write the model yourself: you decide what the
routes are, what is measured, and which shared limits matter. Then you step through the checks SAMYA makes, in
order, and see which one settles each answer. It takes about twenty minutes.

## Four questions to answer before you write code

A capacity question always has the same parts. Answer these four first, on paper if you like:

1. **What is the unit?** Pick one rate, for example `reads/min` or `jobs/min`. Every capacity, load and demand
   in the model is a whole number in that unit. SAMYA never converts units.
2. **What lost its route, and how much?** That is the **demand**: here, 30 reads/min that used to go through
   the primary.
3. **Where may it go?** These are the **fallback routes**. For each one you need its **capacity** (the most it
   can serve) and its **used** load (what it serves already). Either may be `None` if nobody measured it.
4. **Is each fallback approved?** That is **eligibility**. SAMYA never decides it: you state `True` or `False`
   for every fallback.

Then one more question, which beginners often skip: **does anything else limit the fallback?** A mirror may have
spare capacity of its own and still depend on something shared, such as a search index, a connection pool or an
upstream rate limit. If so, that is a **shared resource**.

## The model and the scenario

SAMYA splits the inputs in two:

- The **model** (`CapacityModel`) describes what exists and what was measured: routes, shared resources, the
  unit. It changes when your system changes.
- The **scenario** (`OutageScenario`) describes what happened: which route was lost, how much demand moved, which
  fallbacks are approved. It changes with every incident.

Keeping them apart lets you ask many questions of one model, and lets the result say which model and which
scenario it was computed from (`model_sha256`, `scenario_sha256`).

## Add a shared resource

The guide mirror has 15 reads/min spare. Suppose every read on the mirror also makes one call to a search index
that other services use too, and the index has only 6 calls/min left.
[`examples/shared_index.py`](../../examples/shared_index.py) asks the question with that index, then again with
more index headroom:

<!-- include: examples/shared_index.py -->
```python
"""A capacity question with a shared resource: the mirror needs a search index that other services also use.

The mirror can serve 50 reads/min and serves 35, so it has 15 spare. Every read on the mirror also makes one call
to a shared index, and the index has only 6 calls/min to spare. 30 reads/min need a new route. The numbers are
synthetic.

    python shared_index.py
"""

import samya

model = samya.CapacityModel(
    model_id="guide-mirror",
    unit="reads/min",
    routes=(
        # resources=("index",): each read on this route uses one unit of the index.
        samya.Route(id="mirror", capacity=50, used=35, resources=("index",)),
    ),
    resources=(samya.Resource(id="index", headroom=6),),  # 6 spare, in the model unit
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
print(f"status: {result.status.value}, recovered {result.recovered}, unmet {result.unmet}")
for limit in result.limiting:
    print(f"limited by: {limit.kind} {limit.id!r}, {limit.available} available")

# Raise the index headroom to 20: now the mirror's own 15 spare is the smaller limit again.
bigger = samya.CapacityModel(
    model_id="guide-mirror",
    unit="reads/min",
    routes=model.routes,
    resources=(samya.Resource(id="index", headroom=20),),
)
again = samya.allocate_capacity(bigger, outage)
print(f"status: {again.status.value}, recovered {again.recovered}, unmet {again.unmet}")
for limit in again.limiting:
    print(f"limited by: {limit.kind} {limit.id!r}, {limit.available} available")
```

<!-- include: examples/expected/shared_index.txt -->
```text
status: partial, recovered 6, unmet 24
limited by: shared_resource 'index', 6 available
status: partial, recovered 15, unmet 15
limited by: route_capacity 'mirror', 15 available
```

What changed:

- `Route(..., resources=("index",))` says that each read on the mirror uses one unit of `index`.
- `Resource(id="index", headroom=6)` says how much of the index is left. Its unit defaults to the model's unit.
- With headroom 6, the index binds first: `recovered 6`, and `limiting` names `shared_resource 'index'`. The
  mirror's own 15 spare does not matter, because the smaller limit wins.
- With headroom 20, the mirror's own capacity is the smaller limit again: `recovered 15`.

The single-route solver always takes the smallest of the route's spare and every shared headroom. A read that
uses a resource more than once (for example two index calls per read) is written with `uses=` instead, for
example `uses=(samya.Use("index", amount=2),)`. That form is answered by the multi-route solver, even for one
route: with headroom 6 and two calls per read it recovers 3 (`decided_by: optimum`).
[Page 5](05-several-routes.md) covers it.

## Step through the checks

SAMYA checks a capacity question in a fixed order, and stops at the first check that settles it:

```mermaid
flowchart TD
  Q1{"demand is 0?"} -- yes --> C1["complete<br/>zero_demand"]
  Q1 -- no --> Q2{"fallback approved?"}
  Q2 -- no --> P1["partial, recovered 0<br/>ineligible"]
  Q2 -- yes --> Q3{"every needed number measured?"}
  Q3 -- no --> U1["unknown<br/>missing_measurement"]
  Q3 -- yes --> Q4{"demand fits the smallest limit?"}
  Q4 -- yes --> C2["complete<br/>capacity_bound"]
  Q4 -- no --> P2["partial<br/>capacity_bound"]
```

The order matters. An unapproved route gives `partial` with nothing recovered even when its numbers are
missing: approval is checked before measurements. Step through five real runs here; pick an input, then use
the arrows:

<!-- explainer: capacity -->

## The same model as JSON

A model is also a JSON document, which is how you store it, send it to a service or give it to the command
line. This is the guide mirror in [`examples/cli/mirror-model.json`](../../examples/cli/mirror-model.json):

<!-- include: examples/cli/mirror-model.json -->
```json
{
  "schema": "samya.capacity-model/1",
  "model_id": "guide-mirror",
  "unit": "reads/min",
  "routes": [
    {"id": "mirror", "capacity": 50, "used": 35}
  ]
}
```

And the outage in [`examples/cli/outage.json`](../../examples/cli/outage.json):

<!-- include: examples/cli/outage.json -->
```json
{
  "schema": "samya.outage-scenario/1",
  "scenario_id": "primary-lost",
  "lost_route": "primary",
  "demand": 30,
  "unit": "reads/min",
  "fallback_routes": ["mirror"],
  "eligibility": {"mirror": true}
}
```

`samya.CapacityModel.from_dict(...)` and `samya.OutageScenario.from_dict(...)` read these documents, and
`.to_dict()` writes them. The `schema` field names the document type and its major version; SAMYA refuses a
major it does not know. [Page 9](09-command-line.md) runs these two files from the command line.

## Check yourself

Try these changes to `shared_index.py` and predict the answer before you run it. To see `decided_by` and
`missing_inputs` too, add `print(result.decided_by, [m.input for m in result.missing_inputs])` after the first
`status` line:

- Set the index `headroom=0`. (A measured zero: `partial`, recovered 0, and the index binds.)
- Set it to `None`. (Unknown: `unknown`, and `missing_inputs` names `resources/index/headroom`.)
- Set `eligibility={"mirror": False}`. (`partial`, recovered 0, `decided_by: ineligible`.)

The tri-state figure on [page 3](03-reading-a-result.md#unknown-is-not-zero) shows the first two as real runs.

## What you learned

- A capacity question needs a unit, a demand, fallback routes with capacity and load, and an explicit approval
  for each fallback.
- The model is what exists; the scenario is what happened.
- A shared resource is a second limit on a route; the smallest limit binds.
- The checks run in a fixed order: zero demand, approval, measurements, limits.

## Next

[5. Several routes and shared resources](05-several-routes.md): split demand across fallbacks that compete for
one shared limit.
