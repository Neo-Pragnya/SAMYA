"""The command line prints exactly the bytes it printed before 0.1.2, now without parsing the result.

Before 0.1.2 every subcommand printed ``json.dumps(result, indent=indent, sort_keys=True) + "\\n"`` of the parsed
result. ``EXPECTED`` below recomputes that from the core's whole-document entry point, and each test compares it
byte for byte with what the command prints now, for every subcommand, with and without ``--indent``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from samya import _layout
from samya._bridge import call
from samya.cli import main
from samya.errors import SamyaError

FIXTURES = Path(__file__).resolve().parents[1] / "acceptance" / "fixtures" / "projects" / "models"
INDENTS = [None, 0, 2, -1]


def expected(operation: str, request: dict[str, Any], indent: int | None) -> str:
    """What the command line printed before 0.1.2."""
    return json.dumps(call(operation, request), indent=indent, sort_keys=True) + "\n"


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def printed(capsys: pytest.CaptureFixture[str], argv: list[str]) -> str:
    assert main(argv) == 0
    return capsys.readouterr().out


def write(tmp_path: Path, name: str, doc: Any) -> str:
    path = tmp_path / name
    path.write_text(json.dumps(doc), encoding="utf-8")
    return str(path)


TWO_DOCUMENT_CASES = [
    ("capacity", "allocate_capacity", "model", "scenario", "mirror.json", "outage.json"),
    ("capacity", "allocate_capacity", "model", "scenario", "routes-r7.json", "routes-a-lost.json"),
    ("fracture", "solve_fracture", "model", "scenario", "three-cables.json", "force-10.5.json"),
    (
        "fracture",
        "solve_fracture",
        "model",
        "scenario",
        "three-cables.json",
        "force-9.6-sequential.json",
    ),
    ("members", "evaluate_members", "model", "scenario", "one-cable.json", "ten-newtons.json"),
    (
        "capacity-many",
        "allocate_capacity_many",
        "columns",
        "options",
        "batch-columns.json",
        "batch-options.json",
    ),
    (
        "logistics",
        "solve_logistics",
        "model",
        "scenario",
        "logistics-dock-15.json",
        "logistics-shipment.json",
    ),
    (
        "components",
        "component_counts",
        "graph",
        "query",
        "geometry-six.json",
        "geometry-thresholds.json",
    ),
    (
        "benchmark",
        "evaluate_benchmark",
        "manifest",
        "observations",
        "bench-manifest.json",
        "bench-observations.json",
    ),
    ("equilibrium", "solve_equilibrium", "model", "scenario", "lattice-6x6.json", "pull-top.json"),
]


@pytest.mark.parametrize("indent", INDENTS)
@pytest.mark.parametrize("case", TWO_DOCUMENT_CASES, ids=lambda c: f"{c[0]}-{c[4]}-{c[5]}")
def test_two_document_commands_print_the_same_bytes(
    capsys: pytest.CaptureFixture[str], case: tuple[str, ...], indent: int | None
) -> None:
    command, operation, first, second, a, b = case
    argv = [command, f"--{first}", str(FIXTURES / a), f"--{second}", str(FIXTURES / b)]
    argv += [] if indent is None else ["--indent", str(indent)]
    request = {first: fixture(a), second: fixture(b)}
    assert printed(capsys, argv) == expected(operation, request, indent)


@pytest.mark.parametrize("indent", INDENTS)
def test_single_document_commands_and_compare_print_the_same_bytes(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, indent: int | None
) -> None:
    extra = [] if indent is None else ["--indent", str(indent)]
    lattice = fixture("lattice-6x6.json")
    out = printed(capsys, ["lattice", "--model", str(FIXTURES / "lattice-6x6.json"), *extra])
    assert out == expected("build_lattice", {"model": lattice}, indent)

    manifest = fixture("elastic-crowded.json")
    out = printed(capsys, ["elastic", "--manifest", str(FIXTURES / "elastic-crowded.json"), *extra])
    assert out == expected("run_elastic_experiment", {"manifest": manifest}, indent)

    run = json.loads(out)
    display = fixture("display-three-bandwidths.json")
    argv = ["elastic-display", "--run", write(tmp_path, "run.json", run)]
    argv += ["--display", str(FIXTURES / "display-three-bandwidths.json"), *extra]
    assert printed(capsys, argv) == expected(
        "elastic_display", {"run": run, "display": display}, indent
    )

    a = call(
        "allocate_capacity", {"model": fixture("mirror.json"), "scenario": fixture("outage.json")}
    )
    b = call(
        "allocate_capacity",
        {"model": fixture("shared-index.json"), "scenario": fixture("outage.json")},
    )
    argv = [
        "compare",
        "--baseline",
        write(tmp_path, "a.json", a),
        "--candidate",
        write(tmp_path, "b.json", b),
    ]
    assert printed(capsys, [*argv, *extra]) == expected(
        "compare", {"baseline": a, "candidate": b}, indent
    )


@pytest.mark.parametrize("indent", INDENTS)
@pytest.mark.parametrize("record", ["full", "summary", "events"])
def test_fracture_record_modes_print_the_same_bytes(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, indent: int | None, record: str
) -> None:
    """The exact engine's rounds come from the core as separate texts; they go back in their sorted place."""
    request = {
        "model": {
            "schema": "samya.elastic-model/1",
            "model_id": "rope-40",
            "units": {"force": "N", "length": "m"},
            "topology": "parallel",
            "members": [
                {"id": f"m{i:03d}", "stiffness": 1, "strength": f"{i + 1}.25"} for i in range(40)
            ],
        },
        "scenario": {
            "schema": "samya.load-scenario/1",
            "scenario_id": "push",
            "control": {"mode": "force", "value": "1600", "unit": "N"},
            "protocol": "sequential_largest_overload",
            "record": record,
        },
    }
    argv = ["fracture", "--request", write(tmp_path, "r.json", request)]
    argv += [] if indent is None else ["--indent", str(indent)]
    assert printed(capsys, argv) == expected("solve_fracture", request, indent)


# Lattice strengths and stiffnesses drawn at magnitudes where the core and Python spell floats differently
# (exponents, fixed forms below 1e-4, 17 or more integer digits) and where they agree.
MAGNITUDES = [
    (1e-300, 3e-299, 1.0),
    (1e-5, 9e-5, 1e-6),
    (1e-4, 9e-4, 1.0),
    (1e15, 9e16, 1e-7),
    (1e17, 9e21, 1e22),
    (0.5, 1.5, 3.0),
]


@pytest.mark.parametrize("indent", [None, 2])
@pytest.mark.parametrize("magnitude", MAGNITUDES, ids=lambda m: f"{m[0]:g}")
def test_floats_of_every_magnitude_print_the_same_bytes(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    magnitude: tuple[float, float, float],
    indent: int | None,
) -> None:
    low, high, stiffness = magnitude
    lattice = {
        **fixture("lattice-6x6.json"),
        "stiffness": stiffness,
        "spacing_m": low,
        "strength": {"min": low, "max": high, "seed": 4},
    }
    argv = ["lattice", "--model", write(tmp_path, "l.json", lattice)]
    argv += [] if indent is None else ["--indent", str(indent)]
    assert printed(capsys, argv) == expected("build_lattice", {"model": lattice}, indent)


def test_strings_that_need_escaping_print_the_same_bytes(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Identifiers with quotes, backslashes, DEL and non-ASCII text, all of which the core writes escaped.

    The file holds the characters themselves: in 0.1 the command line's input reader refuses a file whose
    strings hold other escapes, such as ``\\u00e9`` or ``\\t``."""
    names = ['a"b', "c\\d", "del\x7f", "café", "\u03c3\u2192\U0001f600"]
    model = fixture("mirror.json")
    model["model_id"] = "".join(names)
    path = tmp_path / "m.json"
    path.write_text(json.dumps(model, ensure_ascii=False), encoding="utf-8")
    for indent in INDENTS:
        argv = ["capacity", "--model", str(path), "--scenario", str(FIXTURES / "outage.json")]
        argv += [] if indent is None else ["--indent", str(indent)]
        assert printed(capsys, argv) == expected(
            "allocate_capacity", {"model": model, "scenario": fixture("outage.json")}, indent
        )


def test_refused_input_still_prints_the_error_object(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    path = write(tmp_path, "m.json", fixture("negative.json"))
    assert main(["capacity", "--model", path, "--scenario", str(FIXTURES / "outage.json")]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    with pytest.raises(SamyaError) as raised:
        call(
            "allocate_capacity",
            {"model": fixture("negative.json"), "scenario": fixture("outage.json")},
        )
    assert json.loads(captured.err)["error"]["code"] == raised.value.code


# --- the layout writer on its own, with chunks small enough to cut inside every kind of token ---

_json = st.recursive(
    st.none()
    | st.booleans()
    | st.integers(min_value=-(2**70), max_value=2**70)
    | st.floats(allow_nan=False, allow_infinity=False)
    | st.text(),
    lambda inner: (
        st.lists(inner, max_size=5) | st.dictionaries(st.text(max_size=4), inner, max_size=5)
    ),
    max_leaves=40,
)


def layout(text: str, indent: int | None, chunk: int) -> str:
    out: list[str] = []
    _layout.write_text(text, out.append, _layout.Layout(indent), chunk=chunk)
    return "".join(out)


@settings(max_examples=400, deadline=None)
@given(
    value=_json, indent=st.sampled_from(INDENTS), chunk=st.integers(1, 40), ascii_only=st.booleans()
)
def test_layout_equals_json_dumps(
    value: Any, indent: int | None, chunk: int, ascii_only: bool
) -> None:
    compact = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=ascii_only)
    assert layout(compact, indent, chunk) == json.dumps(value, sort_keys=True, indent=indent)


@pytest.mark.parametrize(
    ("core", "python"),
    [
        ("1e16", "1e+16"),
        ("1e-7", "1e-07"),
        ("0.00001", "1e-05"),
        ("-0.000015", "-1.5e-05"),
        ("0.0001", "0.0001"),
        ("1.2345678901234568e20", "1.2345678901234568e+20"),
        ("9999999999999998.0", "9999999999999998.0"),
        ("1000000000000000.0", "1000000000000000.0"),
        ("10.00001", "10.00001"),
        ("-0.0", "-0.0"),
        ("12345678901234567890", "12345678901234567890"),
    ],
)
def test_numbers_are_spelled_as_python_spells_them(core: str, python: str) -> None:
    for indent in (None, 2):
        assert layout(f'[{core},{{"k":{core}}}]', indent, 3) == json.dumps(
            [json.loads(python), {"k": json.loads(python)}], indent=indent
        )


def test_array_of_texts_matches_json_dumps() -> None:
    texts = ['{"a":[1,2.5e-7]}', "[]", '"x"', "{}"]
    for indent in INDENTS:
        out: list[str] = []
        _layout.write_texts(texts, out.append, _layout.Layout(indent), chunk=2)
        assert "".join(out) == json.dumps([json.loads(t) for t in texts], indent=indent)
        out = []
        _layout.write_texts([], out.append, _layout.Layout(indent))
        assert "".join(out) == "[]"


class _CountingPattern:
    """Stands in for the number pattern and counts how often the writer runs it."""

    def __init__(self, pattern: Any) -> None:
        self.pattern = pattern
        self.calls = 0

    def sub(self, repl: Any, text: str) -> str:
        self.calls += 1
        return str(self.pattern.sub(repl, text))


def test_numbers_that_merely_contain_four_zeros_are_not_searched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A lattice's coordinates (``100.00000000000003``) contain ``0.0000`` without starting with it: before the fix
    every 1 MiB piece of such a result was searched for numbers to respell, which found none and made `samya
    lattice` printing 1 MB about 16 % slower than 0.1.1."""
    counting = _CountingPattern(_layout._NUMBER_RESPELL)
    monkeypatch.setattr(_layout, "_NUMBER_RESPELL", counting)
    value = {"x_m": [100.00000000000003, -20.00001, 10.00000000000041], "k": 0.0001}
    compact = json.dumps(value, sort_keys=True, separators=(",", ":"))
    for indent in INDENTS:
        assert layout(compact, indent, 7) == json.dumps(value, sort_keys=True, indent=indent)
    assert counting.calls == 0


@pytest.mark.parametrize(
    "text", ["0.00001", "-0.00001", "[1,0.00001]", "[-0.00002]", '{"a":0.00003}']
)
def test_a_number_that_starts_a_piece_is_still_respelled(text: str) -> None:
    for indent in INDENTS:
        for chunk in (1, 2, 3, 40):
            assert layout(text, indent, chunk) == json.dumps(json.loads(text), indent=indent)
