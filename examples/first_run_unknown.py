"""The first run again, but nobody measured how much the mirror already serves.

``used=None`` means "unknown". SAMYA does not guess and does not treat it as zero: the status is ``unknown``
and the result names the missing input. The numbers are synthetic.

    python first_run_unknown.py
"""

import samya

model = samya.CapacityModel(
    model_id="guide-mirror",
    unit="reads/min",
    routes=(samya.Route(id="mirror", capacity=50, used=None),),  # None: not measured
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

print(f"status:     {result.status.value}")
print(f"decided by: {result.decided_by}")
print(f"recovered:  {result.recovered}")
print(f"unmet:      {result.unmet}")
for missing in result.missing_inputs:
    print(f"missing:    {missing.input} ({missing.reason})")
