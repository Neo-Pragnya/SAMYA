"""Boundary cost of the geometry and logistics entry points, against pure-Python versions of the same algorithms.

Run from the repository root with an interpreter that has the release wheel of this tree installed:

    python benchmarks/boundary_bench.py --before-python <python with an older wheel> --out benchmarks/boundary-results.md

For each size the pure-Python reference (``benchmarks/discrete_reference.py``) and SAMYA are run on the same
generated input, the answers are checked equal, and the best of ``--repeat`` wall-clock times is reported.
``--before-python`` reruns the document-path calls under another interpreter (an older wheel) for the
before/after columns; the columnar entry point is new, so it has no "before".
"""

from __future__ import annotations

import argparse
import array
import json
import platform
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import discrete_reference as pyref
from discrete_bench import flow_case, graph_case, iso

import samya


def timed(fn: Callable[[], Any], repeat: int) -> tuple[float, Any]:
    best, out = float("inf"), None
    for _ in range(repeat):
        t = time.perf_counter()
        out = fn()
        best = min(best, time.perf_counter() - t)
    return best, out


def geometry_inputs(n: int) -> tuple[list[tuple[int, int, int]], list[int], Any, Any]:
    edges, thresholds = graph_case(n, seed=n)
    names = [f"v{i:07d}" for i in range(n)]
    graph = samya.DistanceGraph(
        f"g{n}", tuple(names), tuple(samya.Edge(names[a], names[b], d) for a, b, d in edges)
    )
    query = samya.ThresholdQuery(tuple(thresholds), partitions=False)
    return edges, thresholds, graph, query


def logistics_inputs(n_arcs: int) -> tuple[dict[str, Any], Any, Any]:
    case = flow_case(n_arcs, seed=n_arcs)
    model = samya.LogisticsModel(
        model_id=f"flow-{n_arcs}",
        quantity_unit="pallets",
        cost_unit="usd",
        facilities=tuple(samya.Facility(f"f{i:05d}") for i in range(case["facilities"])),
        arcs=tuple(
            samya.Arc(
                a["id"],
                a["from"],
                iso(a["depart"]),
                a["to"],
                iso(a["arrive"]),
                a["capacity"],
                a["cost"],
            )
            for a in case["arcs"]
        ),
    )
    (sf, sat, sq) = case["supply"][0]
    scenario = samya.ShipmentScenario(
        "s",
        "pallets",
        (samya.Supply("stock", sf, iso(sat), sq),),
        (samya.Delivery("due", case["delivery"][0], iso(case["delivery"][1])),),
    )
    return case, model, scenario


def child(opts: argparse.Namespace) -> int:
    """Time only the document-path calls (run under the "before" interpreter)."""
    out: dict[str, dict[str, float]] = {"geometry": {}, "logistics": {}}
    for n in opts.vertices:
        _, _, graph, query = geometry_inputs(n)
        out["geometry"][str(n)] = timed(
            lambda graph=graph, query=query: samya.component_counts(graph, query), opts.repeat
        )[0]
    for n_arcs in opts.arcs:
        _, model, scenario = logistics_inputs(n_arcs)
        out["logistics"][str(n_arcs)] = timed(
            lambda model=model, scenario=scenario: samya.solve_logistics(model, scenario),
            opts.repeat,
        )[0]
    print(json.dumps(out))
    return 0


def check(ok: bool, message: str) -> None:
    if not ok:
        raise SystemExit(f"output mismatch: {message}")


def table(header: list[str], rows: list[list[str]]) -> list[str]:
    return [
        "| " + " | ".join(header) + " |",
        "|" + "|".join(["---"] + ["---:"] * (len(header) - 1)) + "|",
        *("| " + " | ".join(r) + " |" for r in rows),
    ]


def ratio(ref: float, t: float | None) -> str:
    return "—" if t is None else f"{ref / t:.2f}x"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--out", type=Path)
    p.add_argument("--repeat", type=int, default=3)
    p.add_argument("--before-python")
    p.add_argument(
        "--before-label",
        default="an older wheel",
        help="how the results file names the before wheel",
    )
    p.add_argument("--vertices", type=int, nargs="+", default=[1_000, 10_000, 100_000, 1_000_000])
    p.add_argument("--arcs", type=int, nargs="+", default=[100, 1_000, 10_000, 50_000])
    p.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    opts = p.parse_args(argv)
    if opts.child:
        return child(opts)

    before: dict[str, dict[str, float]] = {"geometry": {}, "logistics": {}}
    if opts.before_python:
        cmd = [opts.before_python, __file__, "--child", "--repeat", str(opts.repeat), "--vertices"]
        cmd += [str(n) for n in opts.vertices] + ["--arcs"] + [str(n) for n in opts.arcs]
        before = json.loads(subprocess.run(cmd, check=True, capture_output=True, text=True).stdout)

    geo_rows = []
    for n in opts.vertices:
        edges, thresholds, graph, query = geometry_inputs(n)
        t_py, py = timed(
            lambda n=n, edges=edges, thresholds=thresholds: pyref.component_counts(
                n, edges, thresholds
            ),
            opts.repeat,
        )
        t_doc, r_doc = timed(
            lambda graph=graph, query=query: samya.component_counts(graph, query), opts.repeat
        )
        a = array.array("q", [e[0] for e in edges])
        b = array.array("q", [e[1] for e in edges])
        d = array.array("q", [e[2] for e in edges])
        t_col, r_col = timed(
            lambda a=a, b=b, d=d, n=n, t=thresholds: samya.component_counts_columns(a, b, d, n, t),
            opts.repeat,
        )
        la, lb, ld = list(a), list(b), list(d)
        t_lst, r_lst = timed(
            lambda a=la, b=lb, d=ld, n=n, t=thresholds: samya.component_counts_columns(
                a, b, d, n, t
            ),
            opts.repeat,
        )
        for label, r in (("document", r_doc), ("columns", r_col), ("lists", r_lst)):
            check(list(r.counts()) == py["counts"], f"{label} counts at n={n}")
            deaths = sorted((int(x.death), x.multiplicity) for x in r.persistence)
            check(
                deaths == py["deaths"] and r.essential == py["essential"],
                f"{label} persistence at n={n}",
            )
        t_before = before["geometry"].get(str(n))
        geo_rows.append(
            [
                f"{n:,} vertices, {len(edges):,} edges",
                f"{t_py:.4f}",
                "—" if t_before is None else f"{t_before:.4f} ({ratio(t_py, t_before)})",
                f"{t_doc:.4f} ({ratio(t_py, t_doc)})",
                f"{t_col:.4f} ({ratio(t_py, t_col)})",
                f"{t_lst:.4f} ({ratio(t_py, t_lst)})",
            ]
        )
        print(f"geometry {n} done", file=sys.stderr)

    flow_rows = []
    for n_arcs in opts.arcs:
        case, model, scenario = logistics_inputs(n_arcs)
        t_py, py = timed(
            lambda c=case: pyref.time_expanded_flow(c["arcs"], c["supply"], c["delivery"]),
            opts.repeat,
        )
        t_rs, r = timed(lambda m=model, s=scenario: samya.solve_logistics(m, s), opts.repeat)
        check((r.on_time, r.cost_total) == (py["on_time"], py["cost"]), f"flow at {n_arcs} arcs")
        check({f.arc: f.flow for f in r.flows} == py["flows"], f"per-arc flows at {n_arcs} arcs")
        t_before = before["logistics"].get(str(n_arcs))
        flow_rows.append(
            [
                f"{n_arcs:,} arcs",
                f"{t_py:.4f}",
                "—" if t_before is None else f"{t_before:.4f} ({ratio(t_py, t_before)})",
                f"{t_rs:.4f} ({ratio(t_py, t_rs)})",
            ]
        )
        print(f"logistics {n_arcs} done", file=sys.stderr)

    lines = [
        "# Geometry and logistics: boundary cost",
        "",
        f"Measured by `benchmarks/boundary_bench.py` (best of {opts.repeat}). Evidence label: executed benchmark on "
        "the machine below. Every SAMYA answer was checked equal to the pure-Python reference before its time was "
        "reported. Times are seconds; the figure in brackets is the reference time divided by the row's time "
        "(below 1.00x means slower than pure Python). The pure-Python reference returns only counts and merge "
        "distances; SAMYA returns a sealed result with input, topology and result digests and the full "
        "filtration (one level per distinct distance).",
        "",
        f"- Machine: {platform.platform()}, {platform.machine()}; Python {platform.python_version()}; "
        f"samya {samya.__version__}",
        f"- Before: {opts.before_label if opts.before_python else 'not measured'}",
        "",
        "## Component counts (10 thresholds, partitions off)",
        "",
        *table(
            [
                "Graph",
                "Python reference",
                "before: document path",
                "after: document path",
                "after: columns (int64 arrays)",
                "after: columns (lists)",
            ],
            geo_rows,
        ),
        "",
        "## Time-expanded min-cost flow",
        "",
        *table(["Network", "Python reference", "before", "after"], flow_rows),
        "",
    ]
    text = "\n".join(lines)
    if opts.out:
        opts.out.write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
