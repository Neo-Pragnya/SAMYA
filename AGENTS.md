# Working in SAMYA

Instructions for coding assistants and contributors. Read these before changing code.

## Boundaries (non-negotiable)

- **SAMYA owns mathematical models, numerical validation, solvers and reproducible scenario results.** Nothing
  else. It never reads telemetry transports, talks to a network, holds credentials, enforces policy, decides a
  release, or changes a live system.
- **All domain logic is in Rust** (`crates/samya-core`). The Python package holds typed dataclasses, conversion,
  CLI argument parsing and docs. If a function computes a domain answer, it belongs in the core crate.
- **The boundary is JSON text.** `samya._native.execute(operation, request_json)` returns an envelope; Python turns
  errors into typed exceptions with stable codes.
- **Unknown, zero, failed and unsupported stay distinguishable** in every type that crosses the boundary.
- **A valid problem with a bad outcome is a status, not an exception.** Invalid input is a `ValidationError`.
- **Determinism**: sorted stable IDs, no hash-map iteration in outputs, no wall-clock time in results.
- SAMYA accepts an eligibility mask from its caller; it never decides eligibility. It imports no contract or
  orchestration package, and the wheel has no runtime Python dependency.

## Work discipline

- Trace each change to a packet and acceptance ID from the specification. Failing test first, through the public
  entry point.
- Where two specification rules conflict, keep the fixture behaviour and record both rules and the smallest
  diverging input in `docs/open-questions.md`.
- Say *executed fixture*, *simulated*, *proposed* or *observed* accurately. No performance claim without a committed
  benchmark.

## Commands

```bash
make install            # uv sync --all-extras (builds the extension)
make verify             # every gate, Rust and Python, plus the wheel on Python 3.11
make acceptance-wheel   # the built wheel in clean venvs: conformance suites + capability scenarios
make bench              # benchmarks/results.md
make dist-linux         # manylinux2014 wheels through zig
```

`acceptance/harness.py`, `scripts/scan_dist.py` and `scripts/prepush_scan.py` are byte-identical copies from Ananke
Plexus. Change them there.
