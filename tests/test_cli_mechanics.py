"""The mechanics subcommands: equilibrium, lattice, elastic and elastic-display."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from samya.cli import main

FIXTURES = Path(__file__).resolve().parents[1] / "acceptance" / "fixtures" / "projects" / "models"


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, dict[str, Any]]:
    code = main(list(argv))
    out = capsys.readouterr()
    return code, json.loads(out.out or out.err)


def test_equilibrium_and_lattice_commands(capsys: pytest.CaptureFixture[str]) -> None:
    code, r = run(
        capsys,
        "equilibrium",
        "--model",
        str(FIXTURES / "lattice-6x6.json"),
        "--scenario",
        str(FIXTURES / "pull-top.json"),
    )
    assert code == 0 and r["status"] == "converged"
    code, r = run(capsys, "lattice", "--model", str(FIXTURES / "lattice-6x6.json"))
    assert code == 0 and r["members"] == 85


def test_elastic_run_then_display(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    code, r = run(capsys, "elastic", "--manifest", str(FIXTURES / "elastic-crowded.json"))
    assert code == 0
    saved = tmp_path / "run.json"
    saved.write_text(json.dumps(r), encoding="utf-8")
    code, d = run(
        capsys,
        "elastic-display",
        "--run",
        str(saved),
        "--display",
        str(FIXTURES / "display-one-bandwidth.json"),
    )
    assert code == 0 and d["run_id"] == r["run_id"]


def test_single_document_command_reports_errors(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text('{"schema": "samya.lattice/1"}', encoding="utf-8")
    code, err = run(capsys, "lattice", "--model", str(bad))
    assert code == 2 and err["error"]["code"].startswith("validation.")
