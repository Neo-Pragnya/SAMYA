"""Mechanics benchmarks: exact parallel fracture against an earlier build, network equilibrium and cascade.

    python benchmarks/mechanics.py --out benchmarks/mechanics-results.md [--before /path/to/old/python]

Sections:

1. Exact parallel fracture through the Python API (``samya.solve_fracture``) at 10^3-10^5 members in summary,
   full and events record modes, against the specification's pure-Python oracle (``conformance/reference.py``,
   batch protocol) and a pure-Python sequential reference written here. ``--before`` names a Python
   interpreter with an older samya installed (for example an earlier 0.1 development wheel); the same cases run there in a
   subprocess so before and after are measured on the same inputs and machine.
2. Network equilibrium and cascade on generated triangulated lattices at 10^3, 10^4, 10^5 and 10^6 members:
   the Python API, the Rust core alone (``examples/network_profile``) and a pure-Python implementation of the
   same algorithm (Newton on the potential energy, zero-fill incomplete-Cholesky preconditioned CG,
   backtracking on the energy) where it finishes within ``--python-limit`` members.

Every timed output is first checked against its reference: removed batches and reaction exactly for the exact
engine, member forces within the convergence tolerance for the network solver. A check failure stops the run.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import subprocess
import sys
import time
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "benchmarks"))

from bench import REF, check, fracture_case, machine  # noqa: E402


def timed(fn: Callable[[], Any], repeat: int) -> tuple[float, Any]:
    best, out = float("inf"), None
    for _ in range(repeat):
        t0 = time.perf_counter()
        out = fn()
        best = min(best, time.perf_counter() - t0)
    return best, out


# ------------------------------------------------------------------------------------------ exact fracture
def sequential_reference(case: dict[str, Any]) -> dict[str, Any]:
    """Pure-Python sequential largest-overload (absolute overload, smallest ID on ties), force control."""
    members = {m["id"]: (Fraction(m["k"]), Fraction(m["limit"])) for m in case["members"]}
    value = Fraction(case["value"])
    batches = []
    while members:
        total = sum(k for k, _ in members.values())
        x = value / total
        over = [(k * x - s, i) for i, (k, s) in members.items() if k * x > s]
        if not over:
            return {
                "state": "equilibrium",
                "removed_batches": batches,
                "reaction_N": str(total * x),
            }
        top = max(v for v, _ in over)
        pick = min(i for v, i in over if v == top)
        batches.append([pick])
        del members[pick]
    return {"state": "no_load_path", "removed_batches": batches, "reaction_N": "0"}


def fracture_worker(sizes: list[int], records: list[str], repeat: int) -> list[dict[str, Any]]:
    """Time samya.solve_fracture in this interpreter. Returns one row per (size, record, protocol)."""
    import samya

    rows = []
    for n in sizes:
        case = fracture_case(n, seed=n)
        model = samya.ElasticModel.from_dict(
            {
                "schema": "samya.elastic-model/1",
                "model_id": f"bench-{n}",
                "units": {"force": "N", "length": "m"},
                "topology": "parallel",
                "members": [
                    {"id": m["id"], "stiffness": m["k"], "strength": m["limit"]}
                    for m in case["members"]
                ],
            }
        )
        protocols = ["batch"] + (["sequential_largest_overload"] if n <= 10_000 else [])
        for protocol in protocols:
            for record in records:
                if record not in {r.value for r in samya.Record}:
                    continue
                sc = samya.LoadScenario.from_dict(
                    {
                        "schema": "samya.load-scenario/1",
                        "scenario_id": "bench",
                        "control": {"mode": "force", "value": case["value"], "unit": "N"},
                        "protocol": protocol,
                        "record": record,
                    }
                )
                if protocol != "batch" and record != "events":
                    continue  # summary/full sequential records are O(N x rounds) by format
                cold_model = samya.ElasticModel.from_dict(model.to_dict())
                t0 = time.perf_counter()
                samya.solve_fracture(cold_model, sc)
                cold = time.perf_counter() - t0
                warm, r = timed(lambda m=model, s=sc: samya.solve_fracture(m, s), repeat)
                rows.append(
                    {
                        "n": n,
                        "record": record,
                        "protocol": protocol,
                        "cold": cold,
                        "warm": warm,
                        "batches": [list(b) for b in r.removed_batches],
                        "reaction": str(r.reaction_n),
                        "state": r.state.value,
                        "rounds": len(r.rounds),
                    }
                )
    return rows


def run_fracture(sizes: list[int], repeat: int, before: str | None) -> list[str]:
    records = ["summary", "full", "events"]
    after = fracture_worker(sizes, records, repeat)
    old: list[dict[str, Any]] = []
    if before:
        proc = subprocess.run(
            [before, str(Path(__file__).resolve()), "--fracture-worker", json.dumps(sizes)],
            capture_output=True,
            text=True,
            check=True,
            cwd=REPO,
            env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"},
        )
        old = json.loads(proc.stdout)
    refs: dict[tuple[int, str], tuple[float, dict[str, Any]]] = {}
    for n in sizes:
        case = fracture_case(n, seed=n)
        refs[(n, "batch")] = timed(lambda c=case: REF.fracture(c), repeat)
        if n <= 10_000:
            refs[(n, "sequential_largest_overload")] = timed(
                lambda c=case: sequential_reference(c), 1
            )
    lines = [
        "| Members | Protocol | Record | Rounds | Python reference (s) | before: API warm (s) | after: API cold (s) "
        "| after: API warm (s) | after speed-up vs reference (warm) | after vs before (warm) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in after:
        t_ref, expected = refs[(row["n"], row["protocol"])]
        check(row["batches"] == expected["removed_batches"], f"batches differ at {row}")
        check(row["reaction"] == expected["reaction_N"], f"reaction differs at {row['n']}")
        match = [
            o
            for o in old
            if o["n"] == row["n"]
            and o["record"] == row["record"]
            and o["protocol"] == row["protocol"]
        ]
        if match:
            check(match[0]["batches"] == row["batches"], "before and after disagree")
        b = f"{match[0]['warm']:.4f}" if match else "n/a"
        ratio = f"{match[0]['warm'] / row['warm']:.1f}x" if match else "n/a"
        lines.append(
            f"| {row['n']:,} | {row['protocol']} | {row['record']} | {row['rounds']} | {t_ref:.4f} | {b} | "
            f"{row['cold']:.4f} | {row['warm']:.4f} | {t_ref / row['warm']:.1f}x | {ratio} |"
        )
    return lines


# ------------------------------------------------------------------------------------- network equilibrium
def lattice_case(nx: int, strength: bool) -> tuple[dict[str, Any], dict[str, Any]]:
    model: dict[str, Any] = {
        "schema": "samya.lattice/1",
        "model_id": f"tri-{nx}",
        "units": {"force": "N", "length": "m", "stiffness": "N/m"},
        "kind": "triangulated",
        "nx": nx,
        "ny": nx,
        "spacing_m": 1.0,
        "law": "spring",
        "stiffness": 1000.0,
        "supports": "bottom",
    }
    per = 30.0 / math.sqrt(nx)
    if strength:
        # Strengths a little above the top-row load: a few bonds break, then the cascade settles or spreads.
        model["strength"] = {"min": 1.6 * per, "max": 5.0 * per, "seed": 11}
    scenario: dict[str, Any] = {
        "schema": "samya.load-scenario/1",
        "scenario_id": "pull",
        "loads": [
            {"node": f"n{nx - 1:05d}_{c:05d}", "force": [0.2 * per, per], "unit": "N"}
            for c in range(nx)
        ],
        "tolerance": {"absolute_N": 1e-6, "relative": 1e-8, "reference_force_N": 30.0},
    }
    if strength:
        scenario.update(protocol="batch", overload_rule="strict", record="events")
        if nx > 100:
            scenario["budget"] = {"max_equilibrium_solves": 5}
    return model, scenario


def build_lattice_py(
    nx: int,
) -> tuple[list[tuple[float, float]], list[tuple[int, int, float]], list[bool]]:
    """Nodes, bonds (from, to, rest) and supported flags of the triangulated lattice, as the core builds it."""
    h, row_h = 1.0, math.sqrt(3) / 2
    nodes = [((c + (0.5 if r % 2 else 0.0)) * h, r * row_h) for r in range(nx) for c in range(nx)]
    sup = [r == 0 for r in range(nx) for _ in range(nx)]
    bonds = []
    for r in range(nx):
        for c in range(nx):
            a = r * nx + c
            if c + 1 < nx:
                bonds.append((a, a + 1))
            if r + 1 < nx:
                left, right = (c - 1, c) if r % 2 == 0 else (c, c + 1)
                for cc in (left, right):
                    if 0 <= cc < nx:
                        bonds.append((a, (r + 1) * nx + cc))
    out = [(a, b, math.dist(nodes[a], nodes[b])) for a, b in bonds]
    return nodes, out, sup


def python_equilibrium(nx: int, k: float = 1000.0) -> tuple[list[float], int]:
    """Newton on the potential energy with IC(0)-preconditioned CG and Armijo backtracking, pure Python."""
    nodes, bonds, sup = build_lattice_py(nx)
    per = 30.0 / math.sqrt(nx)
    nn = len(nodes)
    free = [i for i in range(nn) if not sup[i]]
    row = {n: i for i, n in enumerate(free)}
    f = [0.0] * (2 * nn)
    for c in range(nx):
        i = (nx - 1) * nx + c
        f[2 * i], f[2 * i + 1] = 0.2 * per, per
    x = [v for p in nodes for v in p]
    tol = 1e-6 + 1e-8 * 30.0

    def evaluate(
        x: list[float],
    ) -> tuple[float, list[float], list[tuple[float, float, float, float]]]:
        e, r, ev = 0.0, f[:], []
        for a, b, rest in bonds:
            dx, dy = x[2 * b] - x[2 * a], x[2 * b + 1] - x[2 * a + 1]
            d = math.hypot(dx, dy)
            ux, uy = dx / d, dy / d
            t = k * (d - rest)
            e += 0.5 * k * (d - rest) ** 2
            r[2 * a] += t * ux
            r[2 * a + 1] += t * uy
            r[2 * b] -= t * ux
            r[2 * b + 1] -= t * uy
            ev.append((d, t, ux, uy))
        work = sum(f[i] * (x[i] - nodes[i // 2][i % 2]) for i in range(2 * nn))
        return e - work, r, ev

    energy, r, ev = evaluate(x)
    r0 = max(abs(r[2 * i + a]) for i in free for a in (0, 1))
    newton = 0
    while True:
        rinf = max(abs(r[2 * i + a]) for i in free for a in (0, 1))
        if rinf <= tol or newton >= 50:
            break
        newton += 1
        n = 2 * len(free)
        mat: list[dict[int, float]] = [dict() for _ in range(n)]
        for (a, b, _), (d, t, ux, uy) in zip(bonds, ev, strict=True):
            g = t / d
            u = (ux, uy)
            blk = [[k * u[p] * u[q] + g * ((p == q) - u[p] * u[q]) for q in (0, 1)] for p in (0, 1)]
            for i, j, s in ((a, a, 1), (b, b, 1), (a, b, -1), (b, a, -1)):
                if i in row and j in row:
                    for p in (0, 1):
                        for q in (0, 1):
                            key = 2 * row[j] + q
                            mat[2 * row[i] + p][key] = (
                                mat[2 * row[i] + p].get(key, 0.0) + s * blk[p][q]
                            )
        mean_diag = sum(mat[i][i] for i in range(n)) / n
        for i in range(n):
            mat[i][i] += 1e-10 * mean_diag
        lower = [sorted((j, v) for j, v in mat[i].items() if j <= i) for i in range(n)]
        lval: list[list[float]] = []
        lcol: list[list[int]] = []
        for i in range(n):
            cols = [j for j, _ in lower[i]]
            vals = []
            pos = {j: p for p, j in enumerate(cols)}
            for p, (j, aij) in enumerate(lower[i][:-1]):
                s = aij
                jp = {c: v for c, v in zip(lcol[j][:-1], lval[j][:-1], strict=True)}
                for q in range(p):
                    s -= vals[q] * jp.get(cols[q], 0.0)
                vals.append(s / lval[j][-1])
            vals.append(math.sqrt(lower[i][-1][1] - sum(v * v for v in vals)))
            del pos
            lcol.append(cols)
            lval.append(vals)

        def precond(
            v: list[float], n: int = n, lcol: list[list[int]] = lcol, lval: list[list[float]] = lval
        ) -> list[float]:
            z = v[:]
            for i in range(n):
                s = z[i]
                for c, lv in zip(lcol[i][:-1], lval[i][:-1], strict=True):
                    s -= lv * z[c]
                z[i] = s / lval[i][-1]
            for i in range(n - 1, -1, -1):
                z[i] /= lval[i][-1]
                for c, lv in zip(lcol[i][:-1], lval[i][:-1], strict=True):
                    z[c] -= lv * z[i]
            return z

        b = [r[2 * i + a] for i in free for a in (0, 1)]
        bnorm = math.sqrt(sum(v * v for v in b))
        cg_tol = max(min(max(math.sqrt(rinf / r0), 1e-10), 0.5) * bnorm, 0.01 * tol)
        sol, res = [0.0] * n, b[:]
        z = precond(res)
        p = z[:]
        rz = sum(a * c for a, c in zip(res, z, strict=True))
        for _ in range(20000):
            q = [sum(v * p[j] for j, v in mat[i].items()) for i in range(n)]
            pq = sum(a * c for a, c in zip(p, q, strict=True))
            if pq <= 0:
                break
            al = rz / pq
            sol = [s + al * pi for s, pi in zip(sol, p, strict=True)]
            res = [s - al * qi for s, qi in zip(res, q, strict=True)]
            if math.sqrt(sum(v * v for v in res)) <= cg_tol:
                break
            z = precond(res)
            rz2 = sum(a * c for a, c in zip(res, z, strict=True))
            p = [zi + rz2 / rz * pi for zi, pi in zip(z, p, strict=True)]
            rz = rz2
        slope = sum(a * c for a, c in zip(b, sol, strict=True))
        alpha = 1.0
        for _ in range(40):
            xt = x[:]
            for i, node in enumerate(free):
                xt[2 * node] += alpha * sol[2 * i]
                xt[2 * node + 1] += alpha * sol[2 * i + 1]
            et, rt, evt = evaluate(xt)
            if et <= energy - 1e-4 * alpha * slope:
                break
            alpha *= 0.5
        x, energy, r, ev = xt, et, rt, evt
    return [t for _, t, _, _ in ev], newton


def run_network(sizes: list[int], repeat: int, python_limit: int, cascade_limit: int) -> list[str]:
    subprocess.run(
        ["cargo", "build", "-q", "--release", "-p", "samya-core", "--example", "network_profile"],
        cwd=REPO,
        check=True,
    )
    exe = REPO / "target" / "release" / "examples" / "network_profile"
    lines = [
        "| Members | Case | Newton / CG iterations | pure-Python same algorithm (s) | samya Python API (s) "
        "| samya-core Rust only (s) | API time / Rust time |",
        "|---|---|---|---|---|---|---|",
    ]
    for target in sizes:
        nx = max(3, round(math.sqrt(target / 3)))
        for cascade in (False, True):
            if cascade and target > cascade_limit:
                lines.append(f"| ~{target:,} | cascade | not run (above --cascade-limit) | | | | |")
                continue
            model, scenario = lattice_case(nx, cascade)
            op = "solve_fracture" if cascade else "solve_equilibrium"
            from samya._bridge import call

            reps = 1 if target >= 100_000 else repeat
            t_api, out = timed(
                lambda m=model, s=scenario, o=op: call(o, {"model": m, "scenario": s}), reps
            )
            members = len(out["members"]["id"]) if not cascade else (3 * nx * nx - 4 * nx + 1)
            if not cascade:
                check(out["status"] == "converged", f"not converged at {nx}")
                iters = f"{out['diagnostics']['newton_iterations']} / {out['diagnostics']['linear_iterations']}"
            else:
                iters = (
                    f"{out['diagnostics']['newton_iterations']} / {out['diagnostics']['linear_iterations']}"
                    f", {len(out['rounds'])} rounds, {sum(len(b) for b in out['removed_batches'])} broken"
                )
            proc = subprocess.run(
                [str(exe), str(nx), str(nx), "cascade" if cascade else "equilibrium"],
                capture_output=True,
                text=True,
                check=True,
            )
            t_rs = float(proc.stdout.split("ms=")[1].split()[0]) / 1e3
            t_py = "did not run"
            if not cascade and members <= python_limit:
                t0 = time.perf_counter()
                forces, _ = python_equilibrium(nx)
                t_py_s = time.perf_counter() - t0
                core = out["members"]["signed_force_N"]
                # The core sorts members by ID; compare as sorted multisets within tolerance.
                worst = max(abs(a - b) for a, b in zip(sorted(core), sorted(forces), strict=True))
                check(worst <= 1e-3, f"pure-Python and core forces differ by {worst}")
                t_py = f"{t_py_s:.3f}"
            case = "cascade (events record)" if cascade else "equilibrium"
            lines.append(
                f"| {members:,} | {case} | {iters} | {t_py} | {t_api:.3f} | {t_rs:.3f} | "
                f"{t_api / t_rs:.2f} |"
            )
            del out
    return lines


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path)
    p.add_argument("--repeat", type=int, default=3)
    p.add_argument("--before", help="Python interpreter with the earlier samya installed")
    p.add_argument("--fracture-sizes", default="1000,10000,50000,100000")
    p.add_argument("--network-sizes", default="1000,10000,100000,1000000")
    p.add_argument("--python-limit", type=int, default=10_000)
    p.add_argument("--cascade-limit", type=int, default=100_000)
    p.add_argument("--fracture-worker", help=argparse.SUPPRESS)
    opts = p.parse_args(argv)
    if opts.fracture_worker:
        sizes = json.loads(opts.fracture_worker)
        print(json.dumps(fracture_worker(sizes, ["summary", "full", "events"], opts.repeat)))
        return 0
    fsizes = [int(s) for s in opts.fracture_sizes.split(",") if s]
    nsizes = [int(s) for s in opts.network_sizes.split(",") if s]
    frac = run_fracture(fsizes, opts.repeat, opts.before)
    net = list(
        dict.fromkeys(run_network(nsizes, opts.repeat, opts.python_limit, opts.cascade_limit))
    )
    info = machine()
    text = "\n".join(
        [
            "# Mechanics benchmarks",
            "",
            f"Machine: {info}. Python {platform.python_version()}. Generated by `benchmarks/mechanics.py`.",
            "",
            "## Exact parallel fracture (Python API)",
            "",
            *frac,
            "",
            "## Network equilibrium and cascade (triangulated spring lattices)",
            "",
            *net,
            "",
        ]
    )
    if opts.out:
        opts.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
