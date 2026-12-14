"""SAM-LOGISTICS through the public API: on-time recovery on a time-expanded network."""

from __future__ import annotations

import dataclasses
import itertools

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import samya
from samya import Arc, Delivery, Facility, Supply, VertexCapacity

DAY = "2026-03-02T"


def network(dock: int | None = None, ground_arrives: str = "12:00:00") -> samya.LogisticsModel:
    """30 pallets stranded at 08:00: early flight 12 (11:30), ground 8 (noon), late flight 20 (12:15)."""
    src, t0 = ("DOCK", "08:00:01") if dock is not None else ("ORIGIN", "08:00:00")
    arcs = [
        Arc("early-flight", src, DAY + "09:00:00Z", "DEST", DAY + "11:30:00Z", 12, cost=40),
        Arc("ground", src, DAY + t0 + "Z", "DEST", DAY + ground_arrives + "Z", 8, cost=25),
        Arc("late-flight", src, DAY + "10:00:00Z", "DEST", DAY + "12:15:00Z", 20, cost=30),
    ]
    caps: tuple[VertexCapacity, ...] = ()
    if dock is not None:
        arcs.append(
            Arc(
                "load", "ORIGIN", DAY + "08:00:00Z", "DOCK", DAY + "08:00:01Z", 100, kind="handling"
            )
        )
        caps = (VertexCapacity("DOCK", DAY + "08:00:01Z", dock),)
    return samya.LogisticsModel(
        model_id="cancelled-flight",
        quantity_unit="pallets",
        cost_unit="usd",
        facilities=(Facility("ORIGIN"), Facility("DOCK"), Facility("DEST")),
        arcs=tuple(arcs),
        vertex_capacities=caps,
    )


def shipment(deadline: str = "12:00:00", quantity: int = 30) -> samya.ShipmentScenario:
    return samya.ShipmentScenario(
        scenario_id="cancellation",
        quantity_unit="pallets",
        supply=(Supply("stranded", "ORIGIN", DAY + "08:00:00Z", quantity),),
        deliveries=(Delivery("noon", "DEST", DAY + deadline + "Z"),),
    )


def flows(r: samya.LogisticsResult) -> dict[str, int | None]:
    return {f.arc: f.flow for f in r.flows}


def enumerate_on_time(
    caps: dict[str, int], on_time: set[str], dock: int | None, supply: int
) -> int:
    """Direct enumeration of pallets per route; only on-time routes count."""
    best = 0
    names = sorted(caps)
    for x in itertools.product(*(range(caps[n] + 1) for n in names)):
        loaded = sum(x)
        if loaded > supply or (dock is not None and loaded > dock):
            continue
        best = max(best, sum(v for n, v in zip(names, x, strict=True) if n in on_time))
    return best


def test_logistics_ac01_twenty_on_time_ten_unmet() -> None:
    """SAM-LOGISTICS-AC01: 30 pallets, on-time routes of 12 and 8 and a late route of 20: 20 on time, 10 unmet.

    Not proven: several commodities, crew or aircraft coupling, or stochastic delays (one integral commodity).
    """
    r = samya.solve_logistics(network(), shipment())
    assert (r.on_time, r.unmet_by_cutoff, r.status) == (20, 10, "partial")
    assert flows(r) == {"early-flight": 12, "ground": 8, "late-flight": 0}
    assert r.conservation == samya.Conservation(30, 20, 10, True, 0)
    assert r.excluded_late[0]["arc"] == "late-flight"
    assert r.excluded_late[0]["late_by_s"] == 900
    caps = {"early": 12, "ground": 8, "late": 20}
    assert enumerate_on_time(caps, {"early", "ground"}, None, 30) == r.on_time


def test_logistics_ac02_shared_dock_fifteen() -> None:
    """SAM-LOGISTICS-AC02: the same alternatives behind one shared dock of 15: 15 on time and 15 unmet.

    Not proven: dock throughput that varies over time (one vertex capacity at one instant).
    """
    r = samya.solve_logistics(network(dock=15), shipment())
    assert (r.on_time, r.unmet_by_cutoff) == (15, 15)
    assert r.conservation.balanced
    assert [(x["kind"], x["capacity"]) for x in r.limiting] == [("vertex_capacity", 15)]
    caps = {"early": 12, "ground": 8, "late": 20}
    assert enumerate_on_time(caps, {"early", "ground"}, 15, 30) == r.on_time
    # Equal per-pallet value: the cheaper route is filled first (8 ground at 25, 7 early at 40).
    assert flows(r)["ground"] == 8 and flows(r)["early-flight"] == 7
    assert r.cost_total == 8 * 25 + 7 * 40


def test_logistics_ac03_inclusive_noon_deadline() -> None:
    """SAM-LOGISTICS-AC03: arrival at exactly 12:00:00 is on time; 12:00:01 is late (seconds resolution).

    Not proven: time zones and clock changes (inputs are UTC instants; the caller converts local schedules).
    """
    assert samya.solve_logistics(network(), shipment()).on_time == 20
    late = samya.solve_logistics(network(ground_arrives="12:00:01"), shipment())
    assert late.on_time == 12
    assert {x["arc"]: x["late_by_s"] for x in late.excluded_late} == {
        "ground": 1,
        "late-flight": 900,
    }
    assert samya.solve_logistics(network(), shipment(deadline="11:59:59")).on_time == 12


def test_logistics_ac04_volume_then_cost_then_tie_order() -> None:
    """SAM-LOGISTICS-AC04: equal volume compares cost; equal cost applies the declared stable tie order.

    Not proven: that the tie rule matches an operator's preference (it is declared, not learned).
    """
    base = network()
    model = dataclasses.replace(
        base,
        arcs=(
            dataclasses.replace(base.arcs[0], capacity=10),
            dataclasses.replace(base.arcs[1], capacity=10),
            base.arcs[2],
        ),
    )
    r = samya.solve_logistics(model, shipment(quantity=10))
    assert flows(r)["ground"] == 10 and r.cost_total == 250
    same_cost = dataclasses.replace(
        model, arcs=(dataclasses.replace(model.arcs[0], cost=25), *model.arcs[1:])
    )
    r = samya.solve_logistics(same_cost, shipment(quantity=10))
    assert flows(r)["early-flight"] == 10  # default tie order: arc IDs sorted
    reordered = dataclasses.replace(
        shipment(quantity=10), tie_order=("ground", "early-flight", "late-flight")
    )
    r = samya.solve_logistics(same_cost, reordered)
    assert flows(r)["ground"] == 10
    assert r.to_dict()["tie_rule"]["tie_order"] == ["ground", "early-flight", "late-flight"]


def test_logistics_unknown_capacity_and_storage() -> None:
    """An unknown arc capacity that can change the on-time total gives unknown with bounds."""
    base = network()
    unknown = dataclasses.replace(
        base, arcs=(base.arcs[0], dataclasses.replace(base.arcs[1], capacity=None), base.arcs[2])
    )
    r = samya.solve_logistics(unknown, shipment())
    assert (r.status, r.on_time) == ("unknown", None)
    assert r.missing_inputs[0].input == "arcs/ground/capacity"
    assert r.to_dict()["bounds"] == {"on_time_at_least": 12, "on_time_at_most": 30}
    stored = dataclasses.replace(base, facilities=(Facility("ORIGIN", 0), *base.facilities[1:]))
    r = samya.solve_logistics(stored, shipment())
    # Nothing can wait at the origin past 08:00, and both flights leave later: only the truck at 08:00 runs.
    assert r.on_time == 8
    assert ("storage", "ORIGIN") in [(x["kind"], x["id"]) for x in r.limiting]


def test_status_compares_with_the_supply_and_a_delivery_quantity_is_a_cap() -> None:
    """``complete`` means every unit of supply arrived on time. A delivery's ``quantity`` caps what it accepts:
    an order of 15 that is filled while 15 pallets stay at the origin is ``partial``; the delivery's own
    ``on_time`` shows the order was filled and ``limiting`` names the cap (docs/open-questions.md, decision 11)."""
    capped = dataclasses.replace(
        shipment(), deliveries=(Delivery("noon", "DEST", DAY + "12:00:00Z", quantity=15),)
    )
    r = samya.solve_logistics(network(), capped)
    doc = r.to_dict()
    assert (r.status, r.on_time, r.unmet_by_cutoff, r.supply) == ("partial", 15, 15, 30)
    assert doc["deliveries"][0]["on_time"] == 15
    assert [(x["kind"], x["id"], x["capacity"]) for x in r.limiting] == [
        ("delivery_quantity", "noon", 15)
    ]
    exact = samya.solve_logistics(network(), shipment(quantity=20))
    assert (exact.status, exact.on_time, exact.unmet_by_cutoff) == ("complete", 20, 0)


def test_unresolved_unknown_keeps_the_plan_that_works_without_it() -> None:
    """An unknown capacity that cannot change the on-time total gives a known result whose plan and cost come
    from the solve with the unknown at 0 (a plan that works whatever it is), not the least cost: 10 pallets all
    take the early flight (40 usd each) although the unknown ground route costs 25 (decision 12)."""
    base = network()
    unknown = dataclasses.replace(
        base, arcs=(base.arcs[0], dataclasses.replace(base.arcs[1], capacity=None), base.arcs[2])
    )
    r = samya.solve_logistics(unknown, shipment(quantity=10))
    assert (r.status, r.on_time, r.cost_total) == ("complete", 10, 400)
    assert flows(r) == {"early-flight": 10, "ground": 0, "late-flight": 0}
    assert [u.input for u in r.unresolved_inputs] == ["arcs/ground/capacity"]
    assert any("plan uses known capacity only" in a for a in r.to_dict()["assumptions"])
    known = samya.solve_logistics(base, shipment(quantity=10))
    assert (known.cost_total, flows(known)["ground"]) == (280, 8)


def test_logistics_validation() -> None:
    """Bad references, reversed arcs and unit mismatches are validation errors."""
    base = network()
    reversed_arc = dataclasses.replace(
        base, arcs=(dataclasses.replace(base.arcs[0], arrive=DAY + "08:00:00Z"), *base.arcs[1:])
    )
    cases = [
        (reversed_arc, shipment(), "validation.domain"),
        (base, dataclasses.replace(shipment(), quantity_unit="boxes"), "validation.units"),
        (base, dataclasses.replace(shipment(), tie_order=("ground",)), "validation.field"),
        (
            base,
            dataclasses.replace(shipment(), deliveries=(Delivery("x", "MARS", DAY + "12:00:00Z"),)),
            "validation.unknown_reference",
        ),
    ]
    for model, scenario, code in cases:
        with pytest.raises(samya.ValidationError) as exc:
            samya.solve_logistics(model, scenario)
        assert exc.value.code == code


@settings(max_examples=40, deadline=None)
@given(
    st.lists(
        st.tuples(st.integers(0, 4), st.integers(0, 5), st.booleans()), min_size=1, max_size=4
    ),
    st.integers(0, 12),
    st.none() | st.integers(0, 10),
)
def test_logistics_ac01_property_equals_enumeration(
    routes: list[tuple[int, int, bool]], supply: int, dock: int | None
) -> None:
    """SAM-LOGISTICS-AC01: random route sets (capacity, cost, on time or late) match direct enumeration.

    Not proven: networks with intermediate hubs and holdover chains. The Rust property test
    flow.rs::ssp_equals_enumeration checks the min-cost max-flow on small generic graphs, not the time-expanded
    construction itself; the review's independent fuzz of that construction is not part of this suite.
    """
    arcs = []
    for k, (cap, cost, on_time) in enumerate(routes):
        arrive = DAY + ("11:00:00Z" if on_time else "13:00:00Z")
        arcs.append(Arc(f"r{k}", "ORIGIN", DAY + "08:00:00Z", "DEST", arrive, cap, cost=cost))
    caps: tuple[VertexCapacity, ...] = ()
    if dock is not None:
        caps = (VertexCapacity("ORIGIN", DAY + "08:00:00Z", dock),)
    model = samya.LogisticsModel(
        "random", "pallets", "usd", (Facility("ORIGIN"), Facility("DEST")), tuple(arcs), caps
    )
    r = samya.solve_logistics(model, shipment(quantity=supply))
    expected = enumerate_on_time(
        {f"r{k}": c for k, (c, _, _) in enumerate(routes)},
        {f"r{k}" for k, (_, _, t) in enumerate(routes) if t},
        dock,
        supply,
    )
    assert r.on_time == expected
    assert r.unmet_by_cutoff == supply - expected
    assert r.conservation.balanced


def _one_arc(supplies: list[int], cap: int, cost: int) -> dict[str, object]:
    model = {
        "schema": "samya.logistics-model/1",
        "model_id": "m",
        "quantity_unit": "u",
        "cost_unit": "usd",
        "facilities": [{"id": "A"}, {"id": "B"}],
        "arcs": [
            {
                "id": "e",
                "kind": "transport",
                "from": "A",
                "depart": "2026-03-02T08:00:00Z",
                "to": "B",
                "arrive": "2026-03-02T09:00:00Z",
                "capacity": cap,
                "cost": cost,
            }
        ],
    }
    scenario = {
        "schema": "samya.shipment-scenario/1",
        "scenario_id": "s",
        "quantity_unit": "u",
        "supply": [
            {"id": f"s{i}", "facility": "A", "at": "2026-03-02T08:00:00Z", "quantity": q}
            for i, q in enumerate(supplies)
        ],
        "deliveries": [{"id": "d", "facility": "B", "deadline": "2026-03-02T12:00:00Z"}],
    }
    return {"model": model, "scenario": scenario}


def test_cost_total_above_64_bits_is_exact_not_saturated() -> None:
    from samya._bridge import call

    r = call("solve_logistics", _one_arc([2**40], 2**40, 2**30))
    assert r["status"] == "complete"
    assert r["cost"]["total"] == str(2**70)


@pytest.mark.parametrize(
    ("supplies", "cap", "cost"),
    [
        ([2**62], 2**62, 0),  # was clamped to i64::MAX/4: half the goods reported unmet
        ([2**63, 2**63], 2**64 - 1, 0),  # supply total wrapped to 0
        ([2**52, 2**52], 2**53 - 1, 0),  # each fits, the total does not
        ([2**53 - 1], 2**53 - 1, 2**64 - 1),  # supply x cost within 2^117, accepted below
    ],
)
def test_quantities_beyond_exact_flow_arithmetic_are_refused(
    supplies: list[int], cap: int, cost: int
) -> None:
    from samya._bridge import call

    request = _one_arc(supplies, cap, cost)
    if supplies == [2**53 - 1]:
        r = call("solve_logistics", request)
        assert r["cost"]["total"] == str((2**53 - 1) * (2**64 - 1))
        return
    with pytest.raises(samya.ValidationError) as exc:
        call("solve_logistics", request)
    assert exc.value.code == "validation.invalid_number"


def _unit_arcs_into_one_facility(n: int) -> tuple[samya.LogisticsModel, samya.ShipmentScenario]:
    """The review's quadratic case: n unit arcs from one instant to n distinct arrival instants."""
    import datetime

    t0 = datetime.datetime(2026, 3, 2, 8, tzinfo=datetime.UTC)

    def at(seconds: int) -> str:
        return (t0 + datetime.timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")

    arcs = tuple(Arc(f"a{i:05d}", "O", at(0), "D", at(1 + i), 1, cost=1) for i in range(n))
    model = samya.LogisticsModel("q", "u", "c", (Facility("O"), Facility("D")), arcs)
    scenario = samya.ShipmentScenario(
        "s", "u", (Supply("s", "O", at(0), n),), (Delivery("d", "D", at(10 * n)),)
    )
    return model, scenario


def test_flow_work_budget_gives_resource_limited_with_bounds() -> None:
    """Review #15: the flow solve counts the arcs its shortest-path searches examine; past the scenario's
    ``max_flow_work`` it stops with ``resource_limited``, valid bounds and the work reached, never a hang."""
    model, scenario = _unit_arcs_into_one_facility(400)
    whole = samya.solve_logistics(model, scenario)
    assert (whole.status, whole.on_time) == ("complete", 400)
    assert "budget" not in whole.to_dict()
    limited = samya.solve_logistics(model, dataclasses.replace(scenario, max_flow_work=50_000))
    doc = limited.to_dict()
    assert limited.status == "resource_limited"
    assert doc["decided_by"] == "work_budget"
    assert (limited.on_time, limited.unmet_by_cutoff, limited.cost_total) == (None, None, None)
    assert {f.flow for f in limited.flows} == {None}
    assert doc["budget"]["max_flow_work"] == 50_000
    assert doc["budget"]["work_done"] > 50_000
    assert 0 < doc["bounds"]["on_time_at_least"] < 400
    assert doc["bounds"]["on_time_at_most"] == 400
    assert (
        samya.digest({k: v for k, v in doc.items() if k != "result_sha256"})
        == limited.result_sha256
    )
    roomy = samya.solve_logistics(model, dataclasses.replace(scenario, max_flow_work=10**9))
    assert (roomy.status, roomy.on_time, roomy.cost_total) == ("complete", 400, whole.cost_total)
    assert roomy.flows == whole.flows


def test_flow_work_budget_covers_the_optimistic_solve() -> None:
    """With an unknown input the second (optimistic) solve draws on the same budget."""
    base = network()
    unknown = dataclasses.replace(
        base, arcs=(base.arcs[0], dataclasses.replace(base.arcs[1], capacity=None), base.arcs[2])
    )
    r = samya.solve_logistics(unknown, dataclasses.replace(shipment(), max_flow_work=1))
    assert r.status == "resource_limited"
    assert r.missing_inputs[0].input == "arcs/ground/capacity"
    assert r.to_dict()["bounds"]["on_time_at_most"] == 30


def test_flow_work_budget_must_be_positive() -> None:
    with pytest.raises(samya.ValidationError) as exc:
        samya.solve_logistics(network(), dataclasses.replace(shipment(), max_flow_work=0))
    assert exc.value.code == "validation.domain"
    assert exc.value.path == "/scenario/max_flow_work"
