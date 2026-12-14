"""Terminal walkthroughs: specs in flows/*.py, rendered by term_flow.py, checked against real runs.

A spec file defines ``SPECS = [spec, ...]``. Each spec is term_flow's format plus two rules of this kit:

    {
      "id": "first-run",                         # docs/assets/flows/first-run.svg (lowercase kebab-case)
      "title": "...", "subtitle": "...",
      "steps": [{"title": "...", "text": "..."}, ...],
      "session": [
        {"cmd": "cd examples", "step": 0},       # cd changes the directory later commands run in
        {"cmd": "python first_run.py", "step": 1, "out": ["status    partial", ...]},
        {"cmd": "pip install samya", "step": 0, "out": [...], "check": False,
         "captured": "real output of a clean install on 2026-12-13; needs the network, so not re-run"},
      ],
    }

- Every ``out`` line is a line the command really prints (stdout, then stderr). A line that is exactly ``…``
  stands for lines left out; without one, ``out`` must be the whole output. Narration goes in ``note`` (shown
  as a ``# ...`` line), never in ``out``.
- Commands start with ``samya`` or ``python`` (run with this interpreter) or are ``cd <dir>`` (relative to
  the repository root at the start of a spec). ``verify_spec`` re-runs every command whose ``check`` is not
  False and fails on any difference. ``check: False`` needs a ``captured`` note saying where the output came
  from, and is only for commands that cannot run offline (installing from PyPI).
- ``expect_exit`` (default 0) is the exit status the command must return.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import term_flow
from samya_run import REPO, run_command
from svgkit import TERM_THEME

__all__ = ["ELISION", "load_specs", "render_spec", "verify_spec"]

FLOW_DIR = Path(__file__).resolve().parent / "flows"
ELISION = "…"


def load_specs() -> list[dict[str, Any]]:
    """Every spec from flows/*.py, in file-name order."""
    specs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for path in sorted(FLOW_DIR.glob("*.py")):
        if path.name.startswith("_"):
            continue
        mod_spec = importlib.util.spec_from_file_location(f"flow_{path.stem}", path)
        if mod_spec is None or mod_spec.loader is None:
            raise SystemExit(f"{path}: cannot load")
        module = importlib.util.module_from_spec(mod_spec)
        mod_spec.loader.exec_module(module)
        for spec in module.SPECS:
            if spec["id"] in seen:
                raise SystemExit(f"{path}: walkthrough id {spec['id']!r} is used twice")
            seen.add(spec["id"])
            specs.append(spec)
    return specs


def render_spec(spec: dict[str, Any]) -> str:
    """The animated SVG text of one walkthrough, in the SAMYA terminal theme."""
    full = {"theme": TERM_THEME, "terminal_title": "terminal — samya", "rows": 16, **spec}
    full["session"] = [
        {k: v for k, v in e.items() if k not in ("check", "captured", "expect_exit")}
        for e in spec["session"]
    ]
    for entry in full["session"]:
        entry.setdefault("out", [])
    return term_flow.render(full) + "\n"


def _text(line: str | dict[str, str]) -> str:
    return line["text"] if isinstance(line, dict) else line


def _matches(shown: list[str], real: list[str]) -> str | None:
    """None when ``shown`` (with ELISION markers) is faithful to ``real``; otherwise what is wrong."""
    if ELISION not in shown:
        if shown != real:
            return "output differs (no '…' marker, so the whole output must match)"
        return None
    segments: list[list[str]] = [[]]
    for line in shown:
        if line == ELISION:
            segments.append([])
        else:
            segments[-1].append(line)
    pos = 0
    for i, seg in enumerate(segments):
        if not seg:
            continue
        if i == 0:  # the output must start with the first segment
            if real[: len(seg)] != seg:
                return f"output does not start with {seg[0]!r}"
            pos = len(seg)
            continue
        last = i == len(segments) - 1
        found = -1
        for start in range(pos, len(real) - len(seg) + 1):
            if real[start : start + len(seg)] == seg:
                found = start
                if not last:
                    break
        if found < 0:
            return f"line {seg[0]!r} (and the ones after it) not found in order"
        if last and found + len(seg) != len(real):
            return f"output does not end with {seg[-1]!r}"
        pos = found + len(seg)
    return None


def verify_spec(spec: dict[str, Any]) -> list[str]:
    """Re-run every checked command of a walkthrough; return the differences (empty when faithful)."""
    problems: list[str] = []
    cwd = REPO
    for entry in spec["session"]:
        cmd = entry["cmd"]
        if not cmd:
            continue
        shown = [_text(x) for x in entry.get("out", [])]
        if any(line.startswith("# ") for line in shown):
            problems.append(f"{spec['id']}: {cmd!r}: narration belongs in 'note', not in 'out'")
        if cmd.startswith("cd "):
            cwd = (cwd / cmd[3:].strip()).resolve()
            if not cwd.is_dir():
                problems.append(f"{spec['id']}: {cmd!r}: no such directory")
                return problems
            continue
        if entry.get("check", True) is False:
            if not entry.get("captured"):
                problems.append(
                    f"{spec['id']}: {cmd!r}: check is off but no 'captured' note says where it came from"
                )
            continue
        run = run_command(cmd, cwd)
        want = int(entry.get("expect_exit", 0))
        if run.code != want:
            problems.append(
                f"{spec['id']}: {cmd!r}: exit status {run.code}, expected {want}\n{run.shown}"
            )
            continue
        why = _matches(shown, run.shown.split("\n") if run.shown else [])
        if why:
            problems.append(f"{spec['id']}: {cmd!r}: {why}\n--- real output ---\n{run.shown}")
    return problems
