"""Inputs that SAMYA refuses, and how to read the error.

A refused input raises samya.ValidationError (a samya.SamyaError) before any solving. The error has a stable
``code`` for programs, a ``message`` for people and a ``path`` to the field. The numbers are synthetic.

    python errors.py
"""

import samya

outage = samya.OutageScenario(
    scenario_id="primary-lost",
    lost_route="primary",
    demand=30,
    unit="reads/min",
    fallback_routes=("mirror",),
    eligibility={"mirror": True},
)

bad_models = {
    "negative capacity": samya.CapacityModel(
        model_id="m", unit="reads/min", routes=(samya.Route(id="mirror", capacity=-50, used=35),)
    ),
    "units differ": samya.CapacityModel(
        model_id="m", unit="reads/s", routes=(samya.Route(id="mirror", capacity=50, used=35),)
    ),
    "fallback route not in the model": samya.CapacityModel(
        model_id="m", unit="reads/min", routes=(samya.Route(id="replica", capacity=50, used=35),)
    ),
}

for name, model in bad_models.items():
    try:
        samya.allocate_capacity(model, outage)
    except samya.ValidationError as error:
        print(name)
        print("  code:   ", error.code)
        print("  path:   ", error.path)
        print("  message:", error.message)
