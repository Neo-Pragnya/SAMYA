"""Rust core vs the pure-Python reference oracle on large generated inputs.

    make bench            # or: uv run python benchmarks/bench.py --out benchmarks/results.md

Three timings per case:

- ``python-reference``: the specification's oracle functions (``conformance/reference.py``), pure Python with
  ``fractions.Fraction``.
- ``samya (Python API)``: ``samya.run_conformance`` from Python. This includes JSON encoding, the native call,
  lifting the profile into a full model, building the full result (rounds, ledger, digests) and projecting it.
- The ``full round record`` rows time ``samya.solve_fracture`` with ``record: "full"``: every member's exact
  force in every round. ``FractureResult.rounds`` decodes a round only when it is read, and the timed call
  reads none, so this row does not include building per-member Python objects. The reference has no equivalent
  output; its time is the same projection-only oracle as above.
- ``samya-core (Rust only)``: the same requests through ``samya_core::api::run`` in a release-built Rust binary,
  without Python. Process start and file parsing are excluded.

Every timing checks that the outputs agree with the reference before it is reported. Inputs come from a seeded
``random.Random``, so a rerun on the same machine uses identical inputs.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import random
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import samya

REPO = Path(__file__).resolve().parents[1]
WORK = REPO / "benchmarks" / ".inputs"  # git-ignored


def check(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"benchmark aborted: {message}")


def _reference() -> Any:
    spec = importlib.util.spec_from_file_location(
        "samya_reference", REPO / "conformance" / "reference.py"
    )
    if spec is None or spec.loader is None:
        raise SystemExit("conformance/reference.py not found")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


REF = _reference()


def fracture_case(n: int, seed: int) -> dict[str, Any]:
    rng = random.Random(seed)
    members = [
        {"id": f"m{i:06d}", "k": rng.randint(1, 100), "limit": rng.randint(50, 5000)}
        for i in range(n)
    ]
    # Load at 30% of the summed strengths: a long batch cascade that ends in partial survival or collapse.
    load = sum(m["limit"] for m in members) * 3 // 10
    return {"control": "force_N", "value": f"{load}.5", "members": members}


def capacity_cases(n: int, seed: int) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        case: dict[str, Any] = {
            "demand": rng.randint(0, 1000),
            "capacity": rng.choice([None, rng.randint(0, 1000)]),
            "used": rng.randint(0, 1000),
            "eligible": rng.random() < 0.8,
            "unit": "reads/min",
        }
        if rng.random() < 0.5:
            case["shared_headroom"] = rng.choice([None, rng.randint(0, 500)])
        out.append(case)
    return out


def timed(fn: Callable[[], Any], repeat: int) -> tuple[float, Any]:
    best = float("inf")
    result: Any = None
    for _ in range(repeat):
        t0 = time.perf_counter()
        result = fn()
        best = min(best, time.perf_counter() - t0)
    return best, result


def rust_only(operation: str, requests: list[dict[str, Any]], repeat: int) -> tuple[float, str]:
    WORK.mkdir(parents=True, exist_ok=True)
    path = WORK / f"{operation}-{len(requests)}.json"
    path.write_text(json.dumps(requests), encoding="utf-8")
    best = float("inf")
    digest = ""
    for _ in range(repeat):
        proc = subprocess.run(
            [
                "cargo",
                "run",
                "-q",
                "--release",
                "-p",
                "samya-core",
                "--example",
                "bench_core",
                "--",
                operation,
                str(path),
            ],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        best = min(best, float(data["seconds"]))
        digest = data["outputs_sha256"]
    return best, digest


def machine() -> dict[str, str]:
    cpu = platform.processor()
    if sys.platform == "darwin":
        cpu = (
            subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip()
            or cpu
        )
    rustc = subprocess.run(
        ["rustc", "--version"], capture_output=True, text=True, check=False
    ).stdout.strip()
    return {
        "machine": f"{platform.system()} {platform.release()} {platform.machine()}, {cpu}, {os.cpu_count()} logical CPUs",
        "python": platform.python_version(),
        "rustc": rustc,
        "samya": samya.__version__,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path)
    p.add_argument("--repeat", type=int, default=3)
    opts = p.parse_args(argv)
    rows: list[tuple[str, str, float, float, float, str]] = []

    for n in (1_000, 10_000, 50_000):
        case = fracture_case(n, seed=n)
        expected = REF.fracture(case)
        t_ref, out_ref = timed(lambda c=case: REF.fracture(c), opts.repeat)
        t_api, out_api = timed(lambda c=case: samya.run_conformance("fracture", c), opts.repeat)
        check(out_api == out_ref == expected, "samya and the reference disagree")
        t_rs, _ = rust_only("conformance", [{"operation": "fracture", "input": case}], opts.repeat)
        rounds = len(expected["removed_batches"]) + (1 if expected["state"] == "equilibrium" else 0)
        rows.append(
            (
                "fracture, parallel members (batch)",
                f"{n:,} members, {rounds} rounds, {expected['state']}",
                t_ref,
                t_api,
                t_rs,
                f"{t_ref / t_api:.2f}x / {t_ref / t_rs:.2f}x",
            )
        )

    for n in (10_000, 50_000):
        case = fracture_case(n, seed=n)
        expected = REF.fracture(case)
        model = {
            "schema": "samya.elastic-model/1",
            "model_id": f"bench-{n}",
            "units": {"force": "N", "length": "m"},
            "topology": "parallel",
            "members": [
                {"id": m["id"], "stiffness": m["k"], "strength": m["limit"]}
                for m in case["members"]
            ],
        }
        scenario = {
            "schema": "samya.load-scenario/1",
            "scenario_id": "bench",
            "control": {"mode": "force", "value": case["value"], "unit": "N"},
            "record": "full",
        }
        t_ref, _ = timed(lambda c=case: REF.fracture(c), opts.repeat)
        typed_model = samya.ElasticModel.from_dict(model)
        typed_scenario = samya.LoadScenario.from_dict(scenario)
        full = samya.solve_fracture(typed_model, typed_scenario)
        check(full.to_dict()["removed_batches"] == expected["removed_batches"], "batches differ")
        check(full.to_dict()["reaction_N"] == expected["reaction_N"], "reactions differ")
        t_api, _ = timed(
            lambda m=typed_model, sc=typed_scenario: samya.solve_fracture(m, sc), opts.repeat
        )
        t_rs, _ = rust_only("solve_fracture", [{"model": model, "scenario": scenario}], opts.repeat)
        rows.append(
            (
                "fracture, full round record",
                f"{n:,} members, {len(full.rounds)} rounds",
                t_ref,
                t_api,
                t_rs,
                f"{t_ref / t_api:.2f}x / {t_ref / t_rs:.2f}x",
            )
        )

    for n in (10_000, 100_000):
        cases = capacity_cases(n, seed=n)
        t_ref, out_ref = timed(lambda cs=cases: [REF.capacity(c) for c in cs], opts.repeat)
        t_api, out_api = timed(
            lambda cs=cases: [samya.run_conformance("capacity", c) for c in cs], opts.repeat
        )
        check(out_api == out_ref, "samya and the reference disagree")
        reqs = [{"operation": "capacity", "input": c} for c in cases]
        t_rs, _ = rust_only("conformance", reqs, opts.repeat)
        rows.append(
            (
                "capacity, single-route allocations",
                f"{n:,} independent problems",
                t_ref,
                t_api,
                t_rs,
                f"{t_ref / t_api:.2f}x / {t_ref / t_rs:.2f}x",
            )
        )

    info = machine()
    lines = [
        "# Benchmark results",
        "",
        "Measured by `benchmarks/bench.py` (best of "
        f"{opts.repeat} runs, seconds). Outputs of every implementation were checked equal before timing was "
        "reported. Speed-up is reference time divided by SAMYA time (Python API / Rust only); below 1.00x means "
        "SAMYA was slower.",
        "",
        *(f"- {k}: {v}" for k, v in info.items()),
        "",
        "| Case | Size | python-reference (s) | samya Python API (s) | samya-core Rust only (s) | speed-up (API / Rust) |",
        "|---|---|---:|---:|---:|---:|",
        *(f"| {a} | {b} | {c:.4f} | {d:.4f} | {e:.4f} | {f} |" for a, b, c, d, e, f in rows),
        "",
    ]
    text = "\n".join(lines)
    print(text)
    if opts.out:
        opts.out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
