#!/usr/bin/env python3
"""Run every example, compare its output with the committed expected output, and check the docs quote both exactly.

    python scripts/docs_figures/examples_check.py            # make examples-check (exit 1 on any difference)
    python scripts/docs_figures/examples_check.py --update   # make examples-update: rewrite expected outputs and
                                                             # the quoted blocks in the docs from real runs

Examples:
    examples/<dir>/<name>.py    a script, run as ``python <name>.py`` in its own folder
    examples/<dir>/<name>.cmd   one ``samya ...`` command line, run in its own folder; ``#`` lines are comments,
                                an ``exit: N`` line gives the expected exit status (default 0)
    examples/<dir>/expected/<name>.txt   what it prints (stdout, then stderr), committed

Quoting in Markdown (docs/**/*.md and README.md): put ``<!-- include: examples/first_run.py -->`` on the line
before a fenced code block; the block must equal that file (``lines=3-10`` after the path quotes a range).
In docs/learn/, docs/mechanics/ and docs/applications/ every python, text, console or json block needs an include
marker, or a ``<!-- not-run: why -->`` marker for a block that is not a runnable claim (for example a signature).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from digests import pairs_from, refresh_prose, unbacked_digests  # noqa: E402
from samya_run import EXAMPLES, REPO, normalize, run_command  # noqa: E402

INCLUDE = re.compile(
    r"^<!--\s*include:\s*(?P<path>\S+)(?:\s+lines=(?P<a>\d+)-(?P<b>\d+))?\s*-->\s*$"
)
NOT_RUN = re.compile(r"^<!--\s*not-run:\s*\S.*-->\s*$")
FENCE = re.compile(r"^(?P<fence>```+|~~~+)\s*(?P<lang>[\w+-]*)")
STRICT_DIRS = ("docs/learn/", "docs/mechanics/", "docs/applications/")
STRICT_LANGS = {"python", "text", "console", "json", "bash", "sh", "shell"}


def examples() -> list[Path]:
    found = [
        p
        for p in sorted(EXAMPLES.rglob("*"))
        if p.suffix in (".py", ".cmd")
        and "expected" not in p.relative_to(EXAMPLES).parts
        and not p.name.startswith("_")
        and "__pycache__" not in p.parts
    ]
    return found


def expected_path(example: Path) -> Path:
    return example.parent / "expected" / f"{example.stem}.txt"


def _cmd_parts(example: Path) -> tuple[str, int]:
    command = ""
    exit_code = 0
    for line in example.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("exit:"):
            exit_code = int(stripped.split(":", 1)[1])
        elif command:
            raise SystemExit(f"{example}: one command per .cmd file")
        else:
            command = stripped
    if not command:
        raise SystemExit(f"{example}: no command")
    return command, exit_code


def run_example(example: Path) -> tuple[str, list[str]]:
    """The example's normalised output, and problems (wrong exit status)."""
    if example.suffix == ".py":
        command, want = f"python {example.name}", 0
    else:
        command, want = _cmd_parts(example)
    run = run_command(command, example.parent)
    problems = []
    if run.code != want:
        problems.append(
            f"{example.relative_to(REPO)}: exit status {run.code}, expected {want}\n{run.shown}"
        )
    return run.shown + "\n", problems


def _quoted(rel: str, a: str | None, b: str | None) -> str:
    text = normalize((REPO / rel).read_text(encoding="utf-8"))
    if a and b:
        lines = text.split("\n")
        text = "\n".join(lines[int(a) - 1 : int(b)])
    return text


def check_markdown(path: Path, update: bool) -> list[str]:
    """Problems with quoted blocks in one Markdown file; with ``update`` rewrite them from the files."""
    rel_md = path.relative_to(REPO).as_posix()
    strict = rel_md.startswith(STRICT_DIRS)
    lines = path.read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")
    out: list[str] = []
    problems: list[str] = []
    pending: tuple[str, str | None, str | None] | None = None
    marked = False
    i = 0
    while i < len(lines):
        line = lines[i]
        inc = INCLUDE.match(line.strip())
        if inc:
            pending = (inc["path"], inc["a"], inc["b"])
            marked = True
            out.append(line)
            i += 1
            continue
        if NOT_RUN.match(line.strip()):
            marked = True
            out.append(line)
            i += 1
            continue
        fence = FENCE.match(line)
        if fence:
            close = fence["fence"]
            j = i + 1
            while j < len(lines) and not lines[j].startswith(close):
                j += 1
            body = "\n".join(lines[i + 1 : j])
            lang = fence["lang"].lower()
            if pending is not None:
                src, a, b = pending
                if not (REPO / src).is_file():
                    problems.append(f"{rel_md}:{i + 1}: include of missing file {src}")
                    out.extend(lines[i : j + 1])
                else:
                    want = _quoted(src, a, b)
                    if normalize(body) != want:
                        if update:
                            out.append(line)
                            out.extend(want.split("\n"))
                            out.append(lines[j] if j < len(lines) else close)
                            i = j + 1
                            pending, marked = None, False
                            continue
                        problems.append(
                            f"{rel_md}:{i + 1}: block differs from {src} (run make examples-update)"
                        )
                    out.extend(lines[i : j + 1])
            else:
                if strict and lang in STRICT_LANGS and not marked:
                    problems.append(
                        f"{rel_md}:{i + 1}: {lang} block with no include or not-run marker (beginner pages quote "
                        "checked examples)"
                    )
                out.extend(lines[i : j + 1])
            pending, marked = None, False
            i = j + 1
            continue
        if line.strip():
            if pending is not None:
                problems.append(f"{rel_md}:{i + 1}: include marker is not followed by a code block")
            pending, marked = None, False
        out.append(line)
        i += 1
    if update:
        new = "\n".join(out)
        if new != "\n".join(lines):
            with path.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write(new)
    return problems


def _update_pass(found: list[Path], pairs: dict[str, str]) -> bool:
    """Run every example and write its expected output; True when any file changed.

    Digests that changed between the old and the new output are added to ``pairs`` (old -> new).
    """
    changed = False
    for example in found:
        shown, _ = run_example(example)
        exp = expected_path(example)
        before = exp.read_text(encoding="utf-8").replace("\r\n", "\n") if exp.exists() else None
        if before == shown:
            continue
        if before is not None:
            for old, new in pairs_from(before, shown).items():
                pairs.setdefault(old, new)
        exp.parent.mkdir(parents=True, exist_ok=True)
        with exp.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(shown)
        changed = True
    return changed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--update", action="store_true", help="rewrite expected outputs and quoted blocks"
    )
    args = ap.parse_args(argv)
    problems: list[str] = []
    found = examples()
    if args.update:
        # Some examples read another example's saved output (check_seal.py reads cli/expected/capacity.txt),
        # so rewrite until a pass changes nothing.
        pairs: dict[str, str] = {}
        for _ in range(3):
            if not _update_pass(found, pairs):
                break
        else:
            problems.append(
                "expected outputs still change after 3 passes: an example is not deterministic"
            )
        for rel in refresh_prose(pairs):
            print(f"carried changed digests into {rel}")
    for example in found:
        shown, run_problems = run_example(example)
        problems += run_problems
        exp = expected_path(example)
        rel = exp.relative_to(REPO)
        if args.update:
            continue
        if not exp.exists():
            problems.append(f"{rel}: missing (run make examples-update and commit it)")
        elif exp.read_text(encoding="utf-8").replace("\r\n", "\n") != shown:
            problems.append(f"{rel}: the example now prints something else:\n{shown}")
    for exp in sorted(EXAMPLES.rglob("expected/*.txt")):
        stems = {e.stem for e in found if e.parent == exp.parent.parent}
        if exp.stem not in stems:
            problems.append(f"{exp.relative_to(REPO)}: stale (no example with this name)")
    md_files = [*sorted((REPO / "docs").rglob("*.md")), REPO / "README.md"]
    for md in md_files:
        problems += check_markdown(md, args.update)
    problems += unbacked_digests()
    for p in problems:
        print(p)
    print(
        f"ran {len(found)} examples, checked {len(md_files)} Markdown files: "
        + ("OK" if not problems else f"{len(problems)} problem(s)")
    )
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
