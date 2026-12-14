# Exact fracture performance

The exact parallel-member engine returns the same bytes and digests as the reference engine; only the way it gets there
changed. Measurements are in `benchmarks/mechanics-results.md`.

In plain words: the [exact fracture engine](exact-fracture.md) computes with fractions, which is slower than
ordinary floating-point arithmetic, so it was made fast without changing a single byte of its answers. This
page says where the time went, what was changed, how the answers were kept identical, and where SAMYA is still
slower than plain Python. Read it to choose a record mode for a large model, or to judge whether SAMYA is fast
enough for your use. The beginner version is [how fast, and when it is slower](../mechanics/08-how-fast.md).

## In one picture

![Bars on a log scale of speed-up, pure-Python time divided by SAMYA time, from the committed benchmark tables. Exact fracture through the Python API: 1,000 members (batch) 1.5x, 10,000 members 7.6x, 50,000 members 10.9x, 100,000 members 13.4x, and 10,000 members with the sequential protocol 1672.4x. Exact fracture in the Rust core alone at 1,000 members: 0.87x, slower. Component counts from a graph document: 0.19x at 1,000 vertices, 0.29x at 10,000, 0.74x at 100,000, 1.15x at 1,000,000. Capacity, one call per problem, 10,000 problems: 0.01x. Network equilibrium through the Python API: 901 members 0.004 s, 9,861 members 0.089 s, 99,736 members 3.384 s, 996,480 members 44.028 s. One machine, Apple M3 Ultra, Python 3.12.11.](../assets/figures/mech-benchmark-bars.svg)

The words used below:

- A **speed-up** is the reference time divided by SAMYA's time: 10.9x means SAMYA took about a tenth of the
  time; 0.87x means SAMYA was slower.
- The **pure-Python reference** (the **oracle**) is the specification's own Python implementation of the same
  calculation, run on the same input; outputs were checked equal before timings were reported.
- **Warm** means the call ran after a first call had already loaded everything; **cold** is the first call.
- A **record mode** is how much of each round the result keeps: `full`, `summary` or `events`
  ([record modes](exact-fracture.md#record-modes)).

## Where the time went

Profiling a 5·10^4-member request showed the solve itself was a minority: parsing the model, rescanning every
member every round with big-rational arithmetic, building a `serde_json::Value` for the full record, writing it
as canonical JSON and hashing it (software SHA-256), then crossing into Python and building one dataclass per
member per round.

In plain words: deciding who breaks was cheap. Most of the time went into reading the input, writing the long
answer out, fingerprinting it, and turning it into Python objects.

## What changed

- **Scaled machine integers.** Stiffnesses and strengths are brought to common denominators once, so every
  comparison is an integer product (`K_i·P > S_i·Q`). Arithmetic runs in checked `i128`; on any overflow the
  whole solve reruns with big integers, so results never depend on which path ran.
  *In plain words:* instead of comparing two fractions by reducing them each time, all fractions are put over
  one shared bottom number at the start, so each "is this force above that strength?" becomes one
  multiplication of ordinary 128-bit integers. If a number ever gets too big for 128 bits, the whole solve
  starts again with unlimited-size integers, which give the same answer more slowly.
- **Threshold order.** Members are sorted once by strength/stiffness. The batch protocol moves a pointer along
  that order; the sequential protocol keeps a tournament tree whose nodes know the load at which their winner
  changes, so each round costs `O(log N)` instead of `O(N)`.
  *In plain words:* every member shares one plate extension, so a member breaks when the extension passes its
  strength divided by its stiffness. Sort the members by that number once and the next one to break is always
  at the front of the line; nobody has to rescan the whole bundle every round. This is why the sequential
  protocol, which has one round per break, gained the most (1672.4x at 10^4 members).
- **Records rendered once.** Each round is written straight to canonical JSON bytes in parallel, rationals are
  formatted once, and the digest is computed in one pass (with the CPU's SHA-256 instructions on arm64).
  *In plain words:* the answer is written out directly as the final text, several rounds at a time on several
  cores, and fingerprinted in a single pass, using the processor's built-in SHA-256 support where it has one.
- **Lazy rounds in Python.** The core returns rounds as separate canonical texts; `FractureResult.rounds`
  decodes a round only when it is read, and the model's wire form is cached on the (immutable) model.
  *In plain words:* Python turns a round into objects only when your code looks at it. If you read only
  `state` and `removed_batches`, the rounds cost almost nothing.
- **`record: "events"`.** Summary and full records list every active member every round, which is `O(N·R)` by
  format. The events record keeps only the removed members and an `overloaded_count` per round. Measured with
  the 0.1.1 wheel on macOS arm64, for sequential cascades over 10^4 equal parallel members (10^4 rounds), as the
  size of the canonical result text the core returns and the peak memory of the process:

  | Case | Result | Peak memory |
  |---|---|---|
  | one member overloaded per round, `summary` | 452 MB | 974 MB |
  | every member overloaded every round, `summary` | 4.24 GB | 7.27 GB |
  | every member overloaded every round, `events` | 2.1 MB | 48.5 MB |

  The summary size depends on how many members are overloaded per round, because it lists each one with its
  force. Each case calls the core's `solve_fracture` once on a generated request (stiffness 1, force control,
  `sequential_largest_overload`; the strengths set how many members are overloaded per round), with peak memory
  read from `/usr/bin/time -l`. The generator and measuring scripts are not in the repository. Through the command line the cost was far higher up to 0.1.1;
  since 0.1.2 it is about one copy of the output, see
  [resource use](resource-use.md#the-command-line-on-large-results).
  *In plain words:* a record that lists every member in every round grows with members times rounds, however
  fast it is written. The events record lists only what broke, so it grows with the number of breaks.

## What did not change

Result documents, digests, golden vectors F01–F06, error codes and the reference tests are unchanged. A
property test compares the fast engine with the reference engine byte for byte on random models across both
protocols, both control modes, both overload rules and all record modes.

In plain words: the fast engine and the original one are run side by side on many random bundles, under every
combination of settings, and must produce the same bytes. Speed never changes an answer.

## Known limits

The Python API pays for JSON text across the boundary and for building Python objects. At 5·10^4 members in
summary mode it measured 10.9 times faster than the pure-Python oracle (`benchmarks/mechanics-results.md`),
which meets the ten-times target only narrowly; at 10^3 members the ratio is about 1.5.

Where SAMYA is slower than plain Python, quoted from the committed tables:

- In `benchmarks/results.md`, the Rust core alone on 1,000 members (batch) is `0.87x` (the Python API on the
  same case is `1.98x`).
- In `benchmarks/results.md`, capacity with one call per problem is `0.01x` (10,000 and 100,000 independent
  problems), because each call validates, seals two digests and builds a full result.
- In `benchmarks/boundary-results.md`, component counts from a graph document are slower than a bare Python
  union-find up to 100,000 vertices (the figure above gives the ratios).

SAMYA always returns a validated, sealed result; the references return only numbers. If you need many small
calls, batch them (for capacity, `allocate_capacity_many`); if you need only the outcome of a large cascade,
use the `events` record.

## What to do with this

| You have | Do this |
|---|---|
| A bundle of 10^4 members or more | Use `record="events"` unless you need every member's force in every round. |
| A sequential cascade | Always use `events`: the full and summary records grow with members × rounds. |
| Long fractional inputs (thousands of digits) | Expect cost to grow with members × digits. From 0.1.1, the digit budgets `max_denominator_digits` and `max_scaled_digits` stop such a run `resource_limited`; see [resource use](resource-use.md#work-budgets). |
| Many small fracture calls | Measure your own sizes: at 10^3 members the speed-up over plain Python is about 1.5. |

## What you learned

- The fast engine gives the same bytes as the reference engine; a property test checks it.
- The speed came from integer comparisons, a sorted threshold order, writing the record once and decoding
  rounds lazily, and from the `events` record.
- Small problems pay a fixed cost for validation and sealing; the committed tables show where SAMYA is slower.

## Next

- [Exact fracture](exact-fracture.md): the model and the record.
- [Resource use](resource-use.md): the limits SAMYA enforces and the costs it does not cap.
