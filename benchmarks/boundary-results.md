# Geometry and logistics: boundary cost

Measured by `benchmarks/boundary_bench.py` (best of 3). Evidence label: executed benchmark on the machine below. Every SAMYA answer was checked equal to the pure-Python reference before its time was reported. Times are seconds; the figure in brackets is the reference time divided by the row's time (below 1.00x means slower than pure Python). The pure-Python reference returns only counts and merge distances; SAMYA returns a sealed result with input, topology and result digests and the full filtration (one level per distinct distance).

- Machine: macOS-27.2.1-arm64-arm-64bit, arm64; Python 3.12.11; samya 0.1.0
- Before: the release wheel of commit 92b0895 (the tree before the column entry point and parser changes), same machine and script

## Component counts (10 thresholds, partitions off)

| Graph | Python reference | before: document path | after: document path | after: columns (int64 arrays) | after: columns (lists) |
|---|---:|---:|---:|---:|---:|
| 1,000 vertices, 2,000 edges | 0.0007 | 0.0049 (0.14x) | 0.0036 (0.19x) | 0.0020 (0.34x) | 0.0023 (0.31x) |
| 10,000 vertices, 20,000 edges | 0.0072 | 0.0371 (0.19x) | 0.0249 (0.29x) | 0.0112 (0.64x) | 0.0120 (0.60x) |
| 100,000 vertices, 200,000 edges | 0.1230 | 0.2662 (0.46x) | 0.1652 (0.74x) | 0.0348 (3.53x) | 0.0390 (3.15x) |
| 1,000,000 vertices, 2,000,000 edges | 2.0266 | 3.5691 (0.57x) | 1.7621 (1.15x) | 0.3072 (6.60x) | 0.3598 (5.63x) |

## Time-expanded min-cost flow

| Network | Python reference | before | after |
|---|---:|---:|---:|
| 100 arcs | 0.0042 | 0.0016 (2.64x) | 0.0014 (3.03x) |
| 1,000 arcs | 0.0339 | 0.0128 (2.65x) | 0.0111 (3.07x) |
| 10,000 arcs | 0.1254 | 0.0893 (1.41x) | 0.0766 (1.64x) |
| 50,000 arcs | 0.4254 | 0.4461 (0.95x) | 0.3927 (1.08x) |
