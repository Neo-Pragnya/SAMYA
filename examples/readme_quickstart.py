"""The quick start in README.md: the guide mirror behind a shared index with 6 spare.

30 reads/min lose their route. The mirror can serve 50 and serves 35 (15 spare), but every read also uses a shared
index that has only 6 to spare. The numbers are synthetic.

    python readme_quickstart.py
"""

import samya

model = samya.CapacityModel(
    model_id="guide-mirror",
    unit="reads/min",
    routes=(samya.Route(id="mirror", capacity=50, used=35, resources=("index",)),),
    resources=(samya.Resource(id="index", headroom=6),),
)
outage = samya.OutageScenario(
    scenario_id="primary-lost",
    demand=30,
    unit="reads/min",
    fallback_routes=("mirror",),
    eligibility={"mirror": True},
)
result = samya.allocate_capacity(model, outage)
print(result.status, result.recovered, result.unmet)
print(result.limiting[0])
print(result.result_sha256)
