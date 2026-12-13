# Exact fracture performance

The exact parallel-member engine returns the same bytes and digests as the reference engine; only the way it gets there
changed. Measurements are in `benchmarks/mechanics-results.md`.

## Where the time went

Profiling a 5·10^4-member request showed the solve itself was a minority: parsing the model, rescanning every
member every round with big-rational arithmetic, building a `serde_json::Value` for the full record, writing it
as canonical JSON and hashing it (software SHA-256), then crossing into Python and building one dataclass per
member per round.

## What changed

- **Scaled machine integers.** Stiffnesses and strengths are brought to common denominators once, so every
  comparison is an integer product (`K_i·P > S_i·Q`). Arithmetic runs in checked `i128`; on any overflow the
  whole solve reruns with big integers, so results never depend on which path ran.
- **Threshold order.** Members are sorted once by strength/stiffness. The batch protocol moves a pointer along
  that order; the sequential protocol keeps a tournament tree whose nodes know the load at which their winner
  changes, so each round costs `O(log N)` instead of `O(N)`.
- **Records rendered once.** Each round is written straight to canonical JSON bytes in parallel, rationals are
  formatted once, and the digest is computed in one pass (with the CPU's SHA-256 instructions on arm64).
- **Lazy rounds in Python.** The core returns rounds as separate canonical texts; `FractureResult.rounds`
  decodes a round only when it is read, and the model's wire form is cached on the (immutable) model.
- **`record: "events"`.** Summary and full records list every active member every round, which is `O(N·R)` by
  format (a sequential cascade over 10^4 members is about 300 MB in summary form). The events record keeps only
  the removed members and an `overloaded_count` per round.

## What did not change

Result documents, digests, golden vectors F01–F06, error codes and the reference tests are unchanged. A
property test compares the fast engine with the reference engine byte for byte on random models across both
protocols, both control modes, both overload rules and all record modes.

## Known limits

The Python API pays for JSON text across the boundary and for building Python objects. At 5·10^4 members in
summary mode it measured 10.9 times faster than the pure-Python oracle (`benchmarks/mechanics-results.md`),
which meets the ten-times target only narrowly; at 10^3 members the ratio is about 1.5.
