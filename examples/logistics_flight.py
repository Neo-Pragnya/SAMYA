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
