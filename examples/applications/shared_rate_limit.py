"""Where this applies: API gateways that share one upstream rate limit.

A payments service runs a gateway in three regions. The east gateway fails, and its 300 requests/min must move to
west and south. West has 150 requests/min spare, south 180. Every request, wherever it runs, makes one call to the
same card-network provider, and the provider has only 240 calls/min left under the service's contract. A request
served in west costs 3 (cents of transit), in south 1. The numbers are synthetic.

    python shared_rate_limit.py
"""

import samya

model = samya.CapacityModel(
    model_id="payment-gateways",
    unit="requests/min",
    cost_unit="cents",
    routes=(
        samya.Route(id="west", capacity=400, used=250, cost=3, uses=(samya.Use("provider"),)),
        samya.Route(id="south", capacity=300, used=120, cost=1, uses=(samya.Use("provider"),)),
    ),
    resources=(samya.Resource(id="provider", headroom=240, unit="calls/min"),),
)
outage = samya.OutageScenario(
    scenario_id="east-down",
    lost_route="east",
    demand=300,
    unit="requests/min",
    fallback_routes=("west", "south"),
    eligibility={"west": True, "south": True},
)

result = samya.allocate_capacity(model, outage)
print(f"status: {result.status.value} ({result.decided_by})")
print(f"recovered {result.recovered}, unmet {result.unmet} {result.unit}")
for report in result.routes:
    print(
        f"  {report.route}: spare {report.spare}, takes {report.recovered}, cost {report.cost_per_unit} each"
    )
print(f"cost: {result.cost_total} {result.cost_unit}")
for limit in result.limiting:
    print(f"limited by: {limit.kind} {limit.id!r}, {limit.available} available")

# What would raising the provider limit buy? Ask again with 330 calls/min left.
raised = samya.CapacityModel(
    model_id="payment-gateways",
    unit="requests/min",
    cost_unit="cents",
    routes=model.routes,
    resources=(samya.Resource(id="provider", headroom=330, unit="calls/min"),),
)
again = samya.allocate_capacity(raised, outage)
print(f"with 330 calls/min: {again.status.value}, recovered {again.recovered}, unmet {again.unmet}")
print("changed:", samya.compare(result, again).changed)
