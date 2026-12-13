# Benchmark results

Measured by `benchmarks/bench.py` (best of 3 runs, seconds). Outputs of every implementation were checked equal before timing was reported. Speed-up is reference time divided by SAMYA time (Python API / Rust only); below 1.00x means SAMYA was slower.

- machine: Darwin 27.2.0 arm64, Apple M3 Ultra, 32 logical CPUs
- python: 3.12.11
- rustc: rustc 1.100.0 (0ef1bc386 2026-11-09)
- samya: 0.1.0

| Case | Size | python-reference (s) | samya Python API (s) | samya-core Rust only (s) | speed-up (API / Rust) |
|---|---|---:|---:|---:|---:|
| fracture, parallel members (batch) | 1,000 members, 5 rounds, equilibrium | 0.0033 | 0.0016 | 0.0038 | 1.98x / 0.87x |
| fracture, parallel members (batch) | 10,000 members, 9 rounds, equilibrium | 0.0563 | 0.0164 | 0.0171 | 3.43x / 3.30x |
| fracture, parallel members (batch) | 50,000 members, 8 rounds, equilibrium | 0.2539 | 0.0861 | 0.0771 | 2.95x / 3.29x |
| fracture, full round record | 10,000 members, 9 rounds | 0.0552 | 0.0088 | 0.0328 | 6.27x / 1.68x |
| fracture, full round record | 50,000 members, 8 rounds | 0.2526 | 0.0424 | 0.1445 | 5.95x / 1.75x |
| capacity, single-route allocations | 10,000 independent problems | 0.0031 | 0.2482 | 0.1009 | 0.01x / 0.03x |
| capacity, single-route allocations | 100,000 independent problems | 0.0301 | 3.0630 | 1.0247 | 0.01x / 0.03x |
