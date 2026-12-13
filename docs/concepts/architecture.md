# Architecture

```
python/samya/        typed dataclasses, enums, errors, CLI          (Python 3.11+, no runtime dependencies)
   │  json text
   ▼
samya._native        PyO3 extension: execute(op, json) -> json      (crates/samya-python, releases the GIL)
   │
   ▼
samya-core           pure Rust library                               (crates/samya-core)
   api.rs            operation dispatch and the result/error envelope
   json.rs           strict parsing (duplicate keys refused), field helpers
   schema.rs         samya.<kind>/<major> tags; the major is checked first
   exact.rs          exact rationals from integers, decimal and fraction text
   canonical.rs      canonical JSON (sorted keys, compact, ASCII) and SHA-256 seals
   capacity.rs       SAM-CAPACITY
   mechanics/        member laws and units; member.rs (SAM-MEMBER); fracture.rs (SAM-CASCADE, SAM-FRACTURE)
   compare.rs        result comparison after seal verification
   profile.rs        conformance projections used by the specification runner
```

## Operations

| Operation | Input | Output schema |
|---|---|---|
| `allocate_capacity` | `{model, scenario}` | `samya.allocation-result/1` |
| `solve_fracture` | `{model, scenario}` | `samya.fracture-result/1` |
| `evaluate_members` | `{model, scenario}` | `samya.member-report/1` |
| `compare` | `{baseline, candidate}` | `samya.comparison/1` |
| `digest` | any JSON document | `{"sha256": …}` |
| `conformance` | `{operation, input}` | the specification's projection |

## Digests

- `model_sha256` and `scenario_sha256` are SHA-256 of the canonical JSON of each input.
- `input_sha256` is the digest of `{"model": model_sha256, "scenario": scenario_sha256}`.
- `result_sha256` is the digest of the result without that field. `compare` refuses results whose seal does
  not verify (`validation.result_digest_mismatch`).
- A scenario may pin `model_sha256`; a different model is refused (`validation.model_digest_mismatch`).

Canonical JSON matches Python's `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)`, so
digests can be checked without SAMYA.

## Threads

Data-parallel steps (the batch capacity pass, parallel canonical writing of long arrays, the network solver's
reductions, rendering exact fracture rounds) run in one dedicated worker pool, not in rayon's global pool:

- `SAMYA_THREADS=<n>` (a positive integer) sets its size; `SAMYA_THREADS=1` makes every solve serial.
- Unset, the pool has `min(available cores, 8)` threads.

The variable is read once, when the pool is first used (the first solve in a process). Results never depend on
the pool size: every parallel reduction is ordered. The cap of 8 is measured: see `benchmarks/README.md`.

## Where Stage B fits

New solvers are new modules under `samya-core` plus a new arm in `api.rs`; the envelope, digests, schemas and
error codes are shared. An iterative equilibrium backend implements `EquilibriumBackend` in `mechanics/`.
