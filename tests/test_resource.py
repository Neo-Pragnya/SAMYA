"""SAM-RESOURCE through the public API: multi-route allocation with shared resources."""

from __future__ import annotations

import itertools

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import samya
from samya import AllocationStatus, Resource, Route, Use


def mirrors(shared: int | None = 12, b_amount: int = 1, c_amount: int = 2) -> samya.CapacityModel:
    return samya.CapacityModel(
        model_id="mirrors",
        unit="reads/min",
        routes=(
            Route("B", 10, 0, uses=(Use("index", b_amount),)),
            Route("C", 10, 0, uses=(Use("index", c_amount),)),
        ),
        resources=(Resource("index", shared, unit="index-calls/min"),),
    )


def lost_a(demand: int = 30, **eligible: bool) -> samya.OutageScenario:
    elig = {"B": True, "C": True, **eligible}
    return samya.OutageScenario("a-lost", demand, "reads/min", ("B", "C"), elig, lost_route="A")


def by_route(r: samya.AllocationResult) -> dict[str, int | None]:
    return {a.route: a.recovered for a in r.allocations}


def test_resource_ac01_b_ten_c_one() -> None:
    """SAM-RESOURCE-AC01: B and C with headroom 10, a shared limit of 12, costs 1 and 2 give B=10, C=1.

    Not proven: objectives other than equal-value completed requests (a tenant priority would need its own
    objective); fractional rate allocations (the solver is integer-only).
    """
    r = samya.allocate_capacity(mirrors(), lost_a())
    assert by_route(r) == {"B": 10, "C": 1}
    assert (r.status, r.recovered, r.unmet) == (AllocationStatus.PARTIAL, 11, 19)
    # Independent endpoint estimates (10 + 10) exceed what the shared index allows.
    assert sum(c.capacity for c in r.constraints if c.kind == "route_capacity") == 20  # type: ignore[misc]
    # B is saturated (raising its headroom would raise the total) and the shared index is exhausted.
    assert [(c.kind, c.id) for c in r.limiting] == [
        ("route_capacity", "B"),
        ("shared_resource", "index"),
    ]
    assert "C" not in {c.id for c in r.limiting}


def test_resource_ac01_matches_enumeration_of_the_fixture() -> None:
    """SAM-RESOURCE-AC01: enumerating every integer (b, c) of the fixture gives the same unique maximum.

    Not proven: optimality on large instances beyond the property test's sizes (branch and bound is exact, but
    only small cases are enumerated).
    """
    feasible = [(b, c) for b, c in itertools.product(range(11), repeat=2) if b + 2 * c <= 12]
    best = max(b + c for b, c in feasible)
    assert [(b, c) for b, c in feasible if b + c == best] == [(10, 1)]
    r = samya.allocate_capacity(mirrors(), lost_a())
    assert (by_route(r)["B"], by_route(r)["C"]) == (10, 1)


def test_resource_ac02_one_constraint_two_incidences() -> None:
    """SAM-RESOURCE-AC02: a pool referenced by two routes is one constraint with both incidences.

    Not proven: how the caller discovered that the two routes share the pool (SAMYA takes the model as given).
    """
    r = samya.allocate_capacity(mirrors(), lost_a())
    shared = [c for c in r.constraints if c.kind == "shared_resource"]
    assert len(shared) == 1
    (index,) = shared
    assert [(i.route, i.amount, i.coefficient) for i in index.incidences] == [
        ("B", 1, 1),
        ("C", 2, 2),
    ]
    assert (index.capacity, index.used, index.slack, index.binding) == (12, 12, 0, True)


def test_resource_ac03_slots_without_occupancy_are_rejected() -> None:
    """SAM-RESOURCE-AC03: slots where reads/min are required and no occupancy time is a units error.

    Not proven: conversions with variable or stalled holding times (only a fixed occupancy is modeled).
    """
    pool = Resource("pool", 20, unit="slots", kind="concurrency")
    model = samya.CapacityModel(
        "pool",
        "reads/min",
        (Route("B", 15, 0, resources=("pool",)), Route("C", 15, 0, resources=("pool",))),
        (pool,),
    )
    with pytest.raises(samya.ValidationError) as exc:
        samya.allocate_capacity(model, lost_a())
    assert exc.value.code == "validation.units"
    model = samya.CapacityModel(
        "pool",
        "reads/min",
        (Route("B", 15, 0, uses=(Use("pool"),)), Route("C", 15, 0, uses=(Use("pool"),))),
        (pool,),
    )
    with pytest.raises(samya.ValidationError) as exc:
        samya.allocate_capacity(model, lost_a())
    assert exc.value.code == "validation.units"


def test_resource_ac03_unknown_occupancy_gives_unknown() -> None:
    """SAM-RESOURCE-AC03: an occupancy given as unknown (null) returns an unknown capacity naming the input.

    Not proven: the age of an occupancy estimate is checked only when the caller supplies observed_at.
    """
    pool = Resource("pool", 20, unit="slots", kind="concurrency")

    def model(occ: int | None, occ_c: int = 6) -> samya.CapacityModel:
        return samya.CapacityModel(
            "pool",
            "reads/min",
            (
                Route("B", 15, 0, uses=(Use("pool", occupancy_s=occ),)),
                Route("C", 15, 0, uses=(Use("pool", occupancy_s=occ_c),)),
            ),
            (pool,),
        )

    r = samya.allocate_capacity(model(None), lost_a())
    assert r.status is AllocationStatus.UNKNOWN
    assert r.recovered is None
    assert r.missing_inputs[0].input == "routes/B/uses/pool/occupancy_s"
    assert r.bounds == samya.Bounds(15, 30)
    # Six-second holding time: 20 slots support 200 requests/min, so the routes' own capacity binds.
    r = samya.allocate_capacity(model(6), lost_a())
    assert (r.recovered, r.unmet) == (30, 0)
    # Sixty-second holding time on both routes: 20 slots support 20 requests/min.
    r = samya.allocate_capacity(model(60, 60), lost_a(demand=30))
    assert r.recovered == 20
    # Mixed holding times: C (6 s) costs a tenth of B (60 s), so both fit: 15*6 + 15*60 = 990 <= 1200.
    r = samya.allocate_capacity(model(60), lost_a(demand=30))
    assert r.recovered == 30


def test_cost_then_declared_order_break_ties() -> None:
    """Equal totals: the cheaper route wins; equal cost: the earlier route in fallback_routes order."""
    model = samya.CapacityModel(
        "m",
        "reads/min",
        (Route("B", 10, 0, cost=3), Route("C", 10, 0, cost=1)),
        cost_unit="usd/request",
    )
    scenario = samya.OutageScenario("s", 10, "reads/min", ("B", "C"), {"B": True, "C": True})
    r = samya.allocate_capacity(model, scenario)
    assert by_route(r) == {"B": 0, "C": 10}
    assert (r.cost_total, r.cost_unit) == (10, "usd/request")
    model = samya.CapacityModel("m", "reads/min", (Route("B", 10, 0), Route("C", 10, 0)))
    assert by_route(samya.allocate_capacity(model, scenario)) == {"B": 10, "C": 0}
    flipped = samya.OutageScenario("s", 10, "reads/min", ("C", "B"), {"B": True, "C": True})
    assert by_route(samya.allocate_capacity(model, flipped)) == {"C": 10, "B": 0}


def test_unknown_that_cannot_change_the_total_is_unresolved_not_unknown() -> None:
    """An unknown headroom on a route the optimum does not need leaves the total known."""
    model = samya.CapacityModel(
        "m",
        "reads/min",
        (Route("B", 10, 0), Route("C", 10, 0, resources=("slow",))),
        (Resource("slow", None),),
    )
    r = samya.allocate_capacity(model, lost_a(demand=10))
    assert (r.status, r.recovered) == (AllocationStatus.COMPLETE, 10)
    assert [m.input for m in r.unresolved_inputs] == ["resources/slow/headroom"]
    assert r.missing_inputs == ()
    r = samya.allocate_capacity(model, lost_a(demand=15))
    assert r.status is AllocationStatus.UNKNOWN
    assert r.bounds == samya.Bounds(10, 15)


def test_ineligible_routes_are_never_consulted() -> None:
    """Eligibility first: unknowns on an ineligible route do not make the result unknown."""
    model = samya.CapacityModel("m", "reads/min", (Route("B", 15, 0), Route("C", None, None)))
    r = samya.allocate_capacity(model, lost_a(C=False))
    assert (r.status, r.recovered) == (AllocationStatus.PARTIAL, 15)
    assert r.unresolved_inputs == ()
    none = samya.allocate_capacity(model, lost_a(B=False, C=False))
    assert (none.status, none.recovered, none.decided_by) == (
        AllocationStatus.PARTIAL,
        0,
        "no_eligible_route",
    )
    zero = samya.allocate_capacity(model, lost_a(demand=0))
    assert (zero.status, zero.decided_by) == (AllocationStatus.COMPLETE, "zero_demand")


def test_search_budget_gives_resource_limited() -> None:
    """An exhausted search budget returns the best feasible allocation and an upper bound."""
    import dataclasses

    r = samya.allocate_capacity(mirrors(), dataclasses.replace(lost_a(), max_search_nodes=1))
    assert r.status is AllocationStatus.RESOURCE_LIMITED
    assert r.search is not None and r.search.exhausted
    assert r.bounds is not None and r.bounds.recovered_at_most >= r.bounds.recovered_at_least


def test_search_nodes_never_exceed_the_budget_of_a_solve() -> None:
    """``search.nodes`` counts the nodes the search ran: it stops at ``max_search_nodes`` and never reads one
    more. With an unknown input there are two solves, each with the whole budget, and ``nodes`` is their sum."""
    import dataclasses

    r = samya.allocate_capacity(mirrors(), dataclasses.replace(lost_a(), max_search_nodes=1))
    assert r.search is not None and r.search.exhausted
    assert (r.search.nodes, r.search.budget) == (1, 1)
    model = samya.CapacityModel(
        "m", "reads/min", tuple(Route(f"r{i}", None if i == 0 else 3, 0) for i in range(4))
    )
    names = tuple(route.id for route in model.routes)
    unknown = samya.allocate_capacity(
        model,
        samya.OutageScenario(
            "s", 20, "reads/min", names, dict.fromkeys(names, True), max_search_nodes=1
        ),
    )
    assert unknown.search is not None and unknown.search.exhausted
    assert unknown.search.nodes <= 2 * unknown.search.budget


def test_equal_bounds_reached_by_the_search_decide_the_status() -> None:
    """When the budget runs out after the search has reached an allocation that its bounds prove optimal (the
    total equals the upper bound, the cost equals the least cost of that total, and the search has passed every
    allocation that the route order prefers), the status is decided: ``decided_by`` is ``proved_by_bounds``
    and the allocation is the one a larger budget returns."""
    import dataclasses

    two = samya.CapacityModel("m", "reads/min", (Route("B", 14, 0), Route("C", 10, 0)))
    scenario = samya.OutageScenario("six", 30, "reads/min", ("B", "C"), {"B": True, "C": True})
    full = samya.allocate_capacity(two, scenario)
    tight = samya.allocate_capacity(two, dataclasses.replace(scenario, max_search_nodes=2))
    assert (full.status, full.decided_by) == (AllocationStatus.PARTIAL, "optimum")
    assert (tight.status, tight.decided_by) == (AllocationStatus.PARTIAL, "proved_by_bounds")
    assert tight.search is not None and tight.search.exhausted and tight.search.nodes == 2
    assert tight.bounds == full.bounds == samya.Bounds(24, 24)
    assert (by_route(tight), tight.recovered, tight.unmet, tight.limiting) == (
        by_route(full),
        full.recovered,
        full.unmet,
        full.limiting,
    )
    shared = samya.allocate_capacity(mirrors(), dataclasses.replace(lost_a(), max_search_nodes=2))
    assert (shared.status, shared.decided_by, by_route(shared)) == (
        AllocationStatus.PARTIAL,
        "proved_by_bounds",
        {"B": 10, "C": 1},
    )


@settings(max_examples=200, deadline=None)
@given(
    st.integers(1, 14),
    st.lists(st.tuples(st.integers(0, 5), st.integers(0, 2)), min_size=2, max_size=4),
    st.lists(
        st.tuples(st.integers(0, 9), st.lists(st.integers(0, 3), min_size=4, max_size=4)),
        max_size=2,
    ),
    st.integers(1, 8),
)
def test_a_decided_status_under_a_small_budget_is_the_enumerated_optimum(
    demand: int,
    routes: list[tuple[int, int]],
    rows: list[tuple[int, list[int]]],
    budget: int,
) -> None:
    """Whatever the budget, a result that is not ``resource_limited`` (decided by the search or proved by its
    bounds) is the brute-force optimum, ties included, and ``search.nodes`` never exceeds the budget."""
    n = len(routes)
    ids = [f"r{i}" for i in range(n)]
    model = samya.CapacityModel(
        "random",
        "reads/min",
        tuple(
            Route(
                ids[i],
                spare,
                0,
                uses=tuple(
                    Use(f"j{k}", coefs[i]) for k, (_, coefs) in enumerate(rows) if coefs[i] > 0
                ),
                cost=cost,
            )
            for i, (spare, cost) in enumerate(routes)
        ),
        tuple(Resource(f"j{k}", h) for k, (h, _) in enumerate(rows)),
        cost_unit="usd",
    )
    scenario = samya.OutageScenario(
        "s", demand, "reads/min", tuple(ids), dict.fromkeys(ids, True), max_search_nodes=budget
    )
    r = samya.allocate_capacity(model, scenario)
    assert r.search is not None and r.search.nodes <= budget
    if r.status is AllocationStatus.RESOURCE_LIMITED:
        assert r.decided_by == "budget_exhausted"
        return
    expected = _brute(
        demand,
        [s for s, _ in routes],
        [c for _, c in routes],
        [(h, coefs[:n]) for h, coefs in rows],
    )
    assert tuple(a.recovered for a in r.allocations) == expected
    assert r.decided_by in ("optimum", "proved_by_bounds")
    assert r.decided_by == ("proved_by_bounds" if r.search.exhausted else "optimum")


def test_single_route_documents_keep_the_single_route_path() -> None:
    """A one-route problem with single-route fields only is answered by the single-route solver."""
    model = samya.CapacityModel("m", "reads/min", (Route("B", 50, 35),))
    scenario = samya.OutageScenario("s", 30, "reads/min", ("B",), {"B": True})
    r = samya.allocate_capacity(model, scenario)
    assert r.solver.name == "samya.capacity.single-route"
    assert "constraints" not in r.to_dict()


def test_resource_validation() -> None:
    """Units and references are checked before solving."""
    bad_period = samya.CapacityModel(
        "m", "reads/min", (Route("B", 1, 0, uses=(Use("i"),)),), (Resource("i", 5, unit="calls/s"),)
    )
    cost_no_unit = samya.CapacityModel("m", "reads/min", (Route("B", 1, 0, cost=2),))
    rate_occ = samya.CapacityModel(
        "m", "reads/min", (Route("B", 1, 0, uses=(Use("i", occupancy_s=3),)),), (Resource("i", 5),)
    )
    ghost = samya.CapacityModel("m", "reads/min", (Route("B", 1, 0, uses=(Use("ghost"),)),))
    scenario = samya.OutageScenario("s", 1, "reads/min", ("B",), {"B": True})
    for model, code in [
        (bad_period, "validation.units"),
        (cost_no_unit, "validation.units"),
        (rate_occ, "validation.units"),
        (ghost, "validation.unknown_reference"),
    ]:
        with pytest.raises(samya.ValidationError) as exc:
            samya.allocate_capacity(model, scenario)
        assert exc.value.code == code


def _brute(
    demand: int, spares: list[int], costs: list[int], rows: list[tuple[int, list[int]]]
) -> tuple[int, ...]:
    best: tuple[int, int, tuple[int, ...]] | None = None
    for x in itertools.product(*(range(s + 1) for s in spares)):
        if sum(x) > demand:
            continue
        if any(sum(a * v for a, v in zip(coefs, x, strict=True)) > h for h, coefs in rows):
            continue
        key = (sum(x), -sum(c * v for c, v in zip(costs, x, strict=True)), x)
        if best is None or key > best:
            best = key
    assert best is not None
    return best[2]


@settings(max_examples=60, deadline=None)
@given(
    st.integers(0, 12),
    st.lists(st.tuples(st.integers(0, 5), st.integers(0, 3)), min_size=1, max_size=3),
    st.lists(
        st.tuples(st.integers(0, 9), st.lists(st.integers(0, 3), min_size=3, max_size=3)),
        max_size=2,
    ),
)
def test_resource_ac01_property_equals_brute_force(
    demand: int, routes: list[tuple[int, int]], rows: list[tuple[int, list[int]]]
) -> None:
    """SAM-RESOURCE-AC01: on random small instances the public API equals brute-force enumeration.

    Not proven: instances with more than three routes or two shared resources (enumeration grows quickly).
    """
    n = len(routes)
    ids = [f"r{i}" for i in range(n)]
    resources = tuple(Resource(f"j{k}", h) for k, (h, _) in enumerate(rows))
    model = samya.CapacityModel(
        "random",
        "reads/min",
        tuple(
            Route(
                ids[i],
                spare,
                0,
                uses=tuple(
                    Use(f"j{k}", coefs[i]) for k, (_, coefs) in enumerate(rows) if coefs[i] > 0
                ),
                cost=cost,
            )
            for i, (spare, cost) in enumerate(routes)
        ),
        resources,
        cost_unit="usd",
    )
    scenario = samya.OutageScenario("s", demand, "reads/min", tuple(ids), dict.fromkeys(ids, True))
    r = samya.allocate_capacity(model, scenario)
    expected = _brute(
        demand,
        [s for s, _ in routes],
        [c for _, c in routes],
        [(h, coefs[:n]) for h, coefs in rows],
    )
    assert tuple(a.recovered for a in r.allocations) == expected


def test_zero_spare_with_unknown_shared_headroom_is_unknown_on_both_paths() -> None:
    """Zero spare and an unknown shared headroom give ``unknown`` on the multi-route and single-route paths.

    Missing measurements are decided before bounds on both paths, so the unknown headroom is named even though
    no headroom value could raise the total above 0.
    """
    model = samya.CapacityModel(
        model_id="full",
        unit="reads/min",
        routes=(
            Route("B", 10, 10, uses=(Use("index", 1),)),
            Route("C", 10, 12, uses=(Use("index", 2),)),
        ),
        resources=(Resource("index", None, unit="index-calls/min"),),
    )
    multi = samya.allocate_capacity(model, lost_a())
    assert (multi.status, multi.recovered, multi.unmet) == (AllocationStatus.UNKNOWN, None, None)
    assert [m.input for m in multi.missing_inputs] == ["resources/index/headroom"]
    single_model = samya.CapacityModel(
        model_id="one",
        unit="reads/min",
        routes=(Route("B", 10, 10, resources=("index",)),),
        resources=(Resource("index", None),),
    )
    single = samya.allocate_capacity(
        single_model, samya.OutageScenario("a-lost", 30, "reads/min", ("B",), {"B": True})
    )
    assert single.status is AllocationStatus.UNKNOWN
    assert [m.input for m in single.missing_inputs] == ["resources/index/headroom"]


def test_unknown_input_is_resolved_only_when_the_known_routes_meet_the_demand() -> None:
    """An unknown capacity on C is listed as unresolved when B alone meets the demand, and is ``unknown`` otherwise."""
    model = samya.CapacityModel(
        model_id="mirrors",
        unit="reads/min",
        routes=(
            Route("B", 10, 0, uses=(Use("index", 1),)),
            Route("C", None, 0, uses=(Use("index", 2),)),
        ),
        resources=(Resource("index", 100, unit="index-calls/min"),),
    )
    met = samya.allocate_capacity(model, lost_a(10))
    assert (met.status, met.recovered) == (AllocationStatus.COMPLETE, 10)
    assert [u.input for u in met.unresolved_inputs or ()] == ["routes/C/capacity"]
    short = samya.allocate_capacity(model, lost_a(30))
    assert short.status is AllocationStatus.UNKNOWN
    assert [m.input for m in short.missing_inputs] == ["routes/C/capacity"]


def test_zero_occupancy_consumes_no_slots_and_does_not_crash() -> None:
    """A concurrency use with ``occupancy_s=0`` holds no slot-seconds: it must not reach a division by zero."""
    pool = Resource("pool", 4, unit="slots", kind="concurrency")
    model = samya.CapacityModel(
        "pool",
        "reads/min",
        (Route("B", 10, 0, uses=(Use("pool", 1, 0),)), Route("C", 10, 0)),
        (pool,),
    )
    result = samya.allocate_capacity(model, lost_a(demand=5))
    assert result.status == AllocationStatus.COMPLETE
    assert result.recovered == 5


def test_budget_exhausted_with_an_unknown_that_could_matter_lists_it_as_missing() -> None:
    """A `resource_limited` result whose incumbent falls short of demand lists the consulted unknowns under
    `missing_inputs` (they could still raise the total), never under `unresolved_inputs` ("did not matter")."""
    routes = tuple(
        Route(f"r{i}", None if i == 0 else 3, 0, uses=(Use("q", 1 + i % 2),)) for i in range(4)
    )
    model = samya.CapacityModel("m", "reads/min", routes, (Resource("q", 10),))
    names = tuple(r.id for r in routes)
    scenario = samya.OutageScenario(
        "s", 20, "reads/min", names, dict.fromkeys(names, True), max_search_nodes=1
    )
    r = samya.allocate_capacity(model, scenario)
    assert r.status == AllocationStatus.RESOURCE_LIMITED
    assert r.recovered is not None and r.recovered < 20
    assert [m.input for m in r.missing_inputs] == ["routes/r0/capacity"]
    assert r.to_dict()["unresolved_inputs"] == []


def test_costed_search_that_grows_with_demand_stops_at_its_node_budget() -> None:
    """Review #15: with costs the search takes about 2 x demand nodes; it is bounded by ``max_search_nodes``
    (default 10^6) and ends ``resource_limited`` with the incumbent and its bounds, never a long run."""

    def solve(demand: int, budget: int | None = None) -> samya.AllocationResult:
        model = samya.CapacityModel(
            model_id="m",
            unit="r",
            cost_unit="USD",
            routes=(Route("b", demand, 0, cost=2), Route("c", demand, 0, cost=1)),
        )
        scenario = samya.OutageScenario(
            "s", demand, "r", ("b", "c"), {"b": True, "c": True}, max_search_nodes=budget
        )
        return samya.allocate_capacity(model, scenario)

    small = solve(1000)
    assert small.search is not None
    assert (small.status, small.search.nodes) == (AllocationStatus.COMPLETE, 2002)
    for demand in (10**6, 2**40):
        r = solve(demand)
        assert r.search is not None and r.bounds is not None
        assert r.status is AllocationStatus.RESOURCE_LIMITED
        assert r.search.exhausted and r.search.nodes == 10**6
        assert r.bounds.recovered_at_least == r.bounds.recovered_at_most == demand
    assert solve(10**5, budget=1000).status is AllocationStatus.RESOURCE_LIMITED


def test_unknown_used_keeps_the_known_capacity_in_the_upper_bound() -> None:
    """Review #21: ``used`` is a count, so a route's spare is at most its known capacity even when ``used`` is
    unknown. Two routes of capacity 5 and 3 cannot recover more than 8 of a demand of 20."""
    model = samya.CapacityModel(
        model_id="m", unit="r", routes=(Route("a", 5, None), Route("b", 3, 0))
    )
    scenario = samya.OutageScenario("s", 20, "r", ("a", "b"), {"a": True, "b": True})
    r = samya.allocate_capacity(model, scenario)
    assert r.status is AllocationStatus.UNKNOWN
    assert r.bounds == samya.Bounds(recovered_at_least=3, recovered_at_most=8)


_UNKNOWN = st.one_of(st.none(), st.integers(0, 5))


@settings(max_examples=150, deadline=None)
@given(
    st.integers(0, 10),
    st.lists(st.tuples(_UNKNOWN, _UNKNOWN, st.integers(0, 2)), min_size=2, max_size=3),
    st.lists(st.tuples(_UNKNOWN, st.lists(st.integers(0, 2), min_size=3, max_size=3)), max_size=2),
)
def test_bounds_with_unknown_inputs_bracket_every_completion(
    demand: int,
    routes: list[tuple[int | None, int | None, int]],
    rows: list[tuple[int | None, list[int]]],
) -> None:
    """Review #21, property: ``recovered_at_least`` is the optimum with every unknown at its least (capacity 0,
    used unbounded, headroom 0) and ``recovered_at_most`` the optimum with every unknown at its most (capacity
    unbounded, used 0, headroom unbounded), each by brute force: so the bounds bracket the optimum of every
    completion of the unknowns, and neither is looser than it must be."""
    n = len(routes)
    ids = [f"r{i}" for i in range(n)]
    model = samya.CapacityModel(
        "random",
        "r",
        tuple(
            Route(
                ids[i],
                cap,
                used,
                uses=tuple(Use(f"j{k}", c[i]) for k, (_, c) in enumerate(rows) if c[i] > 0),
                cost=cost,
            )
            for i, (cap, used, cost) in enumerate(routes)
        ),
        tuple(Resource(f"j{k}", h) for k, (h, _) in enumerate(rows)),
        cost_unit="usd",
    )
    scenario = samya.OutageScenario("s", demand, "r", tuple(ids), dict.fromkeys(ids, True))
    r = samya.allocate_capacity(model, scenario)

    def optimum(most: bool) -> int:
        spares = []
        for cap, used, _ in routes:
            if cap is None:
                spares.append(demand if most else 0)
            elif used is None:
                spares.append(cap if most else 0)
            else:
                spares.append(max(0, cap - used))
        limits = [((10 * demand + 10 if most else 0) if h is None else h, c[:n]) for h, c in rows]
        return sum(_brute(demand, spares, [c for _, _, c in routes], limits))

    low, high = optimum(False), optimum(True)
    if r.status is AllocationStatus.UNKNOWN:
        assert r.bounds == samya.Bounds(low, high)
    else:
        assert r.recovered == low == high or (r.recovered == low == demand)
