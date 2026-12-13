"""The discrete Stage B subcommands, run on the acceptance fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from samya.cli import main

FIXTURES = Path(__file__).resolve().parents[1] / "acceptance" / "fixtures" / "projects" / "models"


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    argv = [a if a.startswith("-") or not a.endswith(".json") else str(FIXTURES / a) for a in args]
    code = main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_capacity_many_command(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(
        capsys,
        "capacity-many",
        "--columns",
        "batch-columns.json",
        "--options",
        "batch-options.json",
    )
    assert code == 0
    doc = json.loads(out)
    assert doc["schema"] == "samya.allocation-batch/1"
    assert (doc["recovered"], doc["status"][2]) == ([15, 6, None, 0], "unknown")
    assert doc["sealed"] is True
    assert [r["recovered"] for r in doc["results"]] == [15, 6, None, 0]


def test_capacity_many_command_names_the_bad_row(capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = run(
        capsys,
        "capacity-many",
        "--columns",
        "batch-columns-negative.json",
        "--options",
        "batch-options.json",
    )
    assert code == 2
    assert json.loads(err)["error"]["path"] == "/columns/demand/1"


def test_logistics_command(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(
        capsys,
        "logistics",
        "--model",
        "logistics-dock-15.json",
        "--scenario",
        "logistics-shipment.json",
    )
    assert code == 0
    assert (json.loads(out)["on_time"], json.loads(out)["unmet_by_cutoff"]) == (15, 15)


def test_components_command(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(
        capsys, "components", "--graph", "geometry-six.json", "--query", "geometry-thresholds.json"
    )
    assert code == 0
    assert [t["components"] for t in json.loads(out)["thresholds"]] == [6, 2, 2, 1]


def test_benchmark_command_and_leakage(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(
        capsys,
        "benchmark",
        "--manifest",
        "bench-manifest.json",
        "--observations",
        "bench-observations.json",
    )
    assert code == 0
    assert json.loads(out)["aggregate_change"] == "-11"
    code, _, err = run(
        capsys,
        "benchmark",
        "--manifest",
        "bench-manifest.json",
        "--observations",
        "bench-leaked.json",
    )
    assert code == 2
    assert json.loads(err)["error"]["code"] == "validation.temporal_leakage"
