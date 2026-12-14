# ADR 0001: Rust core from the first release

Status: accepted (0.1.0)

**In plain words.** Every calculation and every input check in SAMYA is written once, in Rust, and the Python
package is a thin, typed wrapper around it. Python, the command line and the conformance tests all send the
same JSON text to the same Rust function, so there is one way to get an answer. Fracture uses exact fractions,
because rounding could change which member breaks; that costs speed. The Rust core wins it back on large
fracture problems, but one small capacity problem per call is slower than plain Python, as the measurements
below say. The price is building a wheel for each
platform.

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
- Exact arithmetic costs time. Measured in `benchmarks/results.md` against the specification's Python
  reference: through `run_conformance`, fracture is 1.98 to 3.43 times faster (10^3 to 5·10^4 members); with a
  full round-by-round record the typed API call is 5.95 to 6.27 times faster, because it leaves the round
  records undecoded until they are read (the Rust core alone is 1.68 to 1.75 times faster); capacity is about
  80 to 100 times slower per problem (about 25 to 31 µs against 0.3 µs) because each call validates, seals two
  digests and builds a full result. `allocate_capacity_many` is the answer for many problems.
- Python-side code stays small and typed; behaviour is tested once in Rust and again through Python,
  conformance vectors and Gherkin acceptance on the built wheel.
