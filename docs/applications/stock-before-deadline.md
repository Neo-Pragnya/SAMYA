# Where this applies: getting stock to a store before it opens

A store opens with a promotion and needs stock on the shelf by opening time. Stock sits in two warehouses, and
a few trucks and vans are left, each with a fixed departure, arrival and size. Which trips should carry what, and
how much will arrive in time? This page models the case with `samya.solve_logistics`. The numbers are synthetic;
the script and its output are checked.

## The situation

The store opens at 09:00 on Saturday and wants 60 units.

- Warehouse A has 40 units ready at 06:00. Warehouse B has 25 ready at 05:00.
- `truck-a`: A to the store, 06:30 to 08:30, 30 units, 2 eur a unit.
- `van-b`: B to the store, 07:00 to 08:45, 10 units, 3 eur a unit.
- `shuttle`: B to A, 05:00 to 06:15, 10 units, 1 eur a unit.
- `truck-b`: B to the store, 05:30 to 09:15, 25 units, 1 eur a unit. It arrives 15 minutes after opening.

## The model

| Real thing | SAMYA input |
|---|---|
| warehouses and the store | `Facility("WH-A")`, `Facility("WH-B")`, `Facility("STORE")` |
| a truck, van or shuttle | an `Arc` with departure, arrival, capacity and cost |
| stock ready at a time | a `Supply` at a facility and a time |
| the store's order and opening time | a `Delivery` with a deadline and `quantity=60` |

[`examples/applications/stock_before_deadline.py`](../../examples/applications/stock_before_deadline.py):

<!-- include: examples/applications/stock_before_deadline.py -->
```python
"""Where this applies: getting stock to a store before it opens.

A store opens at 09:00 on Saturday with a promotion and wants 60 units on the shelf. Warehouse A has 40 units
ready at 06:00 and warehouse B has 25 ready at 05:00. The trips left are a truck from A (30 units, 06:30 to
08:30, cost 2 a unit), a van from B (10 units, 07:00 to 08:45, cost 3), a shuttle from B to A (10 units, 05:00 to
06:15, cost 1) and B's big truck, which arrives too late (25 units, 05:30 to 09:15). The numbers are synthetic.

    python stock_before_deadline.py
"""

import samya

DAY = "2026-03-07T"

model = samya.LogisticsModel(
    model_id="store-restock",
    quantity_unit="units",
    cost_unit="eur",
    facilities=(samya.Facility("WH-A"), samya.Facility("WH-B"), samya.Facility("STORE")),
    arcs=(
        samya.Arc("truck-a", "WH-A", DAY + "06:30:00Z", "STORE", DAY + "08:30:00Z", 30, 2),
        samya.Arc("van-b", "WH-B", DAY + "07:00:00Z", "STORE", DAY + "08:45:00Z", 10, 3),
        samya.Arc("shuttle", "WH-B", DAY + "05:00:00Z", "WH-A", DAY + "06:15:00Z", 10, 1),
        samya.Arc("truck-b", "WH-B", DAY + "05:30:00Z", "STORE", DAY + "09:15:00Z", 25, 1),
    ),
)
shipment = samya.ShipmentScenario(
    scenario_id="saturday-promo",
    quantity_unit="units",
    supply=(
        samya.Supply("a-stock", "WH-A", DAY + "06:00:00Z", 40),
        samya.Supply("b-stock", "WH-B", DAY + "05:00:00Z", 25),
    ),
    deliveries=(samya.Delivery("opening", "STORE", DAY + "09:00:00Z", quantity=60),),
)

result = samya.solve_logistics(model, shipment)
doc = result.to_dict()
print(f"status: {result.status} ({doc['decided_by']})")
print(f"on time: {result.on_time} (the store asked for 60); supply {result.supply}")
print(f"unmet by cutoff: {result.unmet_by_cutoff}; cost {result.cost_total} {result.cost_unit}")
for flow in result.flows:
    print(f"  {flow.arc}: {flow.flow}")
for row in doc["conservation"]["by_supply"]:
    print(
        f"  {row['supply']}: dispatched {row['dispatched']}, held at origin {row['held_at_origin']}"
    )
for late in doc["excluded_late"]:
    print(f"  {late['arc']} arrives {late['late_by_s']} s late")
for limit in result.limiting:
    print(f"limited by: {limit['kind']} {limit['id']!r} (capacity {limit['capacity']})")

# status compares the on-time total with the whole supply, not with the store's order. Ask for 35 instead:
# the order is met, but 30 units stay in the warehouses, so the status is still partial.
smaller = samya.ShipmentScenario(
    scenario_id="saturday-promo-35",
    quantity_unit="units",
    supply=shipment.supply,
    deliveries=(samya.Delivery("opening", "STORE", DAY + "09:00:00Z", quantity=35),),
)
r = samya.solve_logistics(model, smaller)
print(
    f"order of 35: {r.status}, on time {r.on_time}, unmet by cutoff {r.unmet_by_cutoff}, cost {r.cost_total}"
)
```

<!-- include: examples/applications/expected/stock_before_deadline.txt -->
```text
status: partial (optimum)
on time: 40 (the store asked for 60); supply 65
unmet by cutoff: 25; cost 90 eur
  shuttle: 0
  truck-a: 30
  truck-b: 0
  van-b: 10
  a-stock: dispatched 30, held at origin 10
  b-stock: dispatched 10, held at origin 15
  truck-b arrives 900 s late
limited by: arc 'truck-a' (capacity 30)
limited by: arc 'van-b' (capacity 10)
order of 35: partial, on time 35, unmet by cutoff 30, cost 75
```

## Reading the answer

- **40 units arrive in time**: 30 on `truck-a` (08:30) and 10 on `van-b` (08:45). The store asked for 60.
- **`truck-b` is excluded**: it arrives 900 s after opening, so it cannot count, even though it is cheap and
  large.
- **The shuttle carries nothing.** Warehouse A already has more stock (40) than `truck-a` can carry (30), so
  moving B's stock to A would not get anything more to the store in time.
- **`limiting` names `truck-a` and `van-b`.** These are the trips whose size limits the answer. A bigger truck from
  A, or a second van from B, would raise the on-time total. More stock would not.
- **Cost 90 eur**: 30 × 2 + 10 × 3.
- **`unmet_by_cutoff` is 25**: the total supply (65) minus what arrived (40). It counts stock, not the store's
  order.

## The status compares with the supply, not the order

The last lines of the script ask again with an order of 35. The order is met (35 arrive), but the status is
still `partial`, because 30 units of supply stay in the warehouses. In SAMYA's logistics results, `complete`
means every unit of supply arrived on time. To check whether an order was met, compare `on_time` with the
delivery's quantity yourself.

## Questions to ask before you trust it

- **Are the times in UTC?** All times are UTC, in whole seconds. Convert local opening hours first.
- **Can the store receive everything at once?** If the dock can unload only so much at one time, add a
  `VertexCapacity` for the store at that instant.
- **Is storage limited?** By default goods can wait at a facility without limit. Give a `Facility` a `storage`
  value if not.

## Related

- [6. Moving things over time](../learn/06-logistics.md) walks through the method with a cancelled flight.
- [Logistics](../concepts/logistics.md) has the full rules.
