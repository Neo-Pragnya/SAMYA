"""The ``samya`` command line and the conformance adapter."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

import samya
from conftest import guide_model, load, outage, three_cables
from samya._common import loads_strict
from samya.cli import main
from samya.conformance import adapter_main
from samya.errors import SamyaError

REPO = Path(__file__).resolve().parents[1]


def _write(tmp_path: Path, name: str, data: object) -> str:
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding="utf-8")
    return str(p)


def test_capacity_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    m = _write(tmp_path, "m.json", guide_model(headroom=6).to_dict())
    s = _write(tmp_path, "s.json", outage().to_dict())
    assert main(["capacity", "--model", m, "--scenario", s]) == 0
    out = json.loads(capsys.readouterr().out)
    assert (out["recovered"], out["unmet"]) == (6, 24)


def test_fracture_command_with_request_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    req = {
        "model": three_cables().to_dict(),
        "scenario": load(samya.Control.force("9.6")).to_dict(),
    }
    assert main(["fracture", "--request", _write(tmp_path, "r.json", req), "--indent", "2"]) == 0
    assert json.loads(capsys.readouterr().out)["reaction_N"] == "48/5"


def test_members_and_compare_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    a = samya.allocate_capacity(guide_model(), outage()).to_dict()
    b = samya.allocate_capacity(guide_model(headroom=6), outage()).to_dict()
    pa, pb = _write(tmp_path, "a.json", a), _write(tmp_path, "b.json", b)
    assert main(["compare", "--baseline", pa, "--candidate", pb]) == 0
    assert json.loads(capsys.readouterr().out)["deltas"]["recovered"] == -9


def test_invalid_input_exits_2_with_json_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    m = _write(tmp_path, "m.json", guide_model(capacity=-1).to_dict())
    s = _write(tmp_path, "s.json", outage().to_dict())
    assert main(["capacity", "--model", m, "--scenario", s]) == 2
    err = json.loads(capsys.readouterr().err)
    assert err["error"]["code"] == "validation.negative_quantity"
    assert main(["capacity", "--model", m]) == 2
    assert main(["capacity", "--request", _write(tmp_path, "x.json", [1])]) == 2
    assert main(["capacity", "--request", str(tmp_path / "missing.json")]) == 2
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")
    assert main(["capacity", "--request", str(tmp_path / "bad.json")]) == 2


def test_cli_error_object_has_the_documented_shape(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The error object is ``{"error": {"code", "message", "path"}}``: ``message`` is the same sentence as the
    Python exception's ``message`` (the code and the path are not repeated in it), and ``--indent`` applies."""
    model = guide_model(capacity=-1)
    with pytest.raises(samya.ValidationError) as exc:
        samya.allocate_capacity(model, outage())
    m = _write(tmp_path, "m.json", model.to_dict())
    s = _write(tmp_path, "s.json", outage().to_dict())
    assert main(["capacity", "--model", m, "--scenario", s]) == 2
    text = capsys.readouterr().err
    error = {"code": exc.value.code, "message": exc.value.message, "path": exc.value.path}
    assert text == json.dumps({"error": error}) + "\n"
    assert text.count(exc.value.code) == 1
    assert main(["capacity", "--model", m, "--scenario", s, "--indent", "2"]) == 2
    assert capsys.readouterr().err == json.dumps({"error": error}, indent=2) + "\n"
    assert main(["lattice", "--model", m, "--indent", "2"]) == 2
    assert capsys.readouterr().err.startswith('{\n  "error": {\n')


def test_cli_unreadable_file_is_an_io_error_naming_the_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An unreadable file has code ``io``, a message naming the file and the reason (no errno prefix), and an
    empty ``path`` (``path`` points into a document, and none was read)."""
    missing = tmp_path / "no-such-file.json"
    assert main(["capacity", "--request", str(missing)]) == 2
    err = json.loads(capsys.readouterr().err)["error"]
    assert err == {
        "code": "io",
        "message": f"cannot read {str(missing)!r}: No such file or directory",
        "path": "",
    }
    assert main(["lattice", "--model", str(missing), "--indent", "1"]) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "io"


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"samya {samya.__version__}"


def test_adapter_protocol_in_process() -> None:
    out = io.StringIO()
    req = {
        "operation": "capacity",
        "input": {"demand": 30, "capacity": 50, "used": 35, "eligible": True, "unit": "reads/min"},
    }
    assert adapter_main(io.StringIO(json.dumps(req)), out) == 0
    assert json.loads(out.getvalue()) == {"status": "partial", "recovered": 15, "unmet": 15}
    assert adapter_main(io.StringIO("[]"), io.StringIO()) == 2
    assert adapter_main(io.StringIO("{"), io.StringIO()) == 2


def test_adapter_file_and_cli_subcommand_as_processes() -> None:
    req = json.dumps(
        {
            "operation": "fracture",
            "input": {
                "control": "extension_m",
                "value": "0.35",
                "members": [{"id": "A", "k": 10, "limit": 3}, {"id": "B", "k": 10, "limit": 5}],
            },
        }
    )
    for cmd in (
        [sys.executable, str(REPO / "conformance" / "adapter.py")],
        [sys.executable, "-m", "samya", "conformance-adapter"],
    ):
        proc = subprocess.run(cmd, input=req, capture_output=True, text=True, check=True)
        assert json.loads(proc.stdout) == {
            "state": "equilibrium",
            "removed_batches": [["A"]],
            "reaction_N": "7/2",
        }


def test_vendored_runner_passes() -> None:
    proc = subprocess.run(
        [sys.executable, str(REPO / "conformance" / "run.py")],
        capture_output=True,
        text=True,
        check=True,
    )
    summary = json.loads(proc.stdout)
    assert summary["passing_vectors"] == summary["vectors"] == 15


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        (b'{"model": NaN}', "validation.invalid_json"),
        (b'{"model": {"a": 1e999}, "scenario": {}}', "validation.invalid_number"),
        (b'{"model": "\xff\xfe"}', "validation.invalid_json"),
        (b"[" * 100_000 + b"]" * 100_000, "validation.invalid_json"),
        (b'{"model": {}, "model": {}, "scenario": {}}', "validation.invalid_json"),
    ],
)
def test_hostile_files_exit_2_with_a_json_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], raw: bytes, code: str
) -> None:
    """Non-UTF-8 bytes, NaN, overflowing numbers, deep nesting and repeated keys never escape as tracebacks."""
    path = tmp_path / "hostile.json"
    path.write_bytes(raw)
    assert main(["capacity", "--request", str(path)]) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == code
    assert main(["lattice", "--model", str(path)]) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == code


def test_repeated_keys_are_refused_not_last_one_wins(tmp_path: Path) -> None:
    text = '{"operation":"capacity","input":{"demand":30,"demand":5,"capacity":50,"used":35,"eligible":true,"unit":"reads/min"}}'
    assert adapter_main(io.StringIO(text), io.StringIO()) == 2
    for text in ('{"operation":"capacity","input":{"demand":1e999}}', "[" * 100_000):
        assert adapter_main(io.StringIO(text), io.StringIO()) == 2


def test_nesting_limit_does_not_depend_on_the_interpreter() -> None:
    """The loader refuses nesting beyond 128 levels itself: interpreters differ in how deep they parse, and
    without its own limit the same file would get different error codes on different Python versions."""
    at_limit = '{"k": "]]{{\\"[[", "a": [' + '{"b": [' * 63 + "1" + "]}" * 63 + "]}"
    assert loads_strict(at_limit)["k"] == ']]{{"[['
    assert loads_strict("[" * 128 + "]" * 128) is not None
    for too_deep in ("[" * 129 + "]" * 129, '{"a":' * 129 + "1" + "}" * 129):
        with pytest.raises(SamyaError) as info:
            loads_strict(too_deep)
        assert info.value.code == "validation.invalid_json"
