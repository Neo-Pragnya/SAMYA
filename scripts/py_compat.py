"""SAMYA on the oldest Python it claims to support (``requires-python``).

Run with that interpreter (``make py-compat``, ``make py-compat-wheel``). Without arguments it compiles every
module of the source tree, which catches syntax a newer Python accepts and an older one refuses. With ``--wheel``
it checks the installed package instead: it must come from site-packages (not the source tree), every module
imports, the command starts, and the 30/50/35 and 9.6 N reference cases give their known answers.
"""

from __future__ import annotations

import importlib
import json
import pathlib
import pkgutil
import shutil
import subprocess
import sys

SOURCE = pathlib.Path(__file__).resolve().parent.parent / "python"


def compile_sources() -> list[str]:
    bad = []
    files = sorted(SOURCE.rglob("*.py"))
    for path in files:
        try:
            compile(path.read_text(encoding="utf-8"), str(path), "exec", dont_inherit=True)
        except SyntaxError as e:
            bad.append(f"{path.relative_to(SOURCE)}:{e.lineno}: {e.msg}")
    print(f"compiled {len(files)} modules with Python {sys.version.split()[0]}")
    return bad


def check_wheel() -> list[str]:
    import samya

    if pathlib.Path(samya.__file__).resolve().is_relative_to(SOURCE.resolve()):
        return ["samya was imported from the source tree, not from the installed wheel"]
    bad = []
    names = [
        m.name
        for m in pkgutil.walk_packages(samya.__path__, "samya.")
        if not m.name.endswith("__main__")
    ]
    for name in names:
        try:
            importlib.import_module(name)
        except Exception as e:  # every failure is reported
            bad.append(f"import {name}: {type(e).__name__}: {e}")
    capacity = samya.run_conformance(
        "capacity",
        {
            "demand": 30,
            "capacity": 50,
            "used": 35,
            "eligible": True,
            "unit": "reads/min",
            "shared_headroom": 6,
        },
    )
    if capacity != {"status": "partial", "recovered": 6, "unmet": 24}:
        bad.append(f"capacity smoke: {capacity}")
    members = [{"id": i, "k": 10, "limit": s} for i, s in zip("ABC", (3, 5, 8), strict=True)]
    fracture = samya.run_conformance(
        "fracture", {"control": "force_N", "value": "9.6", "members": members}
    )
    if fracture != {"state": "equilibrium", "removed_batches": [["A"]], "reaction_N": "48/5"}:
        bad.append(f"fracture smoke: {fracture}")
    exe = shutil.which("samya")
    if not exe:
        return [*bad, "the samya command is not on PATH"]
    for args in (["--version"], ["--help"], ["capacity", "--help"]):
        r = subprocess.run([exe, *args], capture_output=True, text=True, timeout=60, check=False)
        if r.returncode != 0:
            bad.append(f"samya {' '.join(args)}: exit {r.returncode}")
    r = subprocess.run(
        [exe, "conformance-adapter"],
        input=json.dumps(
            {
                "operation": "fracture",
                "input": {"control": "extension_m", "value": "0.35", "members": members},
            }
        ),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if r.returncode != 0 or json.loads(r.stdout)["reaction_N"] != "7":
        bad.append(f"samya conformance-adapter: exit {r.returncode}: {r.stdout.strip()}")
    print(
        f"samya {samya.__version__} on Python {sys.version.split()[0]}: {len(names)} modules imported, "
        "reference cases and 4 commands run"
    )
    return bad


def main() -> int:
    bad = check_wheel() if "--wheel" in sys.argv[1:] else compile_sources()
    for line in bad:
        print(f"FAIL {line}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
