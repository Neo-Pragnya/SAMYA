"""Your first SAMYA run: can a mirror absorb the traffic of a lost route?

A service reads from a primary route. The primary is lost, so 30 reads/min must move to the mirror. The mirror
can serve 50 reads/min and already serves 35. The numbers are synthetic.

    python first_run.py
"""

import samya

# The model: what exists and what is measured. One route, "mirror", in reads per minute.
model = samya.CapacityModel(
    model_id="guide-mirror",
    unit="reads/min",
    routes=(samya.Route(id="mirror", capacity=50, used=35),),
)

# The scenario: what happened. 30 reads/min lost their route; the mirror is the approved fallback.
outage = samya.OutageScenario(
    scenario_id="primary-lost",
    lost_route="primary",
    demand=30,
    unit="reads/min",
    fallback_routes=("mirror",),
    eligibility={"mirror": True},
)

result = samya.allocate_capacity(model, outage)

print(f"status:     {result.status.value}")
print(f"decided by: {result.decided_by}")
print(f"recovered:  {result.recovered} {result.unit}")
print(f"unmet:      {result.unmet} {result.unit}")
for limit in result.limiting:
    print(f"limited by: {limit.kind} {limit.id!r}, {limit.available} available")
print(f"input:      {result.input_sha256}")
print(f"result:     {result.result_sha256}")
