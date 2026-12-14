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
