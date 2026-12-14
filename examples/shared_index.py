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
