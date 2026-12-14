"""Answers that are not a plain yes: unknown, expired, and resource_limited.

Three cases with synthetic numbers; the third runs twice. Each run prints the status and the field that tells
your code what to do next.

    python when_not_ok.py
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


def mirror(used: int | samya.Measurement | None) -> samya.CapacityModel:
    return samya.CapacityModel(
        model_id="guide-mirror",
        unit="reads/min",
        routes=(samya.Route(id="mirror", capacity=50, used=used),),
    )


# 1. Not measured: used is None.
r = samya.allocate_capacity(mirror(None), outage)
print(f"1. {r.status.value} ({r.decided_by}); recovered {r.recovered}")
for m in r.missing_inputs:
    print(f"   missing {m.input}: {m.reason}")

# 2. Measured, but the reading has expired. Keep its time with Measurement, and give the scenario's as_of time.
stale = samya.Measurement(None, observed_at="2026-03-02T11:45:00Z", note="expired")
at_noon = samya.OutageScenario(
    scenario_id="primary-lost",
    lost_route="primary",
    demand=30,
    unit="reads/min",
    fallback_routes=("mirror",),
    eligibility={"mirror": True},
    as_of="2026-03-02T12:00:00Z",
)
r = samya.allocate_capacity(mirror(stale), at_noon)
print(f"2. {r.status.value} ({r.decided_by}); recovered {r.recovered}")
for m in r.missing_inputs:
    print(f"   missing {m.input}: {m.reason}, observed {m.observed_at}, {m.age_s} s old")

# 3. A search that stops at its budget. Eight routes share three resources; max_search_nodes is 5.
routes = tuple(
    samya.Route(
        id=f"r{i}",
        capacity=7 + (i * 5) % 11,
        used=0,
        uses=tuple(
            samya.Use(f"res{j}", amount=1 + (i + j) % 3) for j in range(3) if (i + j) % 2 == 0
        ),
    )
    for i in range(8)
)
pool = samya.CapacityModel(
    model_id="pool",
    unit="jobs/min",
    routes=routes,
    resources=tuple(samya.Resource(f"res{j}", 20 + 3 * j, unit="calls/min") for j in range(3)),
)
for budget in (5, 1000):
    scenario = samya.OutageScenario(
        scenario_id=f"budget-{budget}",
        demand=200,
        unit="jobs/min",
        fallback_routes=tuple(route.id for route in routes),
        eligibility={route.id: True for route in routes},
        max_search_nodes=budget,
    )
    r = samya.allocate_capacity(pool, scenario)
    if r.bounds is None or r.search is None:
        raise SystemExit("a multi-route answer carries bounds and search")
    print(f"3. budget {budget}: {r.status.value} ({r.decided_by}); recovered {r.recovered}")
    print(f"   bounds {r.bounds.recovered_at_least} to {r.bounds.recovered_at_most}")
    print(
        f"   search: {r.search.nodes} nodes, budget {r.search.budget}, exhausted {r.search.exhausted}"
    )
