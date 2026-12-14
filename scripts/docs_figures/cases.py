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
