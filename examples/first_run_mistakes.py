"""Three mistakes a first model often has, and the error SAMYA raises for each.

A bad input is an exception (``samya.ValidationError``) with a stable ``code`` and the JSON ``path`` of the
field. A valid input with a bad outcome is a status instead (see first_run_unknown.py).

    python first_run_mistakes.py
"""

import samya


def model(capacity=50):
    return samya.CapacityModel(
        model_id="guide-mirror",
        unit="reads/min",
        routes=(samya.Route(id="mirror", capacity=capacity, used=35),),
    )


def outage(unit="reads/min", eligibility=None):
    return samya.OutageScenario(
        scenario_id="primary-lost",
        lost_route="primary",
        demand=30,
        unit=unit,
        fallback_routes=("mirror",),
        eligibility={"mirror": True} if eligibility is None else eligibility,
    )


mistakes = {
    "a float where an integer belongs": (model(capacity=50.0), outage()),
    "demand in another unit": (model(), outage(unit="reads/s")),
    "eligibility left out": (model(), outage(eligibility={})),
}

for what, (m, o) in mistakes.items():
    try:
        samya.allocate_capacity(m, o)
    except samya.ValidationError as error:
        print(what)
        print(f"  code:    {error.code}")
        print(f"  path:    {error.path}")
        print(f"  message: {error.message}")
