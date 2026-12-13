# ADR 0001: Rust core from the first release

Status: accepted (0.1.0)

## Context

SAMYA's solvers must give the same answer on every platform and every run, because results are sealed with a
SHA-256 digest and compared later. Fracture cascades compare forces with strengths at the exact boundary
(`T = T_max`), so floating-point rounding can change which members fail. An iterative equilibrium backend
for larger networks was planned from the start (ADR 0002), and there speed matters.

## Decision

- All numerical work and all validation live in one Rust crate, `samya-core` (`#![forbid(unsafe_code)]`,
  no Python dependency). The Python package `samya` is a thin typed layer over a PyO3 extension
  (`samya._native`, abi3 for Python 3.11 and later).
- The boundary is JSON text: `execute(operation, request_json)` returns an envelope
  `{"ok": true, "result": …}` or `{"ok": false, "error": {code, message, path, details}}`. The same function
  serves the Python package, the command line and the conformance adapter, so there is one code path.
- Exact quantities are rationals (`num-rational::BigRational`) parsed from integers or decimal/fraction text;
  JSON floats are refused in exact fields.
- The fracture engine is generic over an `EquilibriumBackend` trait. 0.1 ships `ExactParallel`; an iterative
  backend can be added later without changing the result schema (the diagnostics block already has
  `backend`, `backend_iterations` and `last_residual_N`).

## Consequences

- Wheels must be built per platform (manylinux2014 x86_64 and aarch64, macOS arm64 and x86_64, Windows
  x86_64). The sdist needs a Rust toolchain.
- Exact arithmetic costs time. Measured in `benchmarks/results.md`: with the summary record, fracture is
  1.1 to 1.7 times faster than the Python reference; with a full round-by-round record it is 3 to 11 times
  slower (it writes every member's force in every round as exact text); capacity is about 57 to 74 times slower
  per problem (about 17 µs against 0.3 µs) because each call validates, seals four digests and builds a full
  result.
- Python-side code stays small and typed; behaviour is tested once in Rust and again through Python,
  conformance vectors and Gherkin acceptance on the built wheel.
