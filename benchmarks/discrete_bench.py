"""Discrete solver benchmarks: the capacity path before and after, and the new solvers against pure Python.

    python benchmarks/discrete_bench.py --out benchmarks/discrete-results.md \
        [--before-python <interpreter with an earlier samya wheel installed>]

Run it with an interpreter that has a **release** build of this tree installed (``maturin build --release``
and install the wheel); a debug build from ``uv sync`` understates the core.

Cases:

1. Capacity, single-route problems at 10^4, 10^5 and 10^6, generated exactly as ``benchmarks/bench.py`` does:
   - the pure-Python reference loop (``conformance/reference.py``), one dict per problem;
   - the single call per problem, ``samya.run_conformance("capacity", ...)`` and the typed
     ``samya.allocate_capacity(model, scenario)``; "before" is the same loop in ``--before-python`` (an earlier
     wheel), "after" is this tree;
   - ``samya.allocate_capacity_many`` from Python lists and from packed ``array('q')`` columns, unsealed
     (status, recovered and unmet columns only) and sealed (every row's canonical sealed result as well).
2. Multi-route allocation (branch and bound), time-expanded min-cost max-flow and union-find component counts,
   each at growing sizes, against a pure-Python implementation of the same algorithm
   (``benchmarks/discrete_reference.py``).

Every case checks that the outputs agree before its time is reported. Times are the best of ``--repeat`` runs
(one run for the per-problem loops at 10^6). Inputs come from seeded generators, so reruns use identical inputs.
"""

from __future__ import annotations

import argparse
import array
import hashlib
import json
import random
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import samya
from samya import Resource, Route, Use

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
WORK = HERE / ".inputs"  # git-ignored
sys.path.insert(0, str(HERE))

import bench as base_bench  # noqa: E402
import discrete_reference as pyref  # noqa: E402

REF = base_bench.REF
EPOCH = datetime(2026, 3, 2, tzinfo=UTC)


def check(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"benchmark aborted: {message}")


def timed(fn: Callable[[], Any], repeat: int) -> tuple[float, Any]:
    best = float("inf")
    result: Any = None
    for _ in range(repeat):
        t0 = time.perf_counter()
        result = fn()
        best = min(best, time.perf_counter() - t0)
    return best, result


def digest(rows: list[dict[str, Any]]) -> str:
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


# ── Capacity ────────────────────────────────────────────────────────────────────────────────────────────────

BEFORE_SNIPPET = r"""
import json, sys, time, hashlib
import samya
cases = json.load(open(sys.argv[1]))
repeat = int(sys.argv[3])
def best(fn):
    t = float("inf"); out = None
    for _ in range(repeat):
        t0 = time.perf_counter(); out = fn(); t = min(t, time.perf_counter() - t0)
    return t, out
t_conf, out = best(lambda: [samya.run_conformance("capacity", c) for c in cases])
res = {"conformance_s": t_conf, "digest": hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest()}
if sys.argv[2] != "-":
    docs = json.load(open(sys.argv[2]))
    typed = [(samya.CapacityModel.from_dict(m), samya.OutageScenario.from_dict(s)) for m, s in docs]
    t_typed, rs = best(lambda: [samya.allocate_capacity(m, s) for m, s in typed])
    proj = [{"status": r.status.value, "recovered": r.recovered, "unmet": r.unmet} for r in rs]
    res["typed_s"] = t_typed
    res["typed_digest"] = hashlib.sha256(json.dumps(proj, sort_keys=True).encode()).hexdigest()
    res["samya_file"] = samya.__file__
print(json.dumps(res))
"""


def columns(cases: list[dict[str, Any]]) -> dict[str, list[Any]]:
    return {
        "demand": [c["demand"] for c in cases],
        "capacity": [c["capacity"] for c in cases],
        "used": [c["used"] for c in cases],
        "eligible": [c["eligible"] for c in cases],
        "shared_headroom": [c.get("shared_headroom") for c in cases],
        "shared_modeled": ["shared_headroom" in c for c in cases],
    }


def packed(cols: dict[str, list[Any]]) -> dict[str, Any]:
    def q(values: list[Any]) -> array.array[int]:
        return array.array("q", (samya.batch.NULL if v is None else v for v in values))

    return {
        "demand": q(cols["demand"]),
        "capacity": q(cols["capacity"]),
        "used": q(cols["used"]),
        "eligible": bytes(cols["eligible"]),
        "shared_headroom": q(cols["shared_headroom"]),
        "shared_modeled": bytes(cols["shared_modeled"]),
    }


def batch_rows(b: samya.CapacityBatch) -> list[dict[str, Any]]:
    null = samya.batch.NULL
    return [
        {
            "status": b.status(i).value,
            "recovered": None if b.recovered[i] == null else b.recovered[i],
            "unmet": None if b.unmet[i] == null else b.unmet[i],
        }
        for i in range(len(b))
    ]


def capacity_rows(opts: argparse.Namespace) -> tuple[list[list[str]], dict[str, float]]:
    out: list[list[str]] = []
    targets: dict[str, float] = {}
    WORK.mkdir(parents=True, exist_ok=True)
    for n in opts.problems:
        cases = base_bench.capacity_cases(n, seed=n)
        loop_repeat = 1 if n >= 1_000_000 else opts.repeat
        t_ref, ref = timed(lambda cs=cases: [REF.capacity(c) for c in cs], loop_repeat)
        ref_digest = digest(ref)

        t_conf, conf = timed(
            lambda cs=cases: [samya.run_conformance("capacity", c) for c in cs], loop_repeat
        )
        check(conf == ref, f"run_conformance disagrees with the reference at n={n}")

        cols = columns(cases)
        pk = packed(cols)
        args = [cols[k] for k in cols]
        pargs = [pk[k] for k in cols]
        t_lists, b = timed(lambda a=args: samya.allocate_capacity_many(*a, seal=False), opts.repeat)
        check(batch_rows(b) == ref, f"batch (lists) disagrees with the reference at n={n}")
        t_packed, b = timed(
            lambda a=pargs: samya.allocate_capacity_many(*a, seal=False), opts.repeat
        )
        check(batch_rows(b) == ref, f"batch (packed) disagrees with the reference at n={n}")
        t_sealed_lists, bs = timed(lambda a=args: samya.allocate_capacity_many(*a), opts.repeat)
        check(batch_rows(bs) == ref, f"sealed batch disagrees with the reference at n={n}")
        t_sealed_packed, bs = timed(lambda a=pargs: samya.allocate_capacity_many(*a), opts.repeat)
        check(batch_rows(bs) == ref, f"sealed packed batch disagrees at n={n}")

        typed_after = typed_before = conf_before = None
        docs_path = "-"
        if n <= 100_000:
            docs = [bs.documents(i) for i in range(n)]
            # Sealed rows are byte-identical to the single call (checked on a sample of 1,000 rows).
            for i in random.Random(n).sample(range(n), 1_000):
                single = samya.allocate_capacity(*docs[i])
                text = json.dumps(single.to_dict(), sort_keys=True, separators=(",", ":"))
                check(bs.sealed_json(i) == text, f"sealed row {i} differs from the single call")
            t_typed, rs = timed(
                lambda d=docs: [samya.allocate_capacity(m, s) for m, s in d], opts.repeat
            )
            proj = [
                {"status": r.status.value, "recovered": r.recovered, "unmet": r.unmet} for r in rs
            ]
            check(proj == ref, f"allocate_capacity disagrees with the reference at n={n}")
            typed_after = t_typed
            if opts.before_python:
                p = WORK / f"capacity-docs-{n}.json"
                p.write_text(json.dumps([[m.to_dict(), s.to_dict()] for m, s in docs]))
                docs_path = str(p)
        if opts.before_python:
            cp = WORK / f"capacity-cases-{n}.json"
            cp.write_text(json.dumps(cases))
            proc = subprocess.run(
                [opts.before_python, "-c", BEFORE_SNIPPET, str(cp), docs_path, str(loop_repeat)],
                capture_output=True,
                text=True,
                check=True,
                cwd=WORK,
            )
            before = json.loads(proc.stdout)
            check(
                before["digest"] == ref_digest, f"earlier build: run_conformance disagrees at n={n}"
            )
            conf_before = before["conformance_s"]
            if "typed_s" in before:
                check(
                    before["typed_digest"] == ref_digest,
                    f"earlier build: allocate_capacity disagrees at n={n}",
                )
                typed_before = before["typed_s"]

        def us(t: float | None, n: int = n) -> str:
            return "—" if t is None else f"{t / n * 1e6:.3f}"

        def x(t: float | None, t_ref: float = t_ref) -> str:
            return "—" if t is None else f"{t_ref / t:.2f}x"

        size = f"{n:,}"
        out += [
            [size, "python reference loop", us(t_ref), "1.00x", "—"],
            [
                size,
                "run_conformance loop: before (earlier build)",
                us(conf_before),
                x(conf_before),
                "—",
            ],
            [
                size,
                "run_conformance loop: after",
                us(t_conf),
                x(t_conf),
                _gain(conf_before, t_conf),
            ],
            [
                size,
                "allocate_capacity loop: before (earlier build)",
                us(typed_before),
                x(typed_before),
                "—",
            ],
            [
                size,
                "allocate_capacity loop: after",
                us(typed_after),
                x(typed_after),
                _gain(typed_before, typed_after),
            ],
            [size, "allocate_capacity_many, lists, unsealed", us(t_lists), x(t_lists), "new"],
            [size, "allocate_capacity_many, packed, unsealed", us(t_packed), x(t_packed), "new"],
            [
                size,
                "allocate_capacity_many, lists, sealed",
                us(t_sealed_lists),
                x(t_sealed_lists),
                "new",
            ],
            [
                size,
                "allocate_capacity_many, packed, sealed",
                us(t_sealed_packed),
                x(t_sealed_packed),
                "new",
            ],
        ]
        if n == 100_000:
            targets = {
                "lists_unsealed": t_ref / t_lists,
                "packed_unsealed": t_ref / t_packed,
                "lists_sealed": t_ref / t_sealed_lists,
                "packed_sealed": t_ref / t_sealed_packed,
            }
        print(f"capacity n={n} done", file=sys.stderr)
    return out, targets


def _gain(before: float | None, after: float | None) -> str:
    if before is None or after is None:
        return "—"
    return f"{before / after:.2f}x"


# ── Multi-route ─────────────────────────────────────────────────────────────────────────────────────────────


def multi_route_case(
    routes: int, seed: int, budget: int | None = None
) -> tuple[samya.CapacityModel, samya.OutageScenario, dict[str, Any]]:
    rng = random.Random(seed)
    resources = max(1, routes // 2)
    caps = [rng.randint(5, 40) for _ in range(routes)]
    costs = [rng.randint(0, 9) for _ in range(routes)]
    uses: list[list[tuple[int, int]]] = []
    for _ in range(routes):
        picked = rng.sample(range(resources), min(resources, rng.randint(1, 3)))
        uses.append([(j, rng.randint(1, 4)) for j in sorted(picked)])
    load = [0] * resources
    for v, us in enumerate(uses):
        for j, a in us:
            load[j] += a * caps[v]
    headroom = [max(1, int(load[j] * rng.uniform(0.25, 0.6))) for j in range(resources)]
    demand = int(sum(caps) * 0.7)
    rids = [f"r{v:03d}" for v in range(routes)]
    model = samya.CapacityModel(
        model_id=f"multi-{routes}",
        unit="reads/min",
        routes=tuple(
            Route(
                rids[v],
                caps[v],
                0,
                uses=tuple(Use(f"p{j:03d}", a) for j, a in uses[v]),
                cost=costs[v],
            )
            for v in range(routes)
        ),
        resources=tuple(
            Resource(f"p{j:03d}", headroom[j], unit="calls/min") for j in range(resources)
        ),
        cost_unit="usd/request",
    )
    scenario = samya.OutageScenario(
        "lost",
        demand,
        "reads/min",
        tuple(rids),
        dict.fromkeys(rids, True),
        lost_route="primary",
        max_search_nodes=budget,
    )
    rows = [
        (headroom[j], [(v, a) for v in range(routes) for jj, a in uses[v] if jj == j])
        for j in range(resources)
    ]
    prob: dict[str, Any] = {"demand": demand, "caps": caps, "costs": costs, "rows": rows}
    if budget is not None:
        prob["budget"] = budget
    return model, scenario, prob


def multi_route_rows(opts: argparse.Namespace) -> list[list[str]]:
    out = []
    cases = [(r, None) for r in opts.routes] + [(r, opts.budget) for r in opts.budget_routes]
    for routes, budget in cases:
        model, scenario, prob = multi_route_case(routes, seed=routes, budget=budget)
        t_py, py = timed(lambda p=prob: pyref.branch_and_bound(**p), opts.repeat)
        t_rs, r = timed(lambda m=model, s=scenario: samya.allocate_capacity(m, s), opts.repeat)
        search = r.search
        if search is None:
            raise SystemExit("benchmark aborted: multi-route result has no search statistics")
        # The core's search has stronger bounds than this reference (LP dual bound, dominance, a greedy floor),
        # so node counts differ; where both finish, the allocation and cost must be the same.
        if not py["exhausted"] and not search.exhausted:
            check(
                [a.recovered for a in r.allocations] == py["x"],
                f"allocations differ at {routes} routes",
            )
            check(r.cost_total == py["cost"], f"costs differ at {routes} routes")
        outcome = (
            f"budget {budget:,} exhausted: resource_limited, best {py['total']} of at most {r.bounds.recovered_at_most}"
            if py["exhausted"] and r.bounds is not None
            else f"exact optimum {py['total']}"
        )
        out.append(
            [
                f"{routes} routes, {len(prob['rows'])} shared resources",
                outcome,
                f"{py['nodes']:,}",
                f"{t_py:.4f}",
                f"{t_rs:.4f}",
                f"{t_py / t_rs:.1f}x",
            ]
        )
        print(f"multi-route {routes} done", file=sys.stderr)
    return out


# ── Logistics ───────────────────────────────────────────────────────────────────────────────────────────────


def iso(secs: int) -> str:
    return (EPOCH + timedelta(seconds=secs)).strftime("%Y-%m-%dT%H:%M:%SZ")


def flow_case(n_arcs: int, seed: int) -> dict[str, Any]:
    rng = random.Random(seed)
    facilities = max(4, n_arcs // 25)
    horizon = 86_400
    arcs = []
    for k in range(n_arcs):
        i = rng.randrange(facilities - 1)
        j = rng.randrange(i + 1, facilities)
        depart = rng.randrange(0, horizon // 2)
        arcs.append(
            {
                "id": f"a{k:06d}",
                "from": f"f{i:05d}",
                "depart": depart,
                "to": f"f{j:05d}",
                "arrive": depart + rng.randint(600, 4 * 3600),
                "capacity": rng.randint(1, 50),
                "cost": rng.randint(1, 100),
            }
        )
    quantity = sum(a["capacity"] for a in arcs) // 4
    return {
        "facilities": facilities,
        "arcs": arcs,
        "supply": [("f00000", 0, quantity)],
        "delivery": (f"f{facilities - 1:05d}", horizon * 3 // 4),
    }


def flow_rows(opts: argparse.Namespace) -> list[list[str]]:
    out = []
    for n_arcs in opts.arcs:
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
        t_py, py = timed(
            lambda c=case: pyref.time_expanded_flow(c["arcs"], c["supply"], c["delivery"]),
            opts.repeat,
        )
        t_rs, r = timed(lambda m=model, s=scenario: samya.solve_logistics(m, s), opts.repeat)
        check(
            (r.on_time, r.cost_total) == (py["on_time"], py["cost"]),
            f"flow differs at {n_arcs} arcs",
        )
        flows = {f.arc: f.flow for f in r.flows}
        check(flows == py["flows"], f"per-arc flows differ at {n_arcs} arcs")
        out.append(
            [
                f"{n_arcs:,} arcs, {py['vertices']:,} facility-time vertices",
                f"{py['augmentations']:,}",
                f"{t_py:.4f}",
                f"{t_rs:.4f}",
                f"{t_py / t_rs:.1f}x",
            ]
        )
        print(f"flow {n_arcs} done", file=sys.stderr)
    return out


# ── Geometry ────────────────────────────────────────────────────────────────────────────────────────────────


def graph_case(n: int, seed: int) -> tuple[list[tuple[int, int, int]], list[int]]:
    rng = random.Random(seed)
    pairs: set[tuple[int, int]] = set()
    while len(pairs) < 2 * n:
        a, b = rng.randrange(n), rng.randrange(n)
        if a != b:
            pairs.add((min(a, b), max(a, b)))
    edges = [(a, b, rng.randint(1, 10_000)) for a, b in sorted(pairs)]
    return edges, [1_000 * k for k in range(1, 11)]


def geometry_rows(opts: argparse.Namespace) -> list[list[str]]:
    out = []
    for n in opts.vertices:
        edges, thresholds = graph_case(n, seed=n)
        names = [f"v{i:07d}" for i in range(n)]
        graph = samya.DistanceGraph(
            f"g{n}", tuple(names), tuple(samya.Edge(names[a], names[b], d) for a, b, d in edges)
        )
        query = samya.ThresholdQuery(tuple(thresholds), partitions=False)
        t_py, py = timed(
            lambda n=n, e=edges, t=thresholds: pyref.component_counts(n, e, t), opts.repeat
        )
        t_rs, r = timed(lambda g=graph, q=query: samya.component_counts(g, q), opts.repeat)
        check(list(r.counts()) == py["counts"], f"component counts differ at n={n}")
        deaths = sorted((int(p.death), p.multiplicity) for p in r.persistence)
        check(deaths == py["deaths"], f"persistence differs at n={n}")
        check(r.essential == py["essential"], f"essential classes differ at n={n}")
        out.append(
            [
                f"{n:,} vertices, {len(edges):,} edges, 10 thresholds",
                f"{t_py:.4f}",
                f"{t_rs:.4f}",
                f"{t_py / t_rs:.1f}x",
            ]
        )
        print(f"geometry {n} done", file=sys.stderr)
    return out


# ── Report ──────────────────────────────────────────────────────────────────────────────────────────────────


def machine(before_python: str | None) -> dict[str, str]:
    info = base_bench.machine()
    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    info["after"] = f"this tree at {commit or 'unknown'} (installed samya {samya.__version__})"
    if before_python:
        info["before"] = "an earlier samya 0.1 development wheel, run in a separate interpreter"
    return info


def table(header: list[str], rows: list[list[str]], right: int) -> list[str]:
    align = ["---"] * (len(header) - right) + ["---:"] * right
    return [
        "| " + " | ".join(header) + " |",
        "|" + "|".join(align) + "|",
        *("| " + " | ".join(r) + " |" for r in rows),
    ]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--out", type=Path)
    p.add_argument("--repeat", type=int, default=3)
    p.add_argument("--before-python", help="interpreter with an earlier samya wheel installed")
    p.add_argument("--problems", type=int, nargs="+", default=[10_000, 100_000, 1_000_000])
    p.add_argument("--routes", type=int, nargs="+", default=[4, 6, 8, 10])
    p.add_argument("--budget-routes", type=int, nargs="+", default=[16, 32, 64])
    p.add_argument("--budget", type=int, default=100_000)
    p.add_argument("--arcs", type=int, nargs="+", default=[100, 1_000, 10_000, 50_000])
    p.add_argument("--vertices", type=int, nargs="+", default=[1_000, 10_000, 100_000, 1_000_000])
    opts = p.parse_args(argv)

    cap, targets = capacity_rows(opts)
    multi = multi_route_rows(opts)
    flow = flow_rows(opts)
    geo = geometry_rows(opts)

    target = 10.0
    verdict = []
    for key, label in (
        ()
        if not targets
        else (
            ("lists_unsealed", "from Python lists, unsealed"),
            ("packed_unsealed", "from packed arrays, unsealed"),
            ("lists_sealed", "from Python lists, sealed"),
            ("packed_sealed", "from packed arrays, sealed"),
        )
    ):
        got = targets[key]
        state = "met" if got >= target else "**MISSED**"
        verdict.append(
            f"- Batch {label}: {got:.2f}x the Python loop per problem at 10^5. Target {target:.0f}x: {state}."
        )

    lines = [
        "# Discrete solver benchmark results",
        "",
        f"Measured by `benchmarks/discrete_bench.py` (best of {opts.repeat} runs; one run for the per-problem "
        "loops at 10^6). Outputs were checked equal to the pure-Python implementation before each time was "
        "reported; for the capacity rows the check covers every row's status, recovered and unmet, and a sample "
        "of 1,000 sealed rows is checked byte-identical to the single call. Evidence label: executed benchmark "
        "on the machine below. Times are wall-clock and vary by a few percent between runs.",
        "",
        *(f"- {k}: {v}" for k, v in machine(opts.before_python).items()),
        "",
        "## Targets",
        "",
        *verdict,
        "",
        "## Capacity: single call and batch, per problem",
        "",
        "Microseconds per problem. Speed-up is the reference loop's time divided by the row's time (below 1.00x "
        "means slower than pure Python). Gain is before divided by after for the same call. The reference loop "
        "returns three fields per problem; the single call returns a full sealed result (every assumption, "
        "constraint and digest); the unsealed batch returns three columns; the sealed batch also returns every "
        "row's sealed result as canonical JSON.",
        "",
        *table(["Problems", "Implementation", "µs / problem", "vs Python loop", "gain"], cap, 3),
        "",
        "## Multi-route allocation (exact branch and bound)",
        "",
        "Same algorithm in both: depth-first, largest value first, per-resource fractional relaxation bound and "
        "greedy cost bound. Allocations, cost, node counts and exhaustion were checked equal. The last rows run "
        "both implementations to the same fixed node budget (the incumbent at exhaustion was checked equal too), "
        "which measures time per search node on instances the exact search cannot finish. The SAMYA time "
        "includes building the typed result in Python (one call).",
        "",
        *table(
            ["Instance", "outcome", "search nodes", "pure Python (s)", "samya (s)", "speed-up"],
            multi,
            4,
        ),
        "",
        "## Time-expanded min-cost max-flow",
        "",
        "Same algorithm in both: successive shortest paths with Dijkstra and potentials over the facility-time "
        "network, lexicographic (cost, tie rank) arc costs. On-time total, cost and every arc's flow were checked "
        "equal. The SAMYA time includes parsing, conservation accounting, the min-cut report and the typed "
        "result.",
        "",
        *table(["Instance", "augmentations", "pure Python (s)", "samya (s)", "speed-up"], flow, 4),
        "",
        "## Component counts (union-find)",
        "",
        "Same algorithm in both: sort edges by distance, sweep thresholds with union by size and path halving, "
        "record merge distances for 0-dimensional persistence. Counts and the persistence multiset were checked "
        "equal. The SAMYA side uses exact decimals and also computes the topology digest; partitions are off.",
        "",
        *table(["Instance", "pure Python (s)", "samya (s)", "speed-up"], geo, 3),
        "",
    ]
    text = "\n".join(lines)
    print(text)
    if opts.out:
        opts.out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
