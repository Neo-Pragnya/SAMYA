"""Run SAMYA's vendored capacity and fracture vectors through an adapter, exactly as the specification runner
does: one fresh process per vector with this interpreter, stdin request, stdout JSON, and a comparison of both
values and JSON types (``true`` is not ``1``).

    python conformance/run.py [--suite capacity|fracture|all] [--adapter conformance/adapter.py]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent


def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate JSON key: {key}")
        out[key] = value
    return out


def run_adapter(adapter: Path, operation: str, data: Any) -> Any:
    request = {"operation": operation, "input": data}
    proc = subprocess.run(
        [sys.executable, str(adapter)],
        input=json.dumps(request),
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if proc.returncode:
        raise RuntimeError(f"adapter exited {proc.returncode}: {proc.stderr[:300]}")
    return json.loads(proc.stdout, object_pairs_hook=unique_object)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--suite", choices=["all", "capacity", "fracture"], default="all")
    p.add_argument("--adapter", type=Path, default=HERE / "adapter.py")
    opts = p.parse_args(argv)
    doc = json.loads((HERE / "vectors.json").read_text(encoding="utf-8"))
    selected = [v for v in doc["vectors"] if opts.suite in ("all", v["operation"])]
    failures = []
    for v in selected:
        actual = run_adapter(opts.adapter.resolve(), v["operation"], v["input"])
        if json.dumps(actual, sort_keys=True) != json.dumps(v["expected"], sort_keys=True):
            failures.append(f"{v['id']}: expected {v['expected']!r}, got {actual!r}")
    summary = {
        "suite": opts.suite,
        "vectors": len(selected),
        "passing_vectors": len(selected) - len(failures),
        "failures": failures,
    }
    print(json.dumps(summary, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
