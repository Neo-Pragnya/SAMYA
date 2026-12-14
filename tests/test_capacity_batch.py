"""The batch capacity entry point: column-wise results equal the single call, row by row and byte by byte."""

from __future__ import annotations

import array
import json
import random
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import samya
from samya import AllocationStatus

REF_KEYS = ("status", "recovered", "unmet")


def canonical(doc: Any) -> str:
    return json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def generated(n: int, seed: int) -> dict[str, list[Any]]:
    rng = random.Random(seed)
    cols: dict[str, list[Any]] = {k: [] for k in ("d", "c", "u", "e", "h", "m")}
    for _ in range(n):
        cols["d"].append(rng.randint(0, 100))
        cols["c"].append(rng.choice([None, rng.randint(0, 100)]))
        cols["u"].append(rng.choice([None, rng.randint(0, 100)]))
        cols["e"].append(rng.random() < 0.8)
        cols["h"].append(rng.choice([None, rng.randint(0, 50)]))
        cols["m"].append(rng.random() < 0.5)
    return cols


def test_batch_rows_equal_the_single_call_byte_for_byte() -> None:
    """Every sealed row is the exact canonical text the single call returns for that row's documents."""
    c = generated(300, seed=7)
    batch = samya.allocate_capacity_many(c["d"], c["c"], c["u"], c["e"], c["h"], c["m"])
    assert batch.sealed and len(batch) == 300
    for i in range(len(batch)):
        single = samya.allocate_capacity(*batch.documents(i))
        assert batch.sealed_json(i) == canonical(single.to_dict())
        assert batch.row(i) == {k: single.to_dict()[k] for k in REF_KEYS}
        assert batch.result(i).result_sha256 == single.result_sha256


def test_batch_matches_the_conformance_projection() -> None:
    """Row projections equal run_conformance (the oracle's profile) on the same inputs."""
    c = generated(200, seed=11)
    batch = samya.allocate_capacity_many(c["d"], c["c"], c["u"], c["e"], c["h"], c["m"], seal=False)
    assert not batch.sealed
    for i in range(len(batch)):
        case: dict[str, Any] = {
            "demand": c["d"][i],
            "capacity": c["c"][i],
            "used": c["u"][i],
            "eligible": c["e"][i],
            "unit": "reads/min",
        }
        if c["m"][i]:
            case["shared_headroom"] = c["h"][i]
        assert batch.row(i) == samya.run_conformance("capacity", case)


def test_unsealed_rows_are_sealed_on_request() -> None:
    """seal=False computes no digest in bulk; result(i) still returns the sealed single-call result."""
    batch = samya.allocate_capacity_many([30, 30], [50, None], [35, 35], [True, True], seal=False)
    assert batch.recovered.tolist() == [15, -1]
    assert batch.unmet_at(1) is None and batch.recovered_at(0) == 15
    assert batch.status(1) is AllocationStatus.UNKNOWN
    r = batch.result(0)
    assert r == samya.allocate_capacity(*batch.documents(0))
    assert batch.sealed_json(0) == canonical(r.to_dict())
    assert batch.counts() == {
        AllocationStatus.COMPLETE: 0,
        AllocationStatus.PARTIAL: 1,
        AllocationStatus.UNKNOWN: 1,
    }


def test_unsealed_sealed_json_is_written_by_the_core(monkeypatch: pytest.MonkeyPatch) -> None:
    """On an unsealed batch, ``sealed_json(i)`` is the core's canonical text (the same writer as a sealed batch),
    not a re-serialisation in Python: it never calls ``json.dumps`` and equals the sealed batch's row."""
    cols = ([30, 30, 0], [50, None, 5], [35, 35, 9], [True, True, False])
    sealed = samya.allocate_capacity_many(*cols)
    unsealed = samya.allocate_capacity_many(*cols, seal=False)

    class NoDumps:
        loads = staticmethod(json.loads)

        @staticmethod
        def dumps(*args: object, **kwargs: object) -> str:
            raise AssertionError("sealed_json must not re-serialise in Python")

    monkeypatch.setattr(samya.batch, "json", NoDumps)
    for i in range(3):
        assert unsealed.sealed_json(i) == sealed.sealed_json(i)


def test_packed_columns_and_zero_copy_views() -> None:
    """Packed int64 columns (bytes or array('q')) give the same answers as lists; outputs are memoryviews."""
    c = generated(1000, seed=3)

    def packed(col: list[int | None]) -> array.array[int]:
        return array.array("q", [-1 if v is None else v for v in col])

    a = samya.allocate_capacity_many(c["d"], c["c"], c["u"], c["e"], c["h"], c["m"], seal=False)
    b = samya.allocate_capacity_many(
        packed(c["d"]),
        packed(c["c"]).tobytes(),
        packed(c["u"]),
        bytes(c["e"]),
        memoryview(packed(c["h"]).tobytes()),
        bytearray(c["m"]),
        seal=False,
    )
    assert isinstance(a.recovered, memoryview)
    assert a.recovered.tolist() == b.recovered.tolist()
    assert a.unmet.tolist() == b.unmet.tolist()
    assert bytes(a.status_codes) == bytes(b.status_codes)
    t = samya.allocate_capacity_many(tuple(c["d"]), c["c"], c["u"], tuple(c["e"]), seal=False)
    assert len(t) == 1000


def test_batch_options_change_the_documents() -> None:
    """Unit, model_id and scenario_prefix flow into each row's documents and sealed result."""
    batch = samya.allocate_capacity_many(
        [5], [9], [0], [True], unit="rps", model_id="fleet", scenario_prefix="case-"
    )
    model, scenario = batch.documents(0)
    assert (model.model_id, model.unit, scenario.scenario_id) == ("fleet", "rps", "case-0")
    assert batch.result(0).scenario_id == "case-0"
    with pytest.raises(IndexError):
        batch.documents(1)
    assert batch.header["schema"] == "samya.allocation-batch/1"


@pytest.mark.parametrize(
    ("kwargs", "code", "path"),
    [
        ({"capacity": [1, -5]}, "validation.negative_quantity", "/columns/capacity/1"),
        ({"capacity": [1, 2.5]}, "validation.field", "/columns/capacity/1"),
        ({"capacity": [1, True]}, "validation.field", "/columns/capacity/1"),
        ({"capacity": [1, 2**70]}, "validation.invalid_number", "/columns/capacity/1"),
        ({"demand": [1, None]}, "validation.negative_quantity", "/columns/demand/1"),
        ({"eligible": [True, 1]}, "validation.field", "/columns/eligible/1"),
        ({"used": [0]}, "validation.field", "/columns/used"),
        ({"capacity": b"\x00" * 9}, "validation.field", "/columns/capacity"),
        ({"capacity": {1: 2}}, "validation.field", "/columns/capacity"),
    ],
)
def test_invalid_batches_name_the_row(kwargs: dict[str, Any], code: str, path: str) -> None:
    cols: dict[str, Any] = {
        "demand": [1, 2],
        "capacity": [1, 2],
        "used": [0, 0],
        "eligible": [True, True],
    }
    cols.update(kwargs)
    with pytest.raises(samya.ValidationError) as exc:
        samya.allocate_capacity_many(**cols)
    assert (exc.value.code, exc.value.path) == (code, path)


def test_shared_modeled_without_headroom_is_refused() -> None:
    with pytest.raises(samya.ValidationError) as exc:
        samya.allocate_capacity_many([1], [1], [0], [True], shared_modeled=[True])
    assert exc.value.path == "/columns/shared_modeled"
    with pytest.raises(samya.ValidationError):
        samya.allocate_capacity_many([1], [1], [0], [True], unit="")


@settings(max_examples=40, deadline=None)
@given(
    st.lists(
        st.tuples(
            st.integers(0, 50),
            st.none() | st.integers(0, 50),
            st.none() | st.integers(0, 50),
            st.booleans(),
            st.none() | st.integers(0, 50),
            st.booleans(),
        ),
        min_size=1,
        max_size=30,
    )
)
def test_batch_property_equals_single_calls(rows: list[tuple[Any, ...]]) -> None:
    """For random rows, every column value and sealed text equals the single call."""
    cols = list(zip(*rows, strict=True))
    batch = samya.allocate_capacity_many(*(list(c) for c in cols))
    for i in range(len(rows)):
        single = samya.allocate_capacity(*batch.documents(i))
        assert batch.sealed_json(i) == canonical(single.to_dict())


_PEAK_SCRIPT = """
import resource, sys
from array import array
import samya
n = int(sys.argv[1])
def peak():
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return r if sys.platform == "darwin" else r * 1024
d = array("q", [30] * n); c = array("q", [50 + i % 7 for i in range(n)]); u = array("q", [35] * n)
e = [True] * n
samya.allocate_capacity_many(d[:10], c[:10], u[:10], e[:10])
before = peak()
b = samya.allocate_capacity_many(d, c, u, e, seal=True)
text = sum(len(b.sealed_json(i)) for i in range(0, n, max(1, n // 1000))) * (n / len(range(0, n, max(1, n // 1000))))
print(before, peak(), int(text))
"""


def test_sealed_batch_holds_its_text_about_once() -> None:
    """Review #19: the sealed rows cross into Python without extra whole copies (0.1.0 peaked at about 3.4x
    the sealed text: per-row strings, a joined buffer and a Python copy of it were alive together)."""
    import subprocess
    import sys

    out = subprocess.run(
        [sys.executable, "-c", _PEAK_SCRIPT, "200000"], capture_output=True, text=True, check=True
    )
    before, after, text = map(int, out.stdout.split())
    assert after - before < 1.8 * text, (before, after, text)


def test_sealed_rows_are_exact_across_internal_pieces() -> None:
    """Rows on either side of every internal boundary read back byte-identical to the single call."""
    n = 2 * 8192 + 300
    cols = generated(n, 7)
    b = samya.allocate_capacity_many(
        cols["d"], cols["c"], cols["u"], cols["e"], cols["h"], cols["m"]
    )
    for i in [*range(0, n, 997), 8191, 8192, 8193, 16383, 16384, n - 1]:
        single = samya.allocate_capacity(*b.documents(i))
        assert b.sealed_json(i) == canonical(single.to_dict())
