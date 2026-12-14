"""The command line and the conformance adapter read every valid JSON string, whatever escapes it holds.

Before 0.1.2 the input reader's nesting check dropped every character but brackets, quotes and backslashes before
it removed the strings, so an escape such as ``\\u00e9``, ``\\t`` or ``\\n`` left a lone ``\\"`` behind, the strings
paired up wrongly, and a valid file was refused with "nested more than 128 deep". The depth check counts structure
only: brackets and braces outside strings.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from samya.cli import main
from samya.conformance import adapter_main

FIXTURES = Path(__file__).resolve().parents[1] / "acceptance" / "fixtures" / "projects" / "models"

# Each raw text is a JSON string literal as a file holds it.
ESCAPES = {
    "unicode": '"caf\\u00e9"',
    "tab": '"a\\tb"',
    "newline": '"a\\nb"',
    "quote": '"a\\"b"',
    "backslash": '"a\\\\b"',
    "solidus": '"a\\/b"',
    "surrogate pair": '"\\ud83d\\ude00"',
    "brackets inside": '"a[{b"',
    "closing brackets inside": '"]}]}"',
    "escaped quote then bracket": '"\\"[{"',
    "backslash before closing quote": '"x\\\\"',
}


def _model_text(model_id_literal: str) -> str:
    """mirror.json with ``model_id`` replaced by a raw string literal."""
    model = json.loads((FIXTURES / "mirror.json").read_text(encoding="utf-8"))
    model["model_id"] = "PLACEHOLDER"
    return json.dumps(model).replace('"PLACEHOLDER"', model_id_literal)


@pytest.mark.parametrize("literal", ESCAPES.values(), ids=list(ESCAPES))
def test_command_line_reads_every_escape(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], literal: str
) -> None:
    path = tmp_path / "model.json"
    path.write_text(_model_text(literal), encoding="utf-8")
    code = main(["capacity", "--model", str(path), "--scenario", str(FIXTURES / "outage.json")])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert json.loads(captured.out)["model_id"] == json.loads(literal)


def test_command_line_reads_a_file_json_dumps_wrote(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The case from the report: model_id "café" written by json.dumps with its default ensure_ascii."""
    model = json.loads((FIXTURES / "mirror.json").read_text(encoding="utf-8"))
    model["model_id"] = "café"
    path = tmp_path / "model.json"
    path.write_text(json.dumps(model), encoding="utf-8")
    assert "\\u00e9" in path.read_text(encoding="utf-8")
    code = main(["capacity", "--model", str(path), "--scenario", str(FIXTURES / "outage.json")])
    assert code == 0, capsys.readouterr().err
    assert json.loads(capsys.readouterr().out)["model_id"] == "café"


def _adapter(text: str) -> tuple[int, str]:
    out = io.StringIO()
    code = adapter_main(io.StringIO(text), out)
    return code, out.getvalue()


@pytest.mark.parametrize("literal", ESCAPES.values(), ids=list(ESCAPES))
def test_conformance_adapter_reads_every_escape(literal: str) -> None:
    text = (
        '{"operation": "capacity", "note": ' + literal + ', "input": {"demand": 30, "capacity": 50,'
        ' "used": 35, "eligible": true, "unit": "reads/min"}}'
    )
    code, out = _adapter(text)
    assert code == 0
    assert json.loads(out) == {"status": "partial", "recovered": 15, "unmet": 15}


def _nested(depth: int, literal: str = '"a[{b\\u00e9"') -> str:
    """An object holding a string with escapes and brackets, wrapped in ``depth`` levels of arrays and objects."""
    inner = "{" + '"k": ' + literal + "}"  # one level
    text = inner
    for level in range(1, depth):
        text = f"[{text}]" if level % 2 else '{"n": ' + text + "}"
    return text


DEPTH_MESSAGE = {
    "code": "validation.invalid_json",
    "message": "nested more than 128 deep",
    "path": "",
}


def test_command_line_reads_128_levels(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A document 128 levels deep, whose strings hold escapes and brackets, gets past the reader's depth check.

    Not proven: that the core answers it. The command line wraps the model in its request, and the core's parser
    stops at 128 levels in all, so the core refuses it as `validation.invalid_json` with its own message."""
    path = tmp_path / "deep.json"
    path.write_text(_nested(128), encoding="utf-8")
    assert main(["lattice", "--model", str(path)]) == 2
    error = json.loads(capsys.readouterr().err)["error"]
    assert error["message"] != DEPTH_MESSAGE["message"]
    assert error["code"].startswith("validation.")


def test_command_line_refuses_129_levels(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "deep.json"
    path.write_text(_nested(129), encoding="utf-8")
    assert main(["lattice", "--model", str(path)]) == 2
    assert json.loads(capsys.readouterr().err)["error"] == DEPTH_MESSAGE


def test_adapter_counts_structure_only(capsys: pytest.CaptureFixture[str]) -> None:
    """The adapter's request wraps the input in one more level: 127 inside is 128 in all, 128 inside is 129."""
    code, _ = _adapter('{"operation": "capacity", "input": ' + _nested(127) + "}")
    assert code == 2
    assert "nested more than" not in capsys.readouterr().err
    code, _ = _adapter('{"operation": "capacity", "input": ' + _nested(128) + "}")
    assert code == 2
    assert json.loads(capsys.readouterr().err)["error"] == {
        "code": "validation.invalid_json",
        "message": "validation.invalid_json: nested more than 128 deep",
    }


@pytest.mark.parametrize("depth", [128, 129, 200, 256])
def test_alternating_arrays_and_objects_count_every_level(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], depth: int
) -> None:
    """Before 0.1.2 a document alternating arrays and objects lost two levels per pass of the check, so up to 256
    levels got past it."""
    path = tmp_path / "deep.json"
    path.write_text(_nested(depth), encoding="utf-8")
    assert main(["lattice", "--model", str(path)]) == 2
    message = json.loads(capsys.readouterr().err)["error"]["message"]
    assert (message == "nested more than 128 deep") is (depth > 128)
