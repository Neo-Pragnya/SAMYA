"""The docs figures, walkthroughs, explainer data and examples match what the package produces now.

These run the docs figure kit (scripts/docs_figures/) with this interpreter, so a figure, a terminal walkthrough
or an example whose numbers no longer match the package fails the build. To refresh after a deliberate change:
``make docs-figures examples-update``, then review and commit the diff.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[1]
KIT = REPO / "scripts" / "docs_figures"


def _kit(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *args],
        cwd=REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=900,
        check=False,
    )


def _module(name: str) -> ModuleType:
    """Load a kit module by path (the kit's modules import each other by name, so its folder joins sys.path)."""
    if str(KIT) not in sys.path:
        sys.path.insert(0, str(KIT))
    spec = importlib.util.spec_from_file_location(f"docs_kit_{name}", KIT / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_docs_figures_match_the_package() -> None:
    """make docs-figures-check: committed SVGs and data equal a fresh run; walkthrough commands print what they show."""
    proc = _kit(str(KIT / "build.py"), "--check")
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_examples_print_their_expected_output() -> None:
    """make examples-check: every example prints its committed output, and the docs quote both exactly."""
    proc = _kit(str(KIT / "examples_check.py"))
    assert proc.returncode == 0, proc.stdout + proc.stderr


GOOD = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 400"><title>t</title><desc>d</desc>'
    "<style>.a{animation:k 10.00s linear infinite both}@keyframes k{0%{opacity:0}100%{opacity:1}}"
    "@media (prefers-reduced-motion: reduce){*{animation:none!important}}</style>"
    '<text font-size="14" class="a">ok</text></svg>'
)


def test_figure_checker_accepts_a_clean_figure() -> None:
    assert _module("check_svg").check_svg(GOOD) == []


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (
            ("<desc>d</desc>", "<desc>d</desc><script>alert(1)</script>"),
            "forbidden element <script>",
        ),
        (('class="a">', 'class="a" onclick="x()">'), "event attribute onclick"),
        (
            ("<desc>d</desc>", '<desc>d</desc><image href="https://example.org/x.png"/>'),
            "forbidden element <image>",
        ),
        (('font-size="14"', 'font-size="11"'), "below 13 px"),
        (
            ("@media (prefers-reduced-motion: reduce){*{animation:none!important}}", ""),
            "prefers-reduced-motion",
        ),
        (("10.00s", "30.00s"), "outside 8-20 s"),
        (('viewBox="0 0 1000 400"', 'viewBox="0 0 600 400"'), "outside 960-1200"),
        (("<title>t</title>", ""), "no <title>"),
        (("<style>", "<style>@import url(https://example.org/a.css);"), "@import"),
    ],
)
def test_figure_checker_refuses_unsafe_or_unreadable_figures(
    change: tuple[str, str], problem: str
) -> None:
    svg = GOOD.replace(*change)
    problems = _module("check_svg").check_svg(svg)
    assert any(problem in p for p in problems), problems


def test_walkthrough_check_rejects_invented_output() -> None:
    """A walkthrough line the command does not print is reported, with or without elision."""
    flows = _module("flows")
    spec = {"id": "probe", "session": [{"cmd": "samya --version", "out": ["samya 9.9.9"]}]}
    assert flows.verify_spec(spec)
    spec = {"id": "probe", "session": [{"cmd": "samya --version", "out": ["…", "samya 9.9.9"]}]}
    assert flows.verify_spec(spec)
