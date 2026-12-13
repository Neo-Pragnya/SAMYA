"""Differential tests: the Rust core's conformance projection equals the specification's reference oracle on
generated inputs, and the vendored golden vectors pass."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import samya

REPO = Path(__file__).resolve().parents[1]


def _reference() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "samya_reference", REPO / "conformance" / "reference.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


REF = _reference()
VECTORS: list[dict[str, Any]] = json.loads((REPO / "conformance" / "vectors.json").read_text())[
    "vectors"
]


@pytest.mark.parametrize("vector", VECTORS, ids=[v["id"] for v in VECTORS])
def test_golden_vector(vector: dict[str, Any]) -> None:
    actual = samya.run_conformance(vector["operation"], vector["input"])
    assert json.dumps(actual, sort_keys=True) == json.dumps(vector["expected"], sort_keys=True)


maybe = st.one_of(st.none(), st.integers(0, 10**6))


@st.composite
def capacity_inputs(draw: st.DrawFn) -> dict[str, Any]:
    data: dict[str, Any] = {
        "demand": draw(st.integers(0, 10**6)),
        "capacity": draw(maybe),
        "used": draw(maybe),
        "eligible": draw(st.booleans()),
        "unit": "reads/min",
    }
    if draw(st.booleans()):
        data["shared_headroom"] = draw(maybe)
    return data


@settings(max_examples=300)
@given(capacity_inputs())
def test_capacity_matches_reference(data: dict[str, Any]) -> None:
    assert samya.run_conformance("capacity", data) == REF.capacity(data)


decimal = st.decimals(min_value=0, max_value=500, places=3, allow_nan=False, allow_infinity=False)


@st.composite
def fracture_inputs(draw: st.DrawFn) -> dict[str, Any]:
    n = draw(st.integers(1, 8))
    ids = draw(
        st.lists(
            st.text("ABCDEFGHxyz", min_size=1, max_size=3), min_size=n, max_size=n, unique=True
        )
    )
    return {
        "control": draw(st.sampled_from(["force_N", "extension_m"])),
        "value": str(draw(decimal)),
        "members": [
            {"id": i, "k": draw(st.integers(1, 50)), "limit": draw(st.integers(1, 80))} for i in ids
        ],
    }


@settings(max_examples=300)
@given(fracture_inputs())
def test_fracture_matches_reference(data: dict[str, Any]) -> None:
    assert samya.run_conformance("fracture", data) == REF.fracture(data)


@pytest.mark.parametrize(
    "bad",
    [
        {"demand": -1, "capacity": 1, "used": 0, "eligible": True, "unit": "reads/min"},
        {"demand": 1, "capacity": -1, "used": 0, "eligible": True, "unit": "reads/min"},
        {"demand": 1, "capacity": 1, "used": 0, "eligible": 1, "unit": "reads/min"},
        {"demand": 1, "capacity": 1, "used": 0, "eligible": True, "unit": "reads/s"},
        {"demand": 1.5, "capacity": 1, "used": 0, "eligible": True, "unit": "reads/min"},
        {"demand": True, "capacity": 1, "used": 0, "eligible": True, "unit": "reads/min"},
    ],
)
def test_invalid_capacity_inputs_fail_in_both(bad: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        REF.capacity(bad)
    with pytest.raises(samya.ValidationError):
        samya.run_conformance("capacity", bad)


@pytest.mark.parametrize(
    "bad",
    [
        {"control": "force_N", "value": "-1", "members": [{"id": "A", "k": 1, "limit": 1}]},
        {"control": "force_N", "value": "1", "members": []},
        {"control": "force_N", "value": "1", "members": [{"id": "A", "k": 0, "limit": 1}]},
        {"control": "force_N", "value": "1", "members": [{"id": "A", "k": 1, "limit": -2}]},
        {"control": "torque", "value": "1", "members": [{"id": "A", "k": 1, "limit": 1}]},
        {
            "control": "force_N",
            "value": "1",
            "members": [{"id": "A", "k": 1, "limit": 1}, {"id": "A", "k": 1, "limit": 1}],
        },
    ],
)
def test_invalid_fracture_inputs_fail_in_both(bad: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        REF.fracture(bad)
    with pytest.raises(samya.ValidationError):
        samya.run_conformance("fracture", bad)


def test_unknown_suite_is_unsupported() -> None:
    with pytest.raises(samya.UnsupportedFeatureError) as exc:
        samya.run_conformance("coverage", {})
    assert exc.value.code == "unsupported.operation"
