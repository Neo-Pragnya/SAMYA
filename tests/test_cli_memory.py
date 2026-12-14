"""The command line holds about one copy of a large result, not a Python object per number in it.

Before 0.1.2 ``samya fracture`` parsed the whole result into Python objects and wrote it again: about 26 times the
output in peak memory (a 102 MB result took 2.8 GB). These tests run the command in a child process twice, on a
smaller and a larger input, read each process's own peak resident memory, and divide the growth in peak memory by
the growth in output: the memory each further byte of output costs, without the interpreter's fixed start-up cost.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

resource = pytest.importorskip("resource")  # not on Windows

# Growth in peak memory per byte of growth in output.
ALLOWED_RATIO = 3.0

_CHILD = (
    "import resource, sys\n"
    "from samya.cli import main\n"
    "code = main(sys.argv[1:])\n"
    "sys.stdout.flush()\n"
    "peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss\n"
    "sys.stderr.write(str(peak if sys.platform == 'darwin' else peak * 1024))\n"
    "raise SystemExit(code)\n"
)


def _fracture_request(members: int) -> dict[str, object]:
    """Every member is overloaded in every round of a sequential cascade: the record grows with members^2."""
    return {
        "model": {
            "schema": "samya.elastic-model/1",
            "model_id": f"rope-{members}",
            "units": {"force": "N", "length": "m"},
            "topology": "parallel",
            "members": [
                {"id": f"m{i:06d}", "stiffness": 1, "strength": i + 1} for i in range(members)
            ],
        },
        "scenario": {
            "schema": "samya.load-scenario/1",
            "scenario_id": "push",
            "control": {"mode": "force", "value": str(members * members), "unit": "N"},
            "protocol": "sequential_largest_overload",
            "record": "summary",
        },
    }


def _run(tmp_path: Path, name: str, args: list[str]) -> tuple[int, int]:
    """Run ``samya ARGS`` in a child; return (output bytes, peak resident bytes)."""
    out = tmp_path / f"{name}.out"
    with out.open("wb") as sink:
        done = subprocess.run(
            [sys.executable, "-c", _CHILD, *args],
            stdout=sink,
            stderr=subprocess.PIPE,
            check=True,
        )
    return out.stat().st_size, int(done.stderr.decode().strip().splitlines()[-1])


def _request(tmp_path: Path, name: str, doc: dict[str, object]) -> str:
    path = tmp_path / f"{name}.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return str(path)


def _assert_marginal(small: tuple[int, int], large: tuple[int, int]) -> None:
    (size_s, peak_s), (size_l, peak_l) = small, large
    assert size_l - size_s > 15_000_000
    assert peak_l - peak_s < ALLOWED_RATIO * (size_l - size_s), (small, large)


@pytest.mark.parametrize("indent", [None, 2])
def test_fracture_command_holds_about_one_copy_of_its_output(
    tmp_path: Path, indent: int | None
) -> None:
    extra = [] if indent is None else ["--indent", str(indent)]
    small = _request(tmp_path, "small", _fracture_request(200))
    large = _request(tmp_path, "large", _fracture_request(650))
    _assert_marginal(
        _run(tmp_path, "small", ["fracture", "--request", small, *extra]),
        _run(tmp_path, "large", ["fracture", "--request", large, *extra]),
    )


def test_capacity_many_command_holds_about_one_copy_of_its_output(tmp_path: Path) -> None:
    def request(rows: int) -> dict[str, object]:
        return {
            "columns": {
                "demand": [30 + i % 7 for i in range(rows)],
                "capacity": [50] * rows,
                "used": [35 + i % 11 for i in range(rows)],
                "eligible": [True] * rows,
            },
            "options": {"unit": "reads/min", "seal": True},
        }

    small = _request(tmp_path, "small", request(5_000))
    large = _request(tmp_path, "large", request(25_000))
    _assert_marginal(
        _run(tmp_path, "small", ["capacity-many", "--request", small]),
        _run(tmp_path, "large", ["capacity-many", "--request", large]),
    )
