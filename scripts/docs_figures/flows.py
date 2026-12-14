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
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import term_flow
from digests import pairs_from, refresh_prose
from samya_run import REPO, run_command
from svgkit import TERM_THEME

__all__ = ["ELISION", "load_specs", "render_spec", "update_specs", "verify_spec"]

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


def _align(
    shown: list[str], real: list[str], same: Callable[[str, str], bool]
) -> tuple[list[int] | None, str]:
    """Where each shown line (ELISION markers skipped) sits in ``real``, or (None, what is wrong)."""
    if ELISION not in shown:
        if len(shown) != len(real) or not all(same(a, b) for a, b in zip(shown, real, strict=True)):
            return None, "output differs (no '…' marker, so the whole output must match)"
        return list(range(len(real))), ""
    segments: list[list[str]] = [[]]
    for line in shown:
        if line == ELISION:
            segments.append([])
        else:
            segments[-1].append(line)

    def at(start: int, seg: list[str]) -> bool:
        return all(same(a, b) for a, b in zip(seg, real[start : start + len(seg)], strict=True))

    where: list[int] = []
    pos = 0
    for i, seg in enumerate(segments):
        if not seg:
            continue
        if i == 0:  # the output must start with the first segment
            if len(real) < len(seg) or not at(0, seg):
                return None, f"output does not start with {seg[0]!r}"
            where += range(len(seg))
            pos = len(seg)
            continue
        last = i == len(segments) - 1
        found = -1
        for start in range(pos, len(real) - len(seg) + 1):
            if at(start, seg):
                found = start
                if not last:
                    break
        if found < 0:
            return None, f"line {seg[0]!r} (and the ones after it) not found in order"
        if last and found + len(seg) != len(real):
            return None, f"output does not end with {seg[-1]!r}"
        where += range(found, found + len(seg))
        pos = found + len(seg)
    return where, ""


def _matches(shown: list[str], real: list[str]) -> str | None:
    """None when ``shown`` (with ELISION markers) is faithful to ``real``; otherwise what is wrong."""
    where, why = _align(shown, real, str.__eq__)
    return None if where is not None else why


# Values that change with every release: hex digests (whole or shortened) and version numbers.
_VOLATILE = re.compile(r"[0-9a-f]{8,}|\b\d+\.\d+\.\d+\b")


def _skeleton(line: str) -> str:
    return _VOLATILE.sub("#", line)


def _refresh(shown: list[str], real: list[str]) -> dict[str, str] | None:
    """Old line -> new line for the shown lines whose digests or version changed, or None.

    The shown lines are placed in the real output with digests and version numbers blanked out; when they fit
    exactly as before, each shown line is replaced by the real line at its place. Any other change (lines added,
    removed or reworded, a number that changed) returns None and needs a hand edit.
    """
    where, _ = _align(shown, real, lambda a, b: _skeleton(a) == _skeleton(b))
    if where is None:
        return None
    lines = [x for x in shown if x != ELISION]
    return {a: real[i] for a, i in zip(lines, where, strict=True) if a != real[i]}


def _literal_forms(text: str) -> list[str]:
    """The ways ruff-formatted source spells ``text`` as a string literal."""
    body = text.replace("\\", "\\\\")
    return ['"' + body.replace('"', '\\"') + '"', "'" + body.replace("'", "\\'") + "'"]


def update_specs() -> tuple[list[str], list[str]]:
    """Rewrite changed ``out`` lines in flows/*.py from real runs; return (files changed, problems left).

    Only value changes are written: a line keeps its place, tone and elisions, and gets the text the command
    prints now. A command whose output changed shape (lines added or removed in a fully shown output, or a label
    that is no longer unique) is reported for a hand edit. Review the diff before committing.
    """
    changed: list[str] = []
    digest_pairs: dict[str, str] = {}
    for path in sorted(FLOW_DIR.glob("*.py")):
        if path.name.startswith("_"):
            continue
        mod_spec = importlib.util.spec_from_file_location(f"flow_{path.stem}", path)
        if mod_spec is None or mod_spec.loader is None:
            raise SystemExit(f"{path}: cannot load")
        module = importlib.util.module_from_spec(mod_spec)
        mod_spec.loader.exec_module(module)
        source = path.read_text(encoding="utf-8")
        before = source
        for spec in module.SPECS:
            cwd = REPO
            for entry in spec["session"]:
                cmd = entry["cmd"]
                if not cmd or entry.get("check", True) is False:
                    continue
                if cmd.startswith("cd "):
                    cwd = (cwd / cmd[3:].strip()).resolve()
                    continue
                shown = [_text(x) for x in entry.get("out", [])]
                run = run_command(cmd, cwd)
                real = run.shown.split("\n") if run.shown else []
                if _matches(shown, real) is None:
                    continue
                pairs = _refresh(shown, real)
                if pairs is None:
                    continue  # still reported by verify_spec below; needs a hand edit
                for old, new in pairs.items():
                    for a, b in pairs_from(old, new).items():
                        digest_pairs.setdefault(a, b)
                    for old_lit, new_lit in zip(
                        _literal_forms(old), _literal_forms(new), strict=True
                    ):
                        if old_lit in source:
                            source = source.replace(old_lit, new_lit)
                            break
        if source != before:
            with path.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write(source)
            changed.append(path.relative_to(REPO).as_posix())
    changed += refresh_prose(digest_pairs)
    left = [
        p for spec in load_specs() for p in verify_spec(spec)
    ]  # what is still wrong after the rewrite
    return changed, left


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
