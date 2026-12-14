"""A search that runs out of budget after it has already proved the best answer.

Two routes with spare 14 and 10 jobs/min, demand 30. With max_search_nodes=2 the search stops at its
budget, but its bounds already meet: nothing better than 24 exists. Since 0.1.1 the status is then the
decided one (partial here) with decided_by "proved_by_bounds", not resource_limited.

    python proved_by_bounds.py
"""

import samya

model = samya.CapacityModel(
    model_id="two-routes",
    unit="jobs/min",
    routes=(samya.Route(id="a", capacity=14, used=0), samya.Route(id="b", capacity=10, used=0)),
)
for budget in (2, 1000):
    scenario = samya.OutageScenario(
        scenario_id=f"budget-{budget}",
        demand=30,
        unit="jobs/min",
        fallback_routes=("a", "b"),
        eligibility={"a": True, "b": True},
        max_search_nodes=budget,
    )
    r = samya.allocate_capacity(model, scenario)
    if r.bounds is None or r.search is None:
        raise SystemExit("a multi-route answer carries bounds and search")
    print(f"budget {budget}: {r.status.value} ({r.decided_by}); recovered {r.recovered}")
    print(f"   bounds {r.bounds.recovered_at_least} to {r.bounds.recovered_at_most}")
    print(
        f"   search: {r.search.nodes} nodes, budget {r.search.budget}, exhausted {r.search.exhausted}"
    )
