"""Validation errors and versioned envelopes."""

from __future__ import annotations

import dataclasses

import pytest

import samya
from conftest import guide_model, load, outage, three_cables
from samya import _bridge
from samya.errors import SamyaError, error_from_payload


def test_unsupported_schema_major_is_rejected_first() -> None:
    model = dataclasses.replace(guide_model(), schema="samya.capacity-model/2", routes=())
    with pytest.raises(samya.UnsupportedVersionError) as exc:
        samya.allocate_capacity(model, outage())
    assert exc.value.code == "unsupported.schema_version"
    assert exc.value.details["supported_major"] == 1


def test_wrong_schema_name() -> None:
    with pytest.raises(samya.ValidationError) as exc:
        samya.allocate_capacity(
            dataclasses.replace(guide_model(), schema="samya.elastic-model/1"), outage()
        )
    assert exc.value.code == "validation.schema"


@pytest.mark.parametrize(
    ("model", "scenario", "code"),
    [
        (guide_model(capacity=-5), outage(), "validation.negative_quantity"),
        (guide_model(), dataclasses.replace(outage(), unit="reads/s"), "validation.units"),
        (guide_model(), dataclasses.replace(outage(), eligibility={}), "validation.field"),
        (
            guide_model(),
            dataclasses.replace(outage(), fallback_routes=("ghost",)),
            "validation.unknown_reference",
        ),
        (
            guide_model(),
            dataclasses.replace(outage(), model_sha256="0" * 64),
            "validation.model_digest_mismatch",
        ),
        (
            guide_model(),
            dataclasses.replace(outage(), as_of="2026-02-30T00:00:00Z"),
            "validation.timestamp",
        ),
        (
            dataclasses.replace(
                guide_model(), routes=(samya.Route("a", 1, 0), samya.Route("a", 1, 0))
            ),
            outage(),
            "validation.duplicate_id",
        ),
    ],
)
def test_capacity_validation(
    model: samya.CapacityModel, scenario: samya.OutageScenario, code: str
) -> None:
    with pytest.raises(samya.ValidationError) as exc:
        samya.allocate_capacity(model, scenario)
    assert exc.value.code == code
    assert exc.value.path.startswith("/")
    assert code in str(exc.value)


def test_several_fallbacks_take_the_multi_route_solver() -> None:
    # Several fallbacks were once refused (unsupported.feature); the multi-route solver (SAM-RESOURCE) allocates across them.
    model = dataclasses.replace(
        guide_model(), routes=(samya.Route("mirror", 50, 35), samya.Route("b", 5, 0))
    )
    scenario = dataclasses.replace(
        outage(), fallback_routes=("mirror", "b"), eligibility={"mirror": True, "b": True}
    )
    r = samya.allocate_capacity(model, scenario)
    assert (r.recovered, r.unmet) == (20, 10)
    assert r.solver.name == "samya.capacity.multi-route"


def test_fracture_validation() -> None:
    with pytest.raises(samya.ValidationError) as exc:
        samya.solve_fracture(three_cables((3, -5, 8)), load(samya.Control.force(9)))
    assert exc.value.code == "validation.negative_quantity"
    with pytest.raises(samya.ValidationError) as exc:
        samya.solve_fracture(three_cables(), load(samya.Control.force(9.6)))  # type: ignore[arg-type]
    assert exc.value.code == "validation.invalid_number"
    with pytest.raises(samya.ValidationError) as exc:
        samya.solve_fracture(three_cables(), load(samya.Control.force(9), budget=0))
    assert exc.value.code == "validation.domain"
    network = dataclasses.replace(three_cables(), topology=samya.Topology.NETWORK, dimension=1)
    with pytest.raises(samya.ValidationError):
        samya.solve_fracture(network, load(samya.Control.force(9)))


def test_mixed_units_in_scenario_are_rejected() -> None:
    model = three_cables()
    bad = dataclasses.replace(model, units=samya.Units(length="mm"))
    with pytest.raises(samya.ValidationError) as exc:
        samya.solve_fracture(bad, load(samya.Control.force(9)))
    assert exc.value.code == "validation.units"


def test_bad_json_and_unknown_operation_through_the_bridge() -> None:
    with pytest.raises(samya.UnsupportedFeatureError):
        _bridge.call("teleport", {})
    with pytest.raises(samya.ValidationError) as exc:
        _bridge.call("allocate_capacity", {"model": {}})
    assert exc.value.code == "validation.field"


def test_error_mapping() -> None:
    assert type(error_from_payload({"code": "internal"})) is SamyaError
    assert isinstance(
        error_from_payload({"code": "unsupported.feature"}), samya.UnsupportedFeatureError
    )
    assert isinstance(error_from_payload({}), SamyaError)
