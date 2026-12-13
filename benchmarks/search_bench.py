"""How large a random multi-route instance the exact search proves optimal within the default node budget.

Run from the repository root:

    python benchmarks/search_bench.py --before-python <python with an older wheel> --out benchmarks/search-results.md

Instances come from ``discrete_bench.multi_route_case`` (routes with 1-3 shared resources each, resources =
routes / 2, headroom 25-60 % of the load, demand 70 % of total capacity), several seeds per size, solved with
the default budget of 1,000,000 search nodes through ``samya.allocate_capacity``. For each size the table gives
how many seeds were proved optimal, the median and largest node count, and the slowest wall-clock time. Where
both wheels prove optimality, their allocations are checked equal.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from discrete_bench import multi_route_case

import samya


def run(routes: list[int], seeds: int) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for n in routes:
        rows = []
        for seed in range(seeds):
            model, scenario, _ = multi_route_case(n, seed=1000 * n + seed)
            t = time.perf_counter()
            r = samya.allocate_capacity(model, scenario)
            dt = time.perf_counter() - t
            search = r.search
            if search is None:
                raise SystemExit("a multi-route result has no search statistics")
            rows.append(
                {
                    "status": r.status.value,
                    "nodes": search.nodes,
                    "exhausted": search.exhausted,
                    "seconds": dt,
                    "x": [a.recovered for a in r.allocations],
                    "cost": r.cost_total,
                    "upper": None if r.bounds is None else r.bounds.recovered_at_most,
                    "total": r.recovered,
                }
            )
        out[str(n)] = rows
        print(f"search {n} routes done", file=sys.stderr)
    return out


def summary(rows: list[dict[str, Any]]) -> str:
    solved = [r for r in rows if not r["exhausted"]]
    nodes = [r["nodes"] for r in rows]
    worst = max(r["seconds"] for r in rows)
    return (
        f"{len(solved)}/{len(rows)} proved; nodes median {statistics.median(nodes):,.0f}, "
        f"max {max(nodes):,}; slowest {worst:.3f} s"
    )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--out", type=Path)
    p.add_argument("--routes", type=int, nargs="+", default=[8, 10, 12, 14, 16, 20, 24, 32, 40, 48])
    p.add_argument("--seeds", type=int, default=5)
    p.add_argument("--before-python")
    p.add_argument("--before-label", default="an older wheel")
    p.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    opts = p.parse_args(argv)
    if opts.child:
        print(json.dumps(run(opts.routes, opts.seeds)))
        return 0
    before: dict[str, list[dict[str, Any]]] = {}
    if opts.before_python:
        cmd = [opts.before_python, __file__, "--child", "--seeds", str(opts.seeds), "--routes"]
        cmd += [str(n) for n in opts.routes]
        before = json.loads(subprocess.run(cmd, check=True, capture_output=True, text=True).stdout)
    after = run(opts.routes, opts.seeds)
    table = [
        "| Routes (shared resources) | before | after |",
        "|---|---|---|",
    ]
    for n in opts.routes:
        a = after[str(n)]
        b = before.get(str(n))
        if b is not None:
            for rb, ra in zip(b, a, strict=True):
                proved = not rb["exhausted"] and not ra["exhausted"]
                if proved and (rb["x"], rb["cost"]) != (ra["x"], ra["cost"]):
                    raise SystemExit(f"allocations differ at {n} routes")
        table.append(f"| {n} ({max(1, n // 2)}) | {summary(b) if b else '—'} | {summary(a)} |")
    lines = [
        "# Multi-route exact search: proven optimality within the default budget",
        "",
        f"Measured by `benchmarks/search_bench.py` ({opts.seeds} seeds per size, default budget of 1,000,000 "
        "search nodes, one run each). Evidence label: executed benchmark on the machine below. A seed is "
        "'proved' when the search finished inside the budget (status `complete` or `partial`); otherwise the "
        "result is `resource_limited` with bounds. Where both wheels proved a seed, the allocations and costs "
        "were checked equal.",
        "",
        f"- Machine: {platform.platform()}, {platform.machine()}; Python {platform.python_version()}; "
        f"samya {samya.__version__}",
        f"- Before: {opts.before_label if opts.before_python else 'not measured'}",
        "",
        *table,
        "",
    ]
    text = "\n".join(lines)
    if opts.out:
        opts.out.write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
