# 6. Moving things over time

The capacity questions so far had no clock: a rate either fits or it does not. Moving goods is different. A
truck leaves at a set time and arrives at a set time, goods can wait in a warehouse for a later departure, and
a delivery counts only if it arrives by the deadline. `samya.solve_logistics` answers: **of the goods waiting
at their origins, how many reach their destination by the deadline, at what cost, and what stops the rest?**
This page walks through one real case. It takes about twenty minutes.

## The case: a cancelled flight

30 pallets are stranded at ORIGIN at 08:00 because their flight was cancelled. They are due at DEST by 12:00:00.
Three trips are left:

| Trip | Leaves | Arrives | Carries at most | Cost per pallet |
|---|---|---|---|---|
| `early-flight` | 09:00 | 11:30 | 12 | 40 usd |
| `ground` | 08:00 | 12:00:00 | 8 | 25 usd |
| `late-flight` | 10:00 | 12:15 | 20 | 30 usd |

The picture is the real answer, drawn on a time axis:

![A time axis from 08:00 to 12:30 with lanes ORIGIN and DEST and a deadline line at 12:00. The ground trip carries 8 pallets from 08:00 to 12:00:00, on time. 12 pallets wait at ORIGIN from 08:00 to 09:00, then the early flight carries them, landing at 11:30. The late flight lands at 12:15, after the deadline, and carries nothing. 10 pallets stay at ORIGIN, unmet by the cutoff. Status partial, on time 20, unmet by cutoff 10, cost 680 usd, limited by early-flight and ground.](../assets/figures/logistics-timeline.svg)

- **The deadline is inclusive, to the second.** The ground trip arrives at exactly 12:00:00, so it counts. The
  late flight arrives at 12:15, 900 seconds late, so it cannot count however much it carries. It is listed in
  `excluded_late` and given no pallets.
- **Goods may wait.** The early flight leaves at 09:00, so its 12 pallets wait at ORIGIN from 08:00 to 09:00.
  SAMYA adds these waits (**holdovers**) automatically and reports them.
- **The answer is exact.** 20 pallets arrive on time (12 + 8), the most any plan can deliver. Among the plans
  that deliver 20, this one costs the least: 12 × 40 + 8 × 25 = 680 usd.
- **What stops the rest.** `limiting` names the two trips whose capacity, if raised, could raise the on-time
  total: `early-flight` and `ground`.

## The code

A logistics question has a **model** (`LogisticsModel`: facilities and the trips between them, called **arcs**)
and a **scenario** (`ShipmentScenario`: what is where, and where it must be by when). Times are UTC, whole
seconds, written `YYYY-MM-DDTHH:MM:SSZ`. [`examples/logistics_flight.py`](../../examples/logistics_flight.py):

<!-- include: examples/logistics_flight.py -->
```python
"""A cancelled flight: how many pallets can still reach the destination by noon?

30 pallets are stranded at ORIGIN at 08:00. They are due at DEST by 12:00:00 (arriving at 12:00:00 counts). Three
trips are left: an early flight (12 pallets, 09:00 to 11:30, 40 usd a pallet), a ground trip (8 pallets, 08:00 to
12:00, 25 usd) and a late flight (20 pallets, 10:00 to 12:15, 30 usd). The numbers are synthetic. This is the run
behind docs/assets/figures/logistics-timeline.svg.

    python logistics_flight.py
"""

import samya

DAY = "2026-03-02T"

model = samya.LogisticsModel(
    model_id="cancelled-flight",
    quantity_unit="pallets",
    cost_unit="usd",
    facilities=(samya.Facility("ORIGIN"), samya.Facility("DEST")),
    arcs=(
        # Arc(id, from, depart, to, arrive, capacity, cost per unit)
        samya.Arc("early-flight", "ORIGIN", DAY + "09:00:00Z", "DEST", DAY + "11:30:00Z", 12, 40),
        samya.Arc("ground", "ORIGIN", DAY + "08:00:00Z", "DEST", DAY + "12:00:00Z", 8, 25),
        samya.Arc("late-flight", "ORIGIN", DAY + "10:00:00Z", "DEST", DAY + "12:15:00Z", 20, 30),
    ),
)
shipment = samya.ShipmentScenario(
    scenario_id="cancellation",
    quantity_unit="pallets",
    supply=(samya.Supply("stranded", "ORIGIN", DAY + "08:00:00Z", 30),),
    deliveries=(samya.Delivery("noon", "DEST", DAY + "12:00:00Z"),),
)

result = samya.solve_logistics(model, shipment)
print(f"status: {result.status}")
print(f"on time: {result.on_time} of {result.supply} {model.quantity_unit}")
print(f"unmet by cutoff: {result.unmet_by_cutoff}")
print(f"cost: {result.cost_total} {result.cost_unit}")
for flow in result.flows:
    print(f"  {flow.arc}: carries {flow.flow}")

doc = result.to_dict()  # the full result, including the parts with no Python attribute
for late in doc["excluded_late"]:
    print(f"  {late['arc']} is not used: it arrives {late['late_by_s']} s after the deadline")
for hold in doc["holdovers"]:
    print(
        f"  {hold['flow']} wait at {hold['facility']} from {hold['from'][11:19]} to {hold['to'][11:19]}"
    )
for limit in result.limiting:
    print(f"limited by: {limit['kind']} {limit['id']!r} (capacity {limit['capacity']})")
```

<!-- include: examples/expected/logistics_flight.txt -->
```text
status: partial
on time: 20 of 30 pallets
unmet by cutoff: 10
cost: 680 usd
  early-flight: carries 12
  ground: carries 8
  late-flight: carries 0
  late-flight is not used: it arrives 900 s after the deadline
  12 wait at ORIGIN from 08:00:00 to 09:00:00
limited by: arc 'early-flight' (capacity 12)
limited by: arc 'ground' (capacity 8)
```

`on_time + unmet_by_cutoff` always equals the total supply, here 20 + 10 = 30. Some parts of the result, such as
`holdovers`, `deliveries` and `decided_by`, have no Python attribute; read them from `result.to_dict()`. Unlike a capacity
result, `result.status` is a plain string here, so it has no `.value`, and `limiting` entries are dictionaries.

## Step through it

Five real runs of the same network: the case above, a smaller shipment that all fits, the ground trip arriving
one second late, an unknown ground capacity, and an unknown capacity that does not matter.

<!-- explainer: logistics -->

## What the variations show

- **18 pallets** fit: `complete`, cost 600 usd. The cheapest plan uses all 8 ground places (25 usd) and puts the
  other 10 on the early flight.
- **Ground at 12:00:01** is one second late, so it joins the late flight in `excluded_late`. Only the early
  flight's 12 arrive on time: `partial`, on time 12.
- **Ground capacity `None`**: SAMYA solves with the unknown capacity at 0 and at unlimited. The two totals differ
  (12 and 30), so the status is `unknown` and `bounds` holds the range.
- **10 pallets, ground capacity `None`**: the plan that does not touch the ground trip already delivers all 10,
  so the unknown cannot change the answer. The status is `complete`, and the ground capacity is listed in
  `unresolved_inputs`, not `missing_inputs`.

## How SAMYA decides

SAMYA builds a **time-expanded network**: one point per facility per instant that matters, an arc for each trip,
and a waiting arc between consecutive instants at the same facility. It then finds an integer **min-cost
maximum flow**: as many units on time as possible, then the lowest total cost, then a fixed tie rule
(`tie_order`, the arc ids in sorted order unless you give one). The flow is computed exactly in integers, so the
same inputs always give the same plan. The [logistics concept page](../concepts/logistics.md) has the details,
including storage limits at facilities and dock limits at one instant (`VertexCapacity`).

## Statuses

Logistics results have four statuses: `complete` (every unit of supply arrives on time), `partial`, `unknown` and,
since 0.1.1, `resource_limited`. `complete` compares with the whole supply. If a delivery asks for less than the
supply, the leftover supply counts as unmet by the cutoff; the
[stock-before-deadline example](../applications/stock-before-deadline.md) shows a real run of this.

`resource_limited` means a work budget ran out. The flow solves count the arcs their shortest-path searches
examine, and the scenario's `max_flow_work` (default 10^8) caps that count over both solves. Once it is passed no
new search starts: the status is `resource_limited` with `decided_by: "work_budget"`, `bounds` holds the flow
reached so far (at least) and the total supply (at most), a top-level `budget` key gives `max_flow_work` and
`work_done`, and the plan fields (`on_time`, `flows`, `cost.total`) are `null`. Unknown inputs are then listed in
`missing_inputs`. [`examples/logistics_budget.py`](../../examples/logistics_budget.py) gives the cancelled
flight a budget of 20 on purpose:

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

Read it from the top. The status is `resource_limited` and `decided_by` is `work_budget`: SAMYA stopped
because of the budget, not because of the network. `budget` shows the cap (20) and the work done (22): the
first search was already running when it passed 20, so it finished, and no second search started. `bounds` is
what is known: at least 8 pallets can arrive on time (the flow the first search found) and at most 30 (the whole
supply). The plan fields `on_time`, `cost.total` and every `flow` are `null`: SAMYA claims no plan it did not
finish. The last line runs the same input with the default budget, which finishes: `partial`, 20 of 30.

What to do: raise `max_flow_work` (or leave it out for the default of 10^8) and ask again. If the default
already ran out, the network is very large; `bounds` still tells you the least you can count on.

## What you learned

- A logistics model is facilities and timed arcs; a scenario is supply at a place and time, and deliveries with
  deadlines.
- Deadlines are inclusive to the second; late arcs are excluded and listed with `late_by_s`.
- Goods wait at facilities automatically; the result lists the holdovers.
- SAMYA maximises on-time units, then minimises cost, exactly.

## Next

[7. When the answer is not "ok"](07-when-not-ok.md): unknown inputs, expired measurements, search budgets and
refused inputs.
