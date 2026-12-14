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


@pytest.mark.parametrize(
    "schema",
    [
        "samya.capacity-model/01",
        "samya.capacity-model/1.1",
        "samya.capacity-model/1.x",
        "samya.capacity-model/1.",
        "samya.capacity-model/+1",
        "samya.capacity-model/ 1",
    ],
)
def test_schema_names_take_only_the_documented_form(schema: str) -> None:
    """`samya.<kind>/<major>` exactly: no leading zero, no minor part (review #17)."""
    with pytest.raises(samya.ValidationError) as exc:
        samya.allocate_capacity(dataclasses.replace(guide_model(), schema=schema), outage())
    assert exc.value.code == "validation.schema"


@pytest.mark.parametrize("major", ["2", "18446744073709551616", "9" * 400])
def test_a_major_of_any_size_is_an_unsupported_version(major: str) -> None:
    """A major beyond 64 bits is a newer major, not a malformed name (review #17)."""
    model = dataclasses.replace(guide_model(), schema=f"samya.capacity-model/{major}")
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


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf")])
def test_non_finite_floats_are_a_typed_error_not_a_bare_value_error(bad: float) -> None:
    with pytest.raises(samya.ValidationError) as exc:
        samya.allocate_capacity(guide_model(capacity=bad), outage())  # type: ignore[arg-type]
    assert exc.value.code == "validation.invalid_number"
    with pytest.raises(samya.ValidationError):
        samya.digest({"a": bad})


def test_unencodable_and_too_deep_documents_are_typed_errors() -> None:
    deep: list[object] = []
    cursor = deep
    for _ in range(100_000):
        nxt: list[object] = []
        cursor.append(nxt)
        cursor = nxt
    for document in ({"a": {1, 2}}, {"a": deep}):
        with pytest.raises(samya.ValidationError) as exc:
            samya.digest(document)
        assert exc.value.code == "validation.invalid_json"


def test_digest_refuses_integers_the_core_would_read_as_floats() -> None:
    assert samya.digest({"a": 2**64 - 1}) != samya.digest({"a": 2**63})
    for big in (2**64, 10**40, -(2**63) - 1):
        with pytest.raises(samya.ValidationError) as exc:
            samya.digest({"a": [big]})
        assert exc.value.code == "validation.invalid_number"


def test_exact_fields_take_integers_beyond_64_bits() -> None:
    big = 10**30
    model = samya.ElasticModel.parallel(
        "big", (samya.Member("A", big, big * 3), samya.Member("B", big, big * 5))
    )
    result = samya.solve_fracture(model, samya.LoadScenario("s", samya.Control.force(big)))
    assert result.state == samya.FractureState.EQUILIBRIUM
    assert result.reaction_n == big


def test_fracture_values_longer_than_4300_digits_decode() -> None:
    d1 = "1/" + "9" * 2400 + "7"
    d2 = "1/" + "9" * 2400 + "1"
    model = samya.ElasticModel.parallel(
        "long", (samya.Member("A", d1, 1000), samya.Member("B", d2, 1000))
    )
    result = samya.solve_fracture(model, samya.LoadScenario("s", samya.Control.force(1)))
    assert result.extension_m is not None
    # more than 4300 decimal digits: past the default limit of CPython int(str)
    assert result.extension_m.numerator.bit_length() > 4300 * 3.33


def test_unknown_enum_values_are_typed_errors() -> None:
    lattice = samya.Lattice("l", "hexagonal", 2, 2)  # type: ignore[arg-type]
    with pytest.raises(samya.ValidationError) as exc:
        samya.build_lattice(lattice)
    assert exc.value.code == "validation.field"
    good = samya.Lattice("l", samya.LatticeKind.GRID, 2, 2, strength=5.0)
    scenario = samya.NetworkScenario(
        "s",
        samya.Tolerance(1e-9, 1e-12, 1.0),
        protocol="fastest",  # type: ignore[arg-type]
    )
    with pytest.raises(samya.ValidationError) as exc:
        samya.solve_fracture(samya.build_lattice(good), scenario)
    assert exc.value.code == "validation.field"
