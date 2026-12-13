# Benchmarks

Each script here times SAMYA against a pure-Python implementation of the same algorithm (or the specification's
reference oracle), checks that the answers agree before it reports a time, and writes a results file beside it.
All numbers below come from those committed files. Evidence label: executed benchmarks on one machine (Apple M3
Ultra, 32 logical CPUs, macOS, Python 3.12.11), often under other load; expect a few percent of noise, more on
the multi-second rows.

| Script | Results | What it measures |
|---|---|---|
| `bench.py` | [results.md](results.md) | Exact fracture and single-route capacity against the reference oracle |
| `discrete_bench.py` | [discrete-results.md](discrete-results.md) | Capacity single call and batch; multi-route search, min-cost flow and component counts against pure Python |
| `boundary_bench.py` | [boundary-results.md](boundary-results.md) | Component counts (document and column entry points) and logistics, including the Python boundary |
| `search_bench.py` | [search-results.md](search-results.md) | How many multi-route problems the exact search proves optimal within the default budget |
| `mechanics.py` | [mechanics-results.md](mechanics-results.md) | Exact parallel fracture, network equilibrium and the network cascade |

Speed-up is the pure-Python time divided by SAMYA's time: below 1.00x means SAMYA is slower.

## Summary

| Case | Size | Speed-up | Source |
|---|---|---:|---|
| Exact fracture, batch, summary record | 5·10^4 members | 10.9x | mechanics-results.md |
| Exact fracture, batch, summary record | 10^5 members | 13.4x | mechanics-results.md |
| Exact fracture, sequential, events record | 10^4 members | 1672x | mechanics-results.md |
| Exact fracture, batch, through `run_conformance` | 5·10^4 members | 2.95x | results.md |
| Exact fracture, full round record (rounds decoded only when read) | 5·10^4 members | 5.95x | results.md |
| Network equilibrium | 10^4 members | about 50x | mechanics-results.md |
| Network equilibrium | 10^5 members | 3.4 s (no Python run) | mechanics-results.md |
| Multi-route search, same algorithm and budget (the search before the LP bound; the shipped search is newer) | 10–64 routes | 32–58x | discrete-results.md |
| Multi-route search, proved optimal in budget | 16 routes | 5/5 (0/5 before the LP bound) | search-results.md |
| Min-cost flow (logistics) | 100–50,000 arcs | 3.03x–1.08x | boundary-results.md |
| Capacity batch, packed int64 columns, unsealed | 10^5 problems | 10.67x | discrete-results.md |
| Capacity batch, Python lists, unsealed | 10^5 problems | 4.25x | discrete-results.md |
| Component counts, int64 columns | 10^5 / 10^6 vertices | 3.53x / 6.60x | boundary-results.md |
| Component counts, graph document | 10^6 vertices | 1.15x | boundary-results.md |

## Where SAMYA is slower than pure Python, and why

| Case | Size | Speed-up | Why |
|---|---|---:|---|
| Capacity, one `run_conformance` call per problem | 10^4–10^6 problems | 0.01x–0.02x | The reference returns three numbers; each SAMYA call validates a document and returns a full sealed result (assumptions, every constraint, two SHA-256 digests), plus a JSON round trip across the Python boundary. About 18–31 µs per call against 0.3 µs (discrete-results.md, results.md). Use `allocate_capacity_many` for many problems. |
| Capacity, one typed `allocate_capacity` call per problem | 10^4–10^5 problems | 0.01x | As above, plus building frozen dataclasses for the result. |
| Capacity batch, every row sealed | 10^4–10^6 problems | 0.10x–0.27x | Each sealed row is the full canonical document (about 1.1 KB) with two digests; that costs 1.2–1.7 µs per row even in parallel. Against the single call it is about 10x faster for the same bytes. |
| Component counts, graph document | 10^3 / 10^4 / 10^5 vertices | 0.19x / 0.29x / 0.74x | The document is JSON text that must be encoded, parsed and validated (unique IDs, exact decimals) before the union-find runs, and the result carries three digests and the full filtration. Fixed costs dominate small graphs. |
| Component counts, int64 columns | 10^3 / 10^4 vertices | 0.34x / 0.64x | The same sealed result and digests on a graph small enough that the pure-Python union-find takes under 10 ms. |
| Exact fracture, Rust binary alone | 10^3 members | 0.87x | At 3 ms the Rust-only timing is within noise of the reference; the Python API call measured 1.98x on the same run. |

The pure-Python references return only the numbers being compared. SAMYA always returns a validated, sealed result,
so the comparison includes work the references do not do.

## Limits that are not about speed

- Network cascade, 10^5 members: with a budget of five equilibrium solves it runs five rounds in 4–12 s
  depending on machine load. With a budget of 40 the lattice tears apart and the cascade ends `resource_limited`
  after 14 rounds (78 s); pruning dangling members adds one or two rounds but does not reach a terminal state
  (mechanics-results.md).
- Network equilibrium at 10^6 members takes about 44 s (measured before lattice specifications were capped at 580,400 bonds; a network that size must now be passed as an explicit `samya.elastic-model/1`); conjugate-gradient iterations grow with the lattice's
  linear size.
- Multi-route search at 24 routes and more: no seed was proved optimal within the default budget of 10^6 nodes;
  the result is `resource_limited` with bounds (search-results.md).

## Threads

Parallel passes run on one pool of `min(cores, 8)` threads (`SAMYA_THREADS` overrides it). The cap of 8 comes
from informal runs during development in which more threads gained nothing; thread scaling is not part of the
committed benchmarks, so no figures are given here. Results do not depend on the thread count (sealed bytes were
compared at 1, 2 and 8 threads).

## Running

```bash
make bench                                                   # bench.py -> results.md
uv run python benchmarks/discrete_bench.py --out benchmarks/discrete-results.md
uv run python benchmarks/boundary_bench.py --out benchmarks/boundary-results.md
uv run python benchmarks/search_bench.py --out benchmarks/search-results.md
uv run python benchmarks/mechanics.py --out benchmarks/mechanics-results.md
```

Build a release wheel (`maturin develop --release`) first; debug builds are many times slower.
