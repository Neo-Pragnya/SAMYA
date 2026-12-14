# 8. How fast, and when it is slower than plain Python

This page reads SAMYA's committed benchmark tables: how much faster the mechanics solvers are than plain Python,
and the cases where they are slower. Every number here is copied from a file under
[`benchmarks/`](../../benchmarks/README.md), with the file named. Nothing was re-measured for this page.

You do not need to run anything. If you want your own numbers, the last section shows how.

## The words first

- A **benchmark** times the same job done two ways on the same machine. Each script in `benchmarks/` times SAMYA
  against a **pure-Python reference**: plain Python code doing the same algorithm (or the specification's
  reference implementation). Before any time is reported, the script checks that both gave the same answer.
- The **speed-up** is the pure-Python time divided by SAMYA's time. 10x means SAMYA took a tenth of the time.
  **Below 1.00x means SAMYA was slower.**
- A **cold** call is the first call on a fresh model; a **warm** call repeats it, and the best of several runs is
  kept. In `benchmarks/mechanics.py` the warm time is the best of 3 runs.
- The **Python API** time includes everything a Python user pays: turning the input into JSON text, crossing into
  the Rust core, solving, sealing the result and building Python objects. **Rust only** times the core alone.
- The **record mode** of an exact fracture says how much of each round is written out. `full` gives every
  active member's force and strength in every round. `summary` lists the IDs of every active member but gives
  force and strength only for the overloaded ones. `events` drops the active list and keeps only the overloaded
  members and an `overloaded_count` per round.
- The **evidence label** says what kind of evidence a number is. These are "executed benchmarks on one
  machine": real runs, on one computer, not a promise for yours.

## In one picture

![Horizontal bars on a logarithmic scale show speed-up against plain Python from the committed tables. Exact fracture through the Python API: 1.5x at 1,000 members, 7.6x at 10,000, 10.9x at 50,000, 13.4x at 100,000 (batch), and 1672.4x at 10,000 members with the sequential protocol. Bars below 1x, where SAMYA is slower: the Rust core alone at 1,000 members 0.87x; component counts from a graph document 0.19x at 1,000 vertices, 0.29x at 10,000, 0.74x at 100,000, then 1.15x at 1,000,000; capacity with one call per problem 0.01x at 10,000 problems. Network equilibrium through the Python API takes 0.004 s at 901 members, 0.089 s at 9,861, 3.384 s at 99,736 and 44.028 s at 996,480. One machine, Apple M3 Ultra, Python 3.12.11.](../assets/figures/mech-benchmark-bars.svg)

The bars to the left of the 1x line are the cases where plain Python wins. They are drawn on purpose: a speed-up
table without them would mislead.

## The machine

All the tables were measured on one computer. From `benchmarks/mechanics-results.md`:
"Darwin 27.2.0 arm64, Apple M3 Ultra, 32 logical CPUs", Python 3.12.11, rustc 1.100.0, samya 0.1.0. The
[benchmarks README](../../benchmarks/README.md) adds that the machine was "often under other load; expect a few
percent of noise, more on the multi-second rows."

## Exact fracture

From `benchmarks/mechanics-results.md`, "Exact parallel fracture (Python API)". Times are seconds; the speed-up
is against the reference, warm.

| Members | Protocol | Record | Rounds | Python reference (s) | API cold (s) | API warm (s) | Speed-up (warm) |
|---|---|---|---|---|---|---|---|
| 1,000 | batch | summary | 5 | 0.0032 | 0.0034 | 0.0022 | 1.5x |
| 1,000 | batch | full | 5 | 0.0032 | 0.0033 | 0.0021 | 1.5x |
| 1,000 | batch | events | 5 | 0.0032 | 0.0026 | 0.0018 | 1.8x |
| 1,000 | sequential_largest_overload | events | 188 | 0.1363 | 0.0049 | 0.0029 | 46.6x |
| 10,000 | batch | summary | 9 | 0.0561 | 0.0175 | 0.0073 | 7.6x |
| 10,000 | batch | full | 9 | 0.0561 | 0.0192 | 0.0111 | 5.0x |
| 10,000 | batch | events | 9 | 0.0561 | 0.0142 | 0.0077 | 7.3x |
| 10,000 | sequential_largest_overload | events | 1966 | 14.8058 | 0.0191 | 0.0089 | 1672.4x |
| 50,000 | batch | summary | 8 | 0.3221 | 0.0735 | 0.0294 | 10.9x |
| 50,000 | batch | full | 8 | 0.3221 | 0.0787 | 0.0455 | 7.1x |
| 50,000 | batch | events | 8 | 0.3221 | 0.0596 | 0.0286 | 11.3x |
| 100,000 | batch | summary | 13 | 0.8113 | 0.1298 | 0.0603 | 13.4x |
| 100,000 | batch | full | 13 | 0.8113 | 0.1844 | 0.1106 | 7.3x |
| 100,000 | batch | events | 13 | 0.8113 | 0.1204 | 0.0588 | 13.8x |

(The file also has "before" columns comparing with an earlier build; they are left out here.)

How to read it:

- **Small jobs gain little.** At 1,000 members the batch speed-up is 1.5x. The file says why: "at small sizes
  the fixed cost of the JSON boundary dominates". Turning the model into text and the result back into Python
  objects costs about as much as the solve.
- **Large jobs gain more.** 7.6x at 10,000 members, 10.9x at 50,000, 13.4x at 100,000 (batch, summary).
- **Cold calls are slower.** The first call at 50,000 members took 0.0735 s against 0.0294 s warm; the file
  gives the cold speed-up as 4.4x.
- **The sequential protocol gains the most: 1672.4x at 10,000 members.** It removes one member per round, so a
  cascade over 10,000 members ran 1966 rounds. The plain-Python reference rescans every member every round;
  SAMYA keeps the members in a tournament tree whose nodes know the load at which their winner changes, so a
  round costs a logarithm of the member count instead of the whole count ([exact fracture performance](../concepts/exact-fracture-performance.md)).
  The benchmarks README rounds this row to "1672x".

### Why the events record is fast

A `summary` or `full` record names every active member in every round. That is members × rounds entries by
its format. On the [performance page](../concepts/exact-fracture-performance.md) a sequential cascade over 10^4
members gives a 452 MB summary result when one member is overloaded per round, and 4.24 GB when every member is
overloaded every round. The `events` record writes only what changed: the overloaded members and an
`overloaded_count` per round (2.1 MB for that second cascade). Through the command line a large summary costs
far more memory than the result itself ([resource use](../concepts/resource-use.md#costs-that-grow-with-the-request)). The
benchmark runs the sequential protocol only in `events` mode for this reason. In batch cascades, with only 5 to
13 rounds, the three modes are close: at 100,000 members 0.0603 s (summary), 0.1106 s (full) and 0.0588 s
(events). Choose `events` when you only need what broke and when.

### Python API against the Rust core

From `benchmarks/results.md`, which times the same cascades through the Python API and through the Rust core
alone (best of 3):

| Case | Size | Python reference (s) | Python API (s) | Rust only (s) | Speed-up (API / Rust) |
|---|---|---:|---:|---:|---:|
| fracture, parallel members (batch) | 1,000 members, 5 rounds, equilibrium | 0.0033 | 0.0016 | 0.0038 | 1.98x / 0.87x |
| fracture, parallel members (batch) | 10,000 members, 9 rounds, equilibrium | 0.0563 | 0.0164 | 0.0171 | 3.43x / 3.30x |
| fracture, parallel members (batch) | 50,000 members, 8 rounds, equilibrium | 0.2539 | 0.0861 | 0.0771 | 2.95x / 3.29x |

The Rust-only time at 1,000 members, 0.87x, is slower than plain Python. The benchmarks README explains: "At 3 ms
the Rust-only timing is within noise of the reference; the Python API call measured 1.98x on the same run."
This file's batch speed-ups (2.95x at 50,000) are lower than the mechanics table's (10.9x) because it goes
through a different path, `run_conformance`, as the README's summary table notes.

## Network equilibrium

From `benchmarks/mechanics-results.md`, "Network equilibrium and cascade (triangulated spring lattices)":

| Members | Case | Newton / CG iterations | pure-Python same algorithm (s) | samya Python API (s) | samya-core Rust only (s) |
|---|---|---|---|---|---|
| 901 | equilibrium | 7 / 71 | 0.119 | 0.004 | 0.004 |
| 9,861 | equilibrium | 8 / 270 | 4.439 | 0.089 | 0.078 |
| 9,861 | cascade (events record) | 32 / 994, 5 rounds, 7 broken | did not run | 0.239 | 0.295 |
| 99,736 | equilibrium | 8 / 707 | did not run | 3.384 | 3.403 |
| 99,736 | cascade (events record) | 33 / 2938, 5 rounds, 35 broken | did not run | 12.365 | 11.007 |
| 996,480 | equilibrium | 9 / 2446 | did not run | 44.028 | 36.876 |

(Left out here: the 901-member cascade row, the 10^6 cascade row, which was not run, and the "API time / Rust
time" column.)

- The pure-Python version of the same algorithm ran only up to about 10^4 members. There, the file says, "it is
  about 50x slower than SAMYA, and its forces agree with the core within 1e-3 N."
- **10^5 members: 3.384 s.** The target was "seconds"; separate runs on the same machine measured 1.6–3.6 s.
- **10^6 members: 44.028 s**, "well outside 'seconds'". The number of inner (CG) iterations grows with the
  lattice's width: 71, 270, 707, 2446. This row was measured before lattice specifications were capped at
  580,400 bonds; a network that size must now be given as an explicit model ([page 9](09-limits.md)).
- The 10^5 cascade ran 5 rounds in 12.365 s because it had a budget of five equilibrium solves. With a budget of
  40, the README says, "the lattice tears apart and the cascade ends `resource_limited` after 14 rounds (78 s)".

## Where SAMYA is slower than plain Python, and why

This table is copied from the [benchmarks README](../../benchmarks/README.md), section "Where SAMYA is slower
than pure Python, and why":

| Case | Size | Speed-up | Why |
|---|---|---:|---|
| Capacity, one `run_conformance` call per problem | 10^4–10^6 problems | 0.01x–0.02x | The reference returns three numbers; each SAMYA call validates a document and returns a full sealed result (assumptions, every constraint, two SHA-256 digests), plus a JSON round trip across the Python boundary. About 18–31 µs per call against 0.3 µs (discrete-results.md, results.md). Use `allocate_capacity_many` for many problems. |
| Capacity, one typed `allocate_capacity` call per problem | 10^4–10^5 problems | 0.01x | As above, plus building frozen dataclasses for the result. |
| Capacity batch, every row sealed | 10^4–10^6 problems | 0.10x–0.27x | Each sealed row is the full canonical document (about 1.1 KB) with two digests; that costs 1.2–1.7 µs per row even in parallel. Against the single call it is about 10x faster for the same bytes. |
| Component counts, graph document | 10^3 / 10^4 / 10^5 vertices | 0.19x / 0.29x / 0.74x | The document is JSON text that must be encoded, parsed and validated (unique IDs, exact decimals) before the union-find runs, and the result carries three digests and the full filtration. Fixed costs dominate small graphs. |
| Component counts, int64 columns | 10^3 / 10^4 vertices | 0.34x / 0.64x | The same sealed result and digests on a graph small enough that the pure-Python union-find takes under 10 ms. |
| Exact fracture, Rust binary alone | 10^3 members | 0.87x | At 3 ms the Rust-only timing is within noise of the reference; the Python API call measured 1.98x on the same run. |

The README ends that section with the reason behind most rows: "The pure-Python references return only the
numbers being compared. SAMYA always returns a validated, sealed result, so the comparison includes work the
references do not do."

### Component counts in full

[Page 7](07-counting-pieces.md)'s component counts, from `benchmarks/boundary-results.md` (10 thresholds,
partitions off, best of 3; seconds, with the speed-up in brackets):

| Graph | Python reference | graph document | columns (int64 arrays) | columns (lists) |
|---|---:|---:|---:|---:|
| 1,000 vertices, 2,000 edges | 0.0007 | 0.0036 (0.19x) | 0.0020 (0.34x) | 0.0023 (0.31x) |
| 10,000 vertices, 20,000 edges | 0.0072 | 0.0249 (0.29x) | 0.0112 (0.64x) | 0.0120 (0.60x) |
| 100,000 vertices, 200,000 edges | 0.1230 | 0.1652 (0.74x) | 0.0348 (3.53x) | 0.0390 (3.15x) |
| 1,000,000 vertices, 2,000,000 edges | 2.0266 | 1.7621 (1.15x) | 0.3072 (6.60x) | 0.3598 (5.63x) |

(These are the "after" columns of that file.) The document path is slower than plain Python until 10^6
vertices, where it is 1.15x. The column path passes plain Python at 10^5 vertices (3.53x with int64 arrays). For
small graphs, if you only need counts and do not need sealed, digested results, a plain Python union-find is
faster.

## What the numbers do not say

- They are from one machine. Yours will differ.
- Thread scaling is not measured. Parallel work runs on `min(cores, 8)` threads; the README says "thread scaling
  is not part of the committed benchmarks, so no figures are given here". Results do not depend on the thread
  count.
- A speed-up compares SAMYA's full sealed result with a reference that returns only the compared numbers. If you
  need the seal, the digests and the validation, the reference would have to do more work to match.
- Benchmarks of a debug build would be many times slower; the tables are from release builds.

## How to measure on your machine

The scripts are in `benchmarks/`. From a checkout of the repository, with a release build installed
(`maturin develop --release`), the README lists:

<!-- not-run: timing runs take minutes and overwrite the committed results files -->
```bash
uv run python benchmarks/mechanics.py --out benchmarks/mechanics-results.md
uv run python benchmarks/boundary_bench.py --out benchmarks/boundary-results.md
make bench                                                   # bench.py -> results.md
```

`benchmarks/mechanics.py` also takes `--repeat` (default 3), `--fracture-sizes` (default
`1000,10000,50000,100000`) and `--network-sizes` (default `1000,10000,100000,1000000`). Each script checks its
answers against the reference before it reports a time, and stops if they disagree. Write to another `--out`
file if you want to keep the committed tables.

## Common mistakes

- **Quoting the best row as "the speed-up".** 1672.4x is the sequential protocol at 10,000 members. A batch
  cascade at 1,000 members is 1.5x.
- **Leaving out the slower rows.** If your workload is many tiny calls, the 0.01x row is the one that applies.
- **Timing the first call only.** Cold calls are slower; time several and keep the best, as the scripts do.
- **Using `full` records when you need only the breaks.** At 100,000 members `full` took 0.1106 s and
  `events` 0.0588 s.
- **Misspelling the record mode.** `samya.Record.EVENTS` and the text `"events"` give the same result (since
  0.1.1; SAMYA 0.1.0 raised a bare `AttributeError` for text). A text that is not a mode is refused with
  `samya.ValidationError`
  ([`examples/mechanics/record_as_text.py`](../../examples/mechanics/record_as_text.py)):

<!-- include: examples/mechanics/expected/record_as_text.txt -->
```text
Record.EVENTS: state no_load_path, result 3a64cb1efcd3
"events":      state no_load_path, result 3a64cb1efcd3
same result:   True
"event":       validation.field at /scenario/record: expected one of 'full', 'summary', 'events', found 'event'
```

## Where this applies

Use these tables to decide whether SAMYA fits a workload: large cascades and network solves gain the most; many
tiny independent calls lose to plain Python unless you use a batch entry point. The same reading discipline
applies to any benchmark: the reference, the machine, warm or cold, and the slower rows all belong next to the
headline number.

## What you learned

- Speed-up is the plain-Python time divided by SAMYA's; below 1.00x SAMYA is slower.
- Exact fracture gains 1.5x at 1,000 members, 10.9x at 50,000 and 1672.4x for the sequential protocol at 10,000.
- Network equilibrium takes 3.384 s at about 10^5 members and 44.028 s at about 10^6.
- SAMYA is slower for small graph documents (0.19x at 1,000 vertices), for one capacity call per problem
  (0.01x–0.02x) and for the Rust core alone at 1,000 members (0.87x), mostly because it always returns a
  validated, sealed result.
- The `events` record keeps output small, which is why the sequential protocol is fast.

## Next

[9. Limits, and what resource_limited means](09-limits.md): the budgets and caps that stop a run, and what to do
when they do.
