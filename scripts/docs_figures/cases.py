"""The real inputs the figures and explainers share, and small helpers that run them.

The guide-mirror case is the docs' running example: a service loses its primary route and asks how much of its
traffic one mirror can take. Every helper returns the package's real result; nothing here computes an answer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import samya

__all__ = ["OMIT", "GuideRun", "guide", "require"]

#: Leave the shared index out of the model entirely (not modelled), as opposed to None (unknown).
OMIT = "omit"


@dataclass(frozen=True)
class GuideRun:
    model: samya.CapacityModel
    scenario: samya.OutageScenario
    result: samya.AllocationResult


def guide(
    demand: int = 30,
    *,
    capacity: int | None = 50,
    used: int | None = 35,
    headroom: int | str | None = OMIT,
    eligible: bool = True,
    model_id: str = "guide-mirror",
) -> GuideRun:
    """Run the guide-mirror case with these inputs and return the model, the scenario and the real result."""
    if headroom == OMIT:
        route = samya.Route(id="mirror", capacity=capacity, used=used)
        resources: tuple[samya.Resource, ...] = ()
    else:
        if isinstance(headroom, str):
            raise ValueError(f"headroom must be an int, None or OMIT, not {headroom!r}")
        route = samya.Route(id="mirror", capacity=capacity, used=used, resources=("index",))
        resources = (samya.Resource(id="index", headroom=headroom),)
    model = samya.CapacityModel(
        model_id=model_id, unit="reads/min", routes=(route,), resources=resources
    )
    scenario = samya.OutageScenario(
        scenario_id="primary-lost",
        lost_route="primary",
        demand=demand,
        unit="reads/min",
        fallback_routes=("mirror",),
        eligibility={"mirror": eligible},
    )
    return GuideRun(model, scenario, samya.allocate_capacity(model, scenario))


def require(condition: bool, message: str) -> None:
    """Stop the build when a real result is not what the figure is drawn for (the figure would be wrong)."""
    if not condition:
        raise SystemExit(f"figure input check failed: {message}")


def conserved(result: Any) -> bool:
    """recovered + unmet == demand, for a result whose recovered total is known."""
    return result.recovered is not None and result.recovered + result.unmet == result.demand


@dataclass(frozen=True)
class RoutesRun:
    model: samya.CapacityModel
    scenario: samya.OutageScenario
    result: samya.AllocationResult


def mirrors(demand: int = 30, headroom: int | None = 12) -> RoutesRun:
    """Two mirrors B and C (10 spare each) behind one shared index; one read on C costs 2 index calls."""
    model = samya.CapacityModel(
        model_id="mirrors",
        unit="reads/min",
        routes=(
            samya.Route(id="B", capacity=10, used=0, uses=(samya.Use("index", amount=1),)),
            samya.Route(id="C", capacity=10, used=0, uses=(samya.Use("index", amount=2),)),
        ),
        resources=(samya.Resource(id="index", headroom=headroom, unit="index-calls/min"),),
    )
    scenario = samya.OutageScenario(
        scenario_id="a-lost",
        lost_route="A",
        demand=demand,
        unit="reads/min",
        fallback_routes=("B", "C"),
        eligibility={"B": True, "C": True},
    )
    return RoutesRun(model, scenario, samya.allocate_capacity(model, scenario))


def route_pool(max_search_nodes: int = 5) -> RoutesRun:
    """Eight fallback routes sharing three resources, 200 jobs/min to place, and a search budget of
    ``max_search_nodes`` nodes: with 5 the search stops early (resource_limited, bounds 26-29)."""
    routes = tuple(
        samya.Route(
            id=f"r{i}",
            capacity=7 + (i * 5) % 11,
            used=0,
            uses=tuple(
                samya.Use(f"res{j}", amount=1 + ((i + j) % 3)) for j in range(3) if (i + j) % 2 == 0
            ),
        )
        for i in range(8)
    )
    model = samya.CapacityModel(
        model_id="pool",
        unit="jobs/min",
        routes=routes,
        resources=tuple(samya.Resource(f"res{j}", 20 + 3 * j, unit="calls/min") for j in range(3)),
    )
    scenario = samya.OutageScenario(
        scenario_id=f"budget-{max_search_nodes}",
        demand=200,
        unit="jobs/min",
        fallback_routes=tuple(r.id for r in routes),
        eligibility={r.id: True for r in routes},
        max_search_nodes=max_search_nodes,
    )
    return RoutesRun(model, scenario, samya.allocate_capacity(model, scenario))


@dataclass(frozen=True)
class LogisticsRun:
    model: samya.LogisticsModel
    scenario: samya.ShipmentScenario
    result: samya.LogisticsResult


DAY = "2026-03-02T"


def cancelled_flight(
    quantity: int = 30, *, ground_capacity: int | None = 8, ground_arrives: str = "12:00:00"
) -> LogisticsRun:
    """Thirty pallets stranded at ORIGIN at 08:00, due at DEST by noon (inclusive). Three ways to get there:
    an early flight (12 pallets, lands 11:30), ground (8, arrives 12:00:00) and a late flight (20, lands 12:15)."""
    model = samya.LogisticsModel(
        model_id="cancelled-flight",
        quantity_unit="pallets",
        cost_unit="usd",
        facilities=(samya.Facility("ORIGIN"), samya.Facility("DEST")),
        arcs=(
            samya.Arc(
                "early-flight", "ORIGIN", DAY + "09:00:00Z", "DEST", DAY + "11:30:00Z", 12, 40
            ),
            samya.Arc(
                "ground",
                "ORIGIN",
                DAY + "08:00:00Z",
                "DEST",
                DAY + ground_arrives + "Z",
                ground_capacity,
                25,
            ),
            samya.Arc(
                "late-flight", "ORIGIN", DAY + "10:00:00Z", "DEST", DAY + "12:15:00Z", 20, 30
            ),
        ),
    )
    scenario = samya.ShipmentScenario(
        scenario_id="cancellation",
        quantity_unit="pallets",
        supply=(samya.Supply("stranded", "ORIGIN", DAY + "08:00:00Z", quantity),),
        deliveries=(samya.Delivery("noon", "DEST", DAY + "12:00:00Z"),),
    )
    return LogisticsRun(model, scenario, samya.solve_logistics(model, scenario))
