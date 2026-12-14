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

![The guide-mirror result without its result_sha256 field is written as canonical JSON, 993 bytes. Its SHA-256 is 5568ea7294032fd79accf37e1a71e45c00b40ac6f7f2e6f5233843997dd324bc, the result_sha256 it carries. model_sha256 and scenario_sha256 combine into input_sha256 82c8a001772b5c8adbd6ab747074fd2730cba1838ce27bdebca14e48e6e9eeda. Changing recovered from 15 to 16 makes samya.compare refuse the result with validation.result_digest_mismatch.](../assets/figures/seal.svg)

[`examples/check_seal.py`](../../examples/check_seal.py) checks a saved result with the standard library and
then with SAMYA; [learn 8](../learn/08-checking-a-seal.md) explains each step.

- `model_sha256` and `scenario_sha256` are SHA-256 of the canonical JSON of each input.
- `input_sha256` is the digest of `{"model": model_sha256, "scenario": scenario_sha256}`.
- `result_sha256` is the digest of the result without that field. `compare` refuses results whose seal does
  not verify (`validation.result_digest_mismatch`).
- A scenario may pin `model_sha256`; a different model is refused (`validation.model_digest_mismatch`).

Canonical JSON is UTF-8 text with object keys sorted by code point, no whitespace, every non-ASCII character
escaped as `\uXXXX` (surrogate pairs above U+FFFF), arrays in order, integers in plain decimal. For strings,
integers, booleans and null this is exactly Python's
`json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)`.

Floats (only results of the network solvers, the member report and the elastic experiment contain them) use
the shortest digits that round-trip, as Python's `repr` does, with two differences in spelling: a negative
exponent is not zero-padded (`1e-7`, where Python writes `1e-07`), and values whose exponent is -5 are written
in plain decimal (`0.000015`, where Python writes `1.5e-05`). Positive exponents keep the sign (`1e+16`). So a
seal can be checked without SAMYA with:

```python
import hashlib, json
from decimal import Decimal

def _float(x: float) -> str:
    r = repr(x)
    if "e" not in r:
        return r
    mantissa, exp = r.split("e")
    if int(exp) == -5:
        return format(Decimal(r), "f")
    return f"{mantissa}e{'+' if int(exp) > 0 else '-'}{abs(int(exp))}"

def canonical(v: object) -> str:
    if isinstance(v, float):
        return _float(v)
    if isinstance(v, dict):
        return "{" + ",".join(json.dumps(k) + ":" + canonical(v[k]) for k in sorted(v)) + "}"
    if isinstance(v, list):
        return "[" + ",".join(canonical(x) for x in v) + "]"
    return json.dumps(v, ensure_ascii=True)

def seal_ok(result: dict) -> bool:
    body = {k: x for k, x in result.items() if k != "result_sha256"}
    return hashlib.sha256(canonical(body).encode("ascii")).hexdigest() == result["result_sha256"]
```

`samya.digest(document)` computes the same digest in the core. Integers outside [-2^63, 2^64) cannot be digested
(the core would read them as floats); write such values as decimal strings.

## Threads

Data-parallel steps (the batch capacity pass, parallel canonical writing of long arrays, the network solver's
reductions, rendering exact fracture rounds) run in one dedicated worker pool, not in rayon's global pool:

- `SAMYA_THREADS=<n>` (a positive integer) sets its size; `SAMYA_THREADS=1` makes every solve serial.
- Unset, the pool has `min(available cores, 8)` threads.

The variable is read once, when the pool is first used (the first solve in a process). Results never depend on
the pool size: every parallel reduction is ordered. The cap of 8 is measured: see `benchmarks/README.md`.

## Adding a solver

New solvers are new modules under `samya-core` plus a new arm in `api.rs`; the envelope, digests, schemas and
error codes are shared. An iterative equilibrium backend implements `EquilibriumBackend` in `mechanics/`.
