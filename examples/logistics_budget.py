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
