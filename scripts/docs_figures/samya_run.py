"""Run the real package for figures, walkthroughs and examples: the CLI, commands from a spec, seal checks.

Everything a figure or page shows comes through here or through ``import samya`` directly.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import subprocess
import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

__all__ = [
    "EXAMPLES",
    "REPO",
    "CommandRun",
    "canonical",
    "load_json",
    "normalize",
    "run_command",
    "samya_cli",
    "seal_ok",
]

#: The repository root (this file is scripts/docs_figures/samya_run.py).
REPO = Path(__file__).resolve().parents[2]
EXAMPLES = REPO / "examples"


@dataclass(frozen=True)
class CommandRun:
    """What a command printed: stdout, stderr and its exit status."""

    argv: tuple[str, ...]
    code: int
    stdout: str
    stderr: str

    @property
    def shown(self) -> str:
        """What a terminal shows: stdout, then stderr, normalised (see ``normalize``)."""
        return normalize(self.stdout + self.stderr)


def normalize(text: str) -> str:
    """Line endings to ``\\n``, trailing spaces removed, no trailing blank lines (stable on every platform)."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        {"NO_COLOR": "1", "COLUMNS": "100", "PYTHONHASHSEED": "0", "PYTHONIOENCODING": "utf-8"}
    )
    env.pop("SAMYA_THREADS", None)  # results do not depend on it, but keep runs alike
    return env


def _argv(words: list[str]) -> list[str]:
    """Map a documented command to the interpreter running this kit: ``samya ...`` and ``python ...``."""
    if not words:
        raise ValueError("empty command")
    if words[0] == "samya":
        return [sys.executable, "-m", "samya", *words[1:]]
    if words[0] in ("python", "python3"):
        return [sys.executable, *words[1:]]
    raise ValueError(
        f"only 'samya ...' and 'python ...' commands can be run and checked, not {words[0]!r}"
    )


def run_command(command: str, cwd: Path, stdin: str | None = None) -> CommandRun:
    """Run one documented shell-style command (``samya ...`` or ``python ...``) in ``cwd``."""
    words = shlex.split(command)
    argv = _argv(words)
    proc = subprocess.run(
        argv,
        cwd=cwd,
        env=_env(),
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
        check=False,
    )
    return CommandRun(tuple(words), proc.returncode, proc.stdout, proc.stderr)


def samya_cli(*args: str, cwd: Path = REPO, stdin: str | None = None) -> CommandRun:
    """Run ``samya <args>`` with this interpreter."""
    return run_command(shlex.join(["samya", *args]), cwd, stdin)


def load_json(path: str | Path) -> Any:
    """Read a JSON file relative to the repository root (or absolute)."""
    p = Path(path)
    return json.loads((p if p.is_absolute() else REPO / p).read_text(encoding="utf-8"))


def _float(x: float) -> str:
    r = repr(x)
    if "e" not in r:
        return r
    mantissa, exp = r.split("e")
    if int(exp) == -5:
        return format(Decimal(r), "f")
    return f"{mantissa}e{'+' if int(exp) > 0 else '-'}{abs(int(exp))}"


def canonical(value: Any) -> str:
    """Canonical JSON as docs/concepts/architecture.md defines it (sorted keys, compact, ASCII escapes)."""
    if isinstance(value, float):
        return _float(value)
    if isinstance(value, dict):
        return (
            "{" + ",".join(json.dumps(k) + ":" + canonical(value[k]) for k in sorted(value)) + "}"
        )
    if isinstance(value, list):
        return "[" + ",".join(canonical(x) for x in value) + "]"
    return json.dumps(value, ensure_ascii=True)


def seal_ok(result: dict[str, Any]) -> bool:
    """Recompute ``result_sha256`` without SAMYA and compare (the check in docs/concepts/architecture.md)."""
    body = {k: v for k, v in result.items() if k != "result_sha256"}
    return hashlib.sha256(canonical(body).encode("ascii")).hexdigest() == result["result_sha256"]
