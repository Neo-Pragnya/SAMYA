"""INT-ROUTES numeric projection through SAMYA's public API.

SAMYA takes the eligibility mask from its caller; these tests check only the numbers the allocator must give
for the routing application's cases.
"""

from __future__ import annotations

import dataclasses

import samya
from samya import AllocationStatus, LatencyComponent, Resource, Route, Use


def routes(index_calls_per_read: int = 1, b_uses_index: bool = True) -> samya.CapacityModel:
    b_uses = (Use("index", index_calls_per_read),) if b_uses_index else ()
    return samya.CapacityModel(
        model_id="guide-routes",
        unit="reads/min",
        routes=(
            Route("B", 15, 0, uses=b_uses),
            Route("C", 40, 0, uses=(Use("index", index_calls_per_read),)),
        ),
        resources=(Resource("index", 6, unit="index-calls/min"),),
    )


def request(c_eligible: bool, demand: int = 30) -> samya.OutageScenario:
    return samya.OutageScenario(
        scenario_id="needs-r7",
        demand=demand,
        unit="reads/min",
        fallback_routes=("B", "C"),
        eligibility={"B": True, "C": c_eligible},
        eligibility_ref="corpus revision r7",
        lost_route="A",
    )


def given(r: samya.AllocationResult) -> dict[str, int | None]:
    return {a.route: a.recovered for a in r.allocations}


def test_routes_ac01_ineligible_mirror_gets_nothing() -> None:
    """INT-ROUTES-AC01: B 15 free, C 40 free but ineligible, shared index 6: at most 6 to B and 0 to C.

    Not proven: how eligibility was decided (the revision check belongs to the caller); ranking behaviour.
    """
    r = samya.allocate_capacity(routes(), request(c_eligible=False))
    assert given(r) == {"B": 6, "C": 0}
    report = {x.route: x for x in r.routes}
    assert report["C"].excluded_by == "eligibility"
    assert ("eligibility", "C") in [(c.kind, c.id) for c in r.limiting]
    # Adding C's capacity would claim full recovery; the result does not.
    assert r.status is AllocationStatus.PARTIAL


def test_routes_ac02_eligible_mirror_still_bounded_by_the_index() -> None:
    """INT-ROUTES-AC02: C becomes eligible but shares the same six index calls/min: total at most 6.

    Not proven: counterfactual route tables beyond the single changed eligibility bit.
    """
    before = samya.allocate_capacity(routes(), request(c_eligible=False))
    after = samya.allocate_capacity(routes(), request(c_eligible=True))
    assert after.recovered == before.recovered == 6
    assert sum(v or 0 for v in given(after).values()) == 6
    assert [(c.kind, c.id) for c in after.limiting] == [("shared_resource", "index")]


def test_routes_ac03_two_index_calls_per_read() -> None:
    """INT-ROUTES-AC03: two mandatory index calls per read against 6 calls/min of headroom: at most 3 reads/min.

    Not proven: probabilistic retries (a retry rate would need its own declared model).
    """
    r = samya.allocate_capacity(routes(index_calls_per_read=2), request(c_eligible=True))
    assert r.recovered == 3
    (index,) = [c for c in r.constraints if c.kind == "shared_resource"]
    assert index.used == 6


def test_routes_ac04_upper_bounds_over_the_deadline_exclude_the_route() -> None:
    """INT-ROUTES-AC04: deadline 250 ms, declared upper bounds summing to 270 ms: excluded from the guaranteed set.

    Not proven: statistical on-time forecasts (a mean or distribution never qualifies for the guarantee).
    """
    bounds = (
        LatencyComponent("queue", 100),
        LatencyComponent("service", 80),
        LatencyComponent("network", 90),
    )
    model = dataclasses.replace(
        routes(b_uses_index=False),
        routes=(
            dataclasses.replace(routes(b_uses_index=False).routes[0], latency_ms=bounds),
            dataclasses.replace(
                routes(b_uses_index=False).routes[1],
                latency_ms=(LatencyComponent("all", 250),),
            ),
        ),
    )
    r = samya.allocate_capacity(model, dataclasses.replace(request(True), deadline_ms=250))
    report = {x.route: x for x in r.routes}
    assert (report["B"].excluded_by, report["B"].latency_upper_ms) == ("deadline", 270)
    # Exactly at the deadline is on time (inclusive).
    assert (report["C"].timeliness, report["C"].excluded_by) == ("guaranteed", None)
    assert given(r) == {"B": 0, "C": 6}
    # A mean is not a bound: the route is excluded from the guaranteed projection.
    mean = dataclasses.replace(
        model,
        routes=(
            model.routes[0],
            dataclasses.replace(model.routes[1], latency_ms=(LatencyComponent("all", 10, "mean"),)),
        ),
    )
    r = samya.allocate_capacity(mean, dataclasses.replace(request(True), deadline_ms=250))
    assert {x.route: x.excluded_by for x in r.routes} == {
        "B": "deadline",
        "C": "latency_not_bounded",
    }
    assert r.recovered == 0
    # No latency declared while a deadline is set: unknown, with the missing input named.
    bare = routes(b_uses_index=False)
    r = samya.allocate_capacity(bare, dataclasses.replace(request(False), deadline_ms=250))
    assert r.status is AllocationStatus.UNKNOWN
    assert r.missing_inputs[0].input == "routes/B/latency_ms"
