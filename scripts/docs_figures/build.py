#!/usr/bin/env python3
"""Regenerate the docs figures, terminal walkthroughs and explainer data from real runs of the package.

    python scripts/docs_figures/build.py              # write everything (make docs-figures)
    python scripts/docs_figures/build.py --check      # regenerate in memory, compare with the committed files,
                                                      # lint every SVG and re-run every walkthrough command
                                                      # (make docs-figures-check); exit 1 on any difference
    python scripts/docs_figures/build.py --only capacity-fill --only first-run
    python scripts/docs_figures/build.py --update-flows   # rewrite changed output lines in flows/*.py from
                                                      # real runs, then write everything (make docs-regen)

Outputs (all owned by this kit; a file there that no generator writes is reported as stale):
    docs/assets/figures/<name>.svg     from @figure("<name>") functions in fig_*.py / mech_*.py
    docs/assets/flows/<id>.svg         from SPECS in flows/*.py, rendered with term_flow.py
    website/src/data/<name>.json       from @data("<name>") functions in data_*.py / fig_*.py / mech_*.py
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from check_svg import check_svg  # noqa: E402
from flows import load_specs, render_spec, update_specs, verify_spec  # noqa: E402
from registry import DATA, FIGURES  # noqa: E402
from samya_run import REPO  # noqa: E402

FIGURE_DIR = Path("docs/assets/figures")
FLOW_DIR = Path("docs/assets/flows")
DATA_DIR = Path("website/src/data")
MODULE_PREFIXES = ("fig_", "mech_", "data_")


def discover() -> None:
    """Import every generator module so it registers its figures and data."""
    for path in sorted(HERE.glob("*.py")):
        if path.stem.startswith(MODULE_PREFIXES):
            importlib.import_module(path.stem)


def generate(only: set[str] | None = None) -> dict[Path, str]:
    """Every output as {path relative to the repository: text}."""
    discover()
    out: dict[Path, str] = {}
    for name in sorted(FIGURES):
        if only and name not in only:
            continue
        out[FIGURE_DIR / f"{name}.svg"] = FIGURES[name]()
    for spec in load_specs():
        if only and spec["id"] not in only:
            continue
        out[FLOW_DIR / f"{spec['id']}.svg"] = render_spec(spec)
    for name in sorted(DATA):
        if only and name not in only:
            continue
        payload = DATA[name]()
        out[DATA_DIR / f"{name}.json"] = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    return out


def committed() -> set[Path]:
    """Files in the kit's output folders now."""
    found: set[Path] = set()
    for folder, pattern in ((FIGURE_DIR, "*.svg"), (FLOW_DIR, "*.svg"), (DATA_DIR, "**/*.json")):
        root = REPO / folder
        if root.is_dir():
            found.update(p.relative_to(REPO) for p in root.glob(pattern))
    return found


def lint(outputs: dict[Path, str]) -> list[str]:
    problems: list[str] = []
    for rel, text in sorted(outputs.items()):
        if rel.suffix == ".svg":
            kind = "flow" if rel.parent == FLOW_DIR else "figure"
            problems += [f"{rel}: {p}" for p in check_svg(text, kind=kind)]
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--check", action="store_true", help="compare with the committed files instead of writing"
    )
    ap.add_argument(
        "--only", action="append", help="limit to these figure, walkthrough or data names"
    )
    ap.add_argument(
        "--update-flows",
        action="store_true",
        help="first rewrite walkthrough output lines whose values changed (review the diff)",
    )
    args = ap.parse_args(argv)
    if args.update_flows:
        if args.check:
            ap.error("--update-flows writes files; it cannot be combined with --check")
        changed, left = update_specs()
        for rel in changed:
            print(f"updated {rel}")
        if left:
            for p in left:
                print(p)
            print("walkthroughs still differ from real runs: edit the specs above by hand")
            return 1
    only = set(args.only) if args.only else None
    outputs = generate(only)
    problems = lint(outputs)

    if args.check:
        for spec in load_specs():
            if only and spec["id"] not in only:
                continue
            problems += verify_spec(spec)
        for rel, text in sorted(outputs.items()):
            target = REPO / rel
            if not target.exists():
                problems.append(f"{rel}: missing (run make docs-figures and commit it)")
            elif target.read_text(encoding="utf-8").replace("\r\n", "\n") != text:
                problems.append(
                    f"{rel}: differs from what the package produces now (run make docs-figures)"
                )
        if not only:
            for rel in sorted(committed() - set(outputs)):
                problems.append(
                    f"{rel}: stale (no generator writes it; delete it or add its generator)"
                )
        for p in problems:
            print(p)
        print(
            f"checked {len(outputs)} generated files: {'OK' if not problems else f'{len(problems)} problem(s)'}"
        )
        return 1 if problems else 0

    for p in problems:
        print(p)
    if problems:
        print("not written: fix the problems above")
        return 1
    for rel, text in sorted(outputs.items()):
        target = REPO / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    removed = []
    if not only:
        for rel in sorted(committed() - set(outputs)):
            (REPO / rel).unlink()
            removed.append(rel)
    print(f"wrote {len(outputs)} files" + (f", removed {len(removed)} stale" if removed else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
