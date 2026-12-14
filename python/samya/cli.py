"""``samya`` command line: JSON in, JSON out.

Exit codes: 0 when a result was produced (whatever its status), 2 when the input could not be evaluated
(a JSON error object is written to stderr).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from samya import __version__
from samya._bridge import write_result
from samya._common import loads_strict
from samya.conformance import adapter_main
from samya.errors import SamyaError

__all__ = ["main"]


def _load(path: str) -> Any:
    data = sys.stdin.buffer.read() if path == "-" else Path(path).read_bytes()
    return loads_strict(data)


def _error(exc: SamyaError | OSError, indent: int | None) -> int:
    """Write the documented error object ``{"error": {"code", "message", "path"}}`` to stderr; return 2.

    ``message`` is the same sentence as the Python exception's ``message`` (code and path are separate fields).
    An unreadable file has code ``io``, a message naming the file and the reason, and an empty ``path``.
    """
    if isinstance(exc, SamyaError):
        payload = {"code": exc.code, "message": exc.message, "path": exc.path}
    else:
        reason = exc.strerror or str(exc)
        name = exc.filename
        message = reason if name is None else f"cannot read {str(name)!r}: {reason}"
        payload = {"code": "io", "message": message, "path": ""}
    sys.stderr.write(json.dumps({"error": payload}, indent=indent) + "\n")
    return 2


def _print(operation: str, request: Callable[[], dict[str, Any]], indent: int | None) -> int:
    """Run ``operation`` and print its result as ``json.dumps(result, indent=indent, sort_keys=True)`` and a newline.

    The result is written a piece at a time from the core's own text, never parsed into Python objects, so a large
    result needs about one copy of its size in memory. An error prints nothing on stdout: the core reports it
    before any of the result is written. A failure to write stdout itself is not caught, as before.
    """
    try:
        document = request()
    except (SamyaError, OSError) as exc:
        return _error(exc, indent)
    try:
        write_result(operation, document, sys.stdout.write, indent)
    except SamyaError as exc:
        return _error(exc, indent)
    sys.stdout.write("\n")
    return 0


def _pair(args: argparse.Namespace, first: str, second: str) -> dict[str, Any]:
    if args.request is not None:
        request = _load(args.request)
        if not isinstance(request, dict):
            raise SamyaError("validation.field", f"expected an object with {first} and {second}")
        return request
    if args.a is None or args.b is None:
        raise SamyaError("validation.field", f"give --request, or both --{first} and --{second}")
    return {first: _load(args.a), second: _load(args.b)}


_COMMANDS = {
    "capacity": (
        "allocate_capacity",
        "model",
        "scenario",
        "Allocate displaced demand (SAM-CAPACITY).",
    ),
    "fracture": ("solve_fracture", "model", "scenario", "Exact parallel-member fracture cascade."),
    "members": ("evaluate_members", "model", "scenario", "Member forces, residual and reactions."),
    "compare": (
        "compare",
        "baseline",
        "candidate",
        "Compare two allocation results or two fracture results.",
    ),
    # --- discrete ---
    "capacity-many": (
        "allocate_capacity_many",
        "columns",
        "options",
        "Allocate many single-route problems given as columns.",
    ),
    "logistics": (
        "solve_logistics",
        "model",
        "scenario",
        "On-time recovery on a time-expanded network (SAM-LOGISTICS).",
    ),
    "components": (
        "component_counts",
        "graph",
        "query",
        "Component counts and persistence of a distance graph (SAM-GEOMETRY).",
    ),
    "benchmark": (
        "evaluate_benchmark",
        "manifest",
        "observations",
        "Paired comparison against a declared baseline (SAM-BENCH).",
    ),
}


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="samya",
        description="SAMYA: validate a model, run a solver on a frozen scenario, print the result as JSON.",
    )
    p.add_argument("--version", action="version", version=f"samya {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    for name, (_, first, second, help_text) in _COMMANDS.items():
        sp = sub.add_parser(name, help=help_text, description=help_text)
        sp.add_argument(
            "--request", help=f"JSON file (or - for stdin) holding {{{first!r}, {second!r}}}"
        )
        sp.add_argument(f"--{first}", dest="a", help=f"JSON file holding the {first}")
        sp.add_argument(f"--{second}", dest="b", help=f"JSON file holding the {second}")
        sp.add_argument("--indent", type=int, default=None, help="pretty-print with this indent")
    sub.add_parser(
        "conformance-adapter",
        help="Read one {operation, input} object from stdin and print the conformance projection.",
    )
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "conformance-adapter":
        return adapter_main()
    operation, first, second, _ = _COMMANDS[args.command]
    return _print(operation, lambda: _pair(args, first, second), args.indent)


# --- mechanics ---
_COMMANDS.update(
    {
        "equilibrium": (
            "solve_equilibrium",
            "model",
            "scenario",
            "Static equilibrium of a network or lattice (converged, underdetermined, no_load_path, "
            "resource_limited).",
        ),
        "elastic-display": (
            "elastic_display",
            "run",
            "display",
            "Density estimates of a saved elastic run at several bandwidths (display sensitivity).",
        ),
    }
)

# Commands that take one document.
_SINGLE = {
    "lattice": (
        "build_lattice",
        "model",
        "Expand a samya.lattice/1 specification into the explicit network model.",
    ),
    "elastic": (
        "run_elastic_experiment",
        "manifest",
        "Run a samya.elastic-experiment/1 manifest (SAM-ELASTIC).",
    ),
}

_two_document_parser = _parser
_two_document_main = main


def _parser() -> argparse.ArgumentParser:  # type: ignore[no-redef]
    p = _two_document_parser()
    sub = next(a for a in p._actions if isinstance(a, argparse._SubParsersAction))
    for name, (_, doc, help_text) in _SINGLE.items():
        sp = sub.add_parser(name, help=help_text, description=help_text)
        sp.add_argument(
            f"--{doc}", dest="a", required=True, help=f"JSON file (or - for stdin): the {doc}"
        )
        sp.add_argument("--indent", type=int, default=None, help="pretty-print with this indent")
    return p


def main(argv: Sequence[str] | None = None) -> int:  # type: ignore[no-redef]
    words = list(sys.argv[1:] if argv is None else argv)
    if not words or words[0] not in _SINGLE:
        return _two_document_main(argv)
    args = _parser().parse_args(words)
    operation, doc, _ = _SINGLE[args.command]
    return _print(operation, lambda: {doc: _load(args.a)}, args.indent)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
