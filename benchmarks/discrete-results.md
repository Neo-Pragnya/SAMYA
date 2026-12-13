# Discrete Stage B benchmark results

Measured by `benchmarks/discrete_bench.py` (best of 3 runs; one run for the per-problem loops at 10^6). Outputs were checked equal to the pure-Python implementation before each time was reported; for the capacity rows the check covers every row's status, recovered and unmet, and a sample of 1,000 sealed rows is checked byte-identical to the single call. Evidence label: executed benchmark on the machine below. Times are wall-clock and vary by a few percent between runs.

- machine: Darwin 27.2.0 arm64, Apple M3 Ultra, 32 logical CPUs
- python: 3.12.11
- rustc: rustc 1.100.0 (0ef1bc386 2026-11-09)
- samya: 0.1.0
- after: this tree at 342f5e8 plus the distance-graph parsing change committed in 481dfb7 (release wheel; installed samya: /Users/abhikanap/Documents/Repositories/SAMYA-Dhrithi-workbench/scratch/samya-discrete/after-venv/lib/python3.12/site-packages/samya)
- before: Stage A wheel in /Users/abhikanap/Documents/Repositories/SAMYA-Dhrithi-workbench/scratch/samya-discrete/stage-a-venv/bin/python

## Mandate target

- Batch from Python lists, unsealed: 4.25x the Python loop per problem at 10^5. Target 10x: **MISSED**.
- Batch from packed arrays, unsealed: 10.67x the Python loop per problem at 10^5. Target 10x: met.
- Batch from Python lists, sealed: 0.25x the Python loop per problem at 10^5. Target 10x: **MISSED**.
- Batch from packed arrays, sealed: 0.25x the Python loop per problem at 10^5. Target 10x: **MISSED**.

## Capacity: single call and batch, per problem

Microseconds per problem. Speed-up is the reference loop's time divided by the row's time (below 1.00x means slower than pure Python). Gain is before divided by after for the same call. The reference loop returns three fields per problem; the single call returns a full sealed result (every assumption, constraint and digest); the unsealed batch returns three columns; the sealed batch also returns every row's sealed result as canonical JSON.

| Problems | Implementation | µs / problem | vs Python loop | gain |
|---|---|---:|---:|---:|
| 10,000 | python reference loop | 0.310 | 1.00x | — |
| 10,000 | run_conformance loop: before (Stage A) | 22.407 | 0.01x | — |
| 10,000 | run_conformance loop: after | 16.113 | 0.02x | 1.39x |
| 10,000 | allocate_capacity loop: before (Stage A) | 68.638 | 0.00x | — |
| 10,000 | allocate_capacity loop: after | 33.633 | 0.01x | 2.04x |
| 10,000 | allocate_capacity_many, lists, unsealed | 0.140 | 2.21x | new |
| 10,000 | allocate_capacity_many, packed, unsealed | 0.045 | 6.83x | new |
| 10,000 | allocate_capacity_many, lists, sealed | 1.985 | 0.16x | new |
| 10,000 | allocate_capacity_many, packed, sealed | 3.196 | 0.10x | new |
| 100,000 | python reference loop | 0.417 | 1.00x | — |
| 100,000 | run_conformance loop: before (Stage A) | 22.826 | 0.02x | — |
| 100,000 | run_conformance loop: after | 18.374 | 0.02x | 1.24x |
| 100,000 | allocate_capacity loop: before (Stage A) | 72.620 | 0.01x | — |
| 100,000 | allocate_capacity loop: after | 37.940 | 0.01x | 1.91x |
| 100,000 | allocate_capacity_many, lists, unsealed | 0.098 | 4.25x | new |
| 100,000 | allocate_capacity_many, packed, unsealed | 0.039 | 10.67x | new |
| 100,000 | allocate_capacity_many, lists, sealed | 1.642 | 0.25x | new |
| 100,000 | allocate_capacity_many, packed, sealed | 1.677 | 0.25x | new |
| 1,000,000 | python reference loop | 0.314 | 1.00x | — |
| 1,000,000 | run_conformance loop: before (Stage A) | 44.962 | 0.01x | — |
| 1,000,000 | run_conformance loop: after | 17.476 | 0.02x | 2.57x |
| 1,000,000 | allocate_capacity loop: before (Stage A) | — | — | — |
| 1,000,000 | allocate_capacity loop: after | — | — | — |
| 1,000,000 | allocate_capacity_many, lists, unsealed | 0.078 | 4.04x | new |
| 1,000,000 | allocate_capacity_many, packed, unsealed | 0.006 | 56.26x | new |
| 1,000,000 | allocate_capacity_many, lists, sealed | 1.632 | 0.19x | new |
| 1,000,000 | allocate_capacity_many, packed, sealed | 1.181 | 0.27x | new |

## Multi-route allocation (exact branch and bound)

Same algorithm in both: depth-first, largest value first, per-resource fractional relaxation bound and greedy cost bound. Allocations, cost, node counts and exhaustion were checked equal. The last rows run both implementations to the same fixed node budget (the incumbent at exhaustion was checked equal too), which measures time per search node on instances the exact search cannot finish. The SAMYA time includes building the typed result in Python (one call).

| Instance | outcome | search nodes | pure Python (s) | samya (s) | speed-up |
|---|---|---:|---:|---:|---:|
| 4 routes, 2 shared resources | exact optimum 31 | 241 | 0.0003 | 0.0001 | 3.3x |
| 6 routes, 3 shared resources | exact optimum 44 | 653 | 0.0012 | 0.0004 | 3.2x |
| 8 routes, 4 shared resources | exact optimum 75 | 2,716 | 0.0067 | 0.0010 | 6.5x |
| 10 routes, 5 shared resources | exact optimum 124 | 245,063 | 1.1218 | 0.0193 | 58.2x |
| 16 routes, 8 shared resources | budget 100,000 exhausted: resource_limited, best 155 of at most 260 | 100,001 | 0.4349 | 0.0122 | 35.6x |
| 32 routes, 16 shared resources | budget 100,000 exhausted: resource_limited, best 336 of at most 471 | 100,001 | 0.5499 | 0.0147 | 37.4x |
| 64 routes, 32 shared resources | budget 100,000 exhausted: resource_limited, best 494 of at most 918 | 100,001 | 1.3306 | 0.0420 | 31.7x |

## Time-expanded min-cost max-flow

Same algorithm in both: successive shortest paths with Dijkstra and potentials over the facility-time network, lexicographic (cost, tie rank) arc costs. On-time total, cost and every arc's flow were checked equal. The SAMYA time includes parsing, conservation accounting, the min-cut report and the typed result.

| Instance | augmentations | pure Python (s) | samya (s) | speed-up |
|---|---:|---:|---:|---:|
| 100 arcs, 201 facility-time vertices | 40 | 0.0043 | 0.0014 | 3.1x |
| 1,000 arcs, 2,001 facility-time vertices | 53 | 0.0353 | 0.0133 | 2.7x |
| 10,000 arcs, 19,985 facility-time vertices | 33 | 0.1705 | 0.0939 | 1.8x |
| 50,000 arcs, 99,942 facility-time vertices | 20 | 0.7438 | 0.5235 | 1.4x |

## Component counts (union-find)

Same algorithm in both: sort edges by distance, sweep thresholds with union by size and path halving, record merge distances for 0-dimensional persistence. Counts and the persistence multiset were checked equal. The SAMYA side uses exact decimals and also computes the topology digest; partitions are off.

| Instance | pure Python (s) | samya (s) | speed-up |
|---|---:|---:|---:|
| 1,000 vertices, 2,000 edges, 10 thresholds | 0.0007 | 0.0053 | 0.1x |
| 10,000 vertices, 20,000 edges, 10 thresholds | 0.0082 | 0.0446 | 0.2x |
| 100,000 vertices, 200,000 edges, 10 thresholds | 0.1479 | 0.3495 | 0.4x |
| 1,000,000 vertices, 2,000,000 edges, 10 thresholds | 2.7255 | 5.0766 | 0.5x |
## Misses and notes for this run

This section was written by hand after the run above. Rerunning the script rewrites the tables but not this
text.

Misses:

- **Batch from Python lists: 4.25x at 10^5. Target 10x missed.** Reading six Python lists element by element
  costs about 0.06 µs per row. Packed `array('q')` columns avoid that cost and meet the target (10.67x at
  10^5, 56x at 10^6, where the parallel pass dominates). A faster list path would need hand-written unsafe
  FFI, which the workspace forbids.
- **Sealed batch: 0.25x at 10^5, slower than the Python loop. Target missed.** A sealed row is the full
  `samya.allocation-result/1` document (about 1.1 KB of canonical JSON, two SHA-256 digests), not three
  numbers. That costs about 1.2–1.7 µs per row, even in parallel. Against the single call it does what the
  mandate asks: the same sealed bytes at 1.6 µs per row instead of 18 µs (run_conformance) or 38 µs
  (allocate_capacity).
- **Single call: 18.4 µs per problem at 10^5, 1.24x faster than Stage A** (22.8 µs). The core part fell from
  about 18.8 µs to 8.4 µs per call (`cargo run --release --example profile_capacity`). The rest is Python:
  JSON encoding of the request, decoding the result, and building dataclasses. It is still about 40x slower per
  problem than the pure-Python reference loop, which returns three fields. The typed `allocate_capacity` call
  went from 72.6 µs to 37.9 µs (1.91x).
- **Component counts: 0.1x–0.5x, slower than pure Python at every size.** The union-find is a small part of
  the time. At 10^5 vertices (200,000 edges), the 0.41 s total splits into 0.13 s of Python marshalling
  (`to_dict` and `json.dumps` of 200,000 edge objects) and 0.26 s in the core. The core time is mostly JSON
  parsing, per-edge validation with exact decimals, and hashing the input and the topology. It also emits
  10,001 persistence levels that the Python implementation does not build. Inputs this large would need a
  columnar entry point like the capacity batch; there is none yet.
- **Min-cost flow: 1.4x–3.1x only.** These networks need few augmentations (20–53), so the pure-Python
  Dijkstra runs only a few dozen times. The SAMYA time also includes parsing ISO timestamps, conservation
  accounting, the minimum cut and per-arc output. The speed-up shrinks with size because the per-arc
  boundary cost grows linearly, while the Python solver's work stays small.

Notes:

- The 10^6 "before" run_conformance figure (45.0 µs) is a single run in a separate process holding 10^6
  result dicts. It is about twice the 10^4 and 10^5 figures, so read the gain at 10^6 (2.57x) as inflated.
  1.24x–1.39x is the representative single-call gain.
- Multi-route branch and bound: 3x–58x faster than the same algorithm in Python, and the node counts are
  identical. The search is exact but exponential. Random instances with 12 or more routes exhausted the
  default budget of 10^6 nodes (an observed probe outside this table), so those rows run both
  implementations to a fixed budget of 10^5 nodes and report `resource_limited` with bounds.
- No other numeric targets were set for multi-route, flow or component counts. They are reported as measured.
