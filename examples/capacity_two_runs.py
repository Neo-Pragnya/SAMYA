"""Ask SAMYA the same capacity question twice: once with more demand than spare, once with less.

The mirror can serve 50 reads/min and already serves 35. First 30 reads/min need a new route, then 10.
The numbers are synthetic. This is the run behind the figure docs/assets/figures/capacity-fill.svg.

    python capacity_two_runs.py
"""

import samya

model = samya.CapacityModel(
    model_id="guide-mirror",
    unit="reads/min",
    routes=(samya.Route(id="mirror", capacity=50, used=35),),
)

for demand in (30, 10):
    outage = samya.OutageScenario(
        scenario_id="primary-lost",
        lost_route="primary",
        demand=demand,
        unit="reads/min",
        fallback_routes=("mirror",),
        eligibility={"mirror": True},
    )
    result = samya.allocate_capacity(model, outage)
    print(
        f"demand {result.demand}: {result.status.value}, "
        f"recovered {result.recovered}, unmet {result.unmet}"
    )
