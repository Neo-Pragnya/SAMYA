# Benchmark results

Measured by `benchmarks/bench.py` (best of 3 runs, seconds). Outputs of every implementation were checked equal before timing was reported. Speed-up is reference time divided by SAMYA time (Python API / Rust only); below 1.00x means SAMYA was slower.

- machine: Darwin 27.2.0 arm64, Apple M3 Ultra, 32 logical CPUs
- python: 3.12.11
- rustc: rustc 1.100.0 (0ef1bc386 2026-11-09)
- samya: 0.1.0

| Case | Size | python-reference (s) | samya Python API (s) | samya-core Rust only (s) | speed-up (API / Rust) |
|---|---|---:|---:|---:|---:|
| fracture, parallel members (batch) | 1,000 members, 5 rounds, equilibrium | 0.0032 | 0.0029 | 0.0030 | 1.12x / 1.09x |
| fracture, parallel members (batch) | 10,000 members, 9 rounds, equilibrium | 0.0582 | 0.0351 | 0.0334 | 1.66x / 1.74x |
| fracture, parallel members (batch) | 50,000 members, 8 rounds, equilibrium | 0.2627 | 0.1888 | 0.1756 | 1.39x / 1.50x |
| fracture, full round record | 10,000 members, 9 rounds | 0.0580 | 0.5717 | 0.1858 | 0.10x / 0.31x |
| fracture, full round record | 50,000 members, 8 rounds | 0.2644 | 2.9518 | 0.8561 | 0.09x / 0.31x |
| capacity, single-route allocations | 10,000 independent problems | 0.0029 | 0.2145 | 0.1723 | 0.01x / 0.02x |
| capacity, single-route allocations | 100,000 independent problems | 0.0307 | 2.1257 | 1.7456 | 0.01x / 0.02x |
