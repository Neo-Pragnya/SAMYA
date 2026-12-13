"""Shared fixtures. No test writes outside its tmp_path."""

from __future__ import annotations

from typing import Any

import pytest

import samya


def guide_model(
    capacity: samya.capacity.Quantity = 50,
    used: samya.capacity.Quantity = 35,
    headroom: samya.capacity.Quantity | str = "omitted",
) -> samya.CapacityModel:
    """The guide-mirror model: one fallback route, optionally behind a shared index."""
    if headroom == "omitted":
        return samya.CapacityModel(
            model_id="guide-mirror",
            unit="reads/min",
            routes=(samya.Route(id="mirror", capacity=capacity, used=used),),
        )
    assert not isinstance(headroom, str)
    return samya.CapacityModel(
        model_id="guide-mirror",
        unit="reads/min",
        routes=(samya.Route(id="mirror", capacity=capacity, used=used, resources=("index",)),),
        resources=(samya.Resource(id="index", headroom=headroom),),
    )


def outage(demand: int = 30, eligible: bool = True, **extra: Any) -> samya.OutageScenario:
    return samya.OutageScenario(
        scenario_id="primary-lost",
        demand=demand,
        unit="reads/min",
        fallback_routes=("mirror",),
        eligibility={"mirror": eligible},
        lost_route="primary",
        **extra,
    )


def three_cables(limits: tuple[int, int, int] = (3, 5, 8)) -> samya.ElasticModel:
    return samya.ElasticModel.parallel(
        "three-cables",
        tuple(
            samya.Member(id=name, stiffness=10, strength=limit)
            for name, limit in zip("ABC", limits, strict=True)
        ),
    )


def load(
    control: samya.Control,
    protocol: samya.Protocol = samya.Protocol.BATCH,
    budget: int | None = None,
) -> samya.LoadScenario:
    return samya.LoadScenario(
        scenario_id="load",
        control=control,
        protocol=protocol,
        max_equilibrium_solves=budget,
    )


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path: object, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
