# Resource use

SAMYA checks every input for validity, caps the inputs whose size a few bytes of request could blow up, and gives
each solver whose work can grow faster than its input a work budget. A budget that runs out gives a
`resource_limited` result, not an error. The budgets bound work per request, not the size of the request: if your
program passes untrusted input to SAMYA, set your own limits as well: a process memory limit, a time limit, and
limits on the number of members, arcs, routes and digits you accept.

In plain words: SAMYA refuses inputs that are wrong, and it refuses a few inputs that are small to write but
huge to compute (a lattice described in a few bytes that would expand to millions of bonds, for example). Solvers
whose work can run away stop on their own when a budget runs out and say so with the status `resource_limited`.
Other costs simply grow with the size of what you ask for. This page lists all three, with what to do about each.
The beginner version, with real runs of `resource_limited`, is
[limits and what `resource_limited` means](../mechanics/09-limits.md).

The words used below:

- A **limit** is a size SAMYA refuses to go past; going past it raises `samya.ValidationError` with
  `validation.domain` (or the parser's own error) before any work starts.
- A **budget** is how much work a solver may do before it stops and returns `resource_limited`, a status, not an
  error.
- A **cost that grows with the request** has no budget; only your own time and memory limits bound it.

All figures were measured on one machine (Apple M3 Ultra, Python 3.12, release build). The scripts are in the
review workbench, not in `benchmarks/`; treat them as orders of magnitude.

## Limits enforced by the core

| Input | Limit | Why |
|---|---|---|
| `samya.lattice/1` | at most 580,400 bonds (`validation.domain`) | A specification of a few bytes expands to a network. The cap is 2 GiB divided by the measured 3.7 KB per bond on the costliest path (`build_lattice` into Python objects; the core's JSON expansion alone takes 2.6 KB per bond, an equilibrium solve 2.0 KB). Larger networks can be given as an explicit `samya.elastic-model/1`, whose size the caller pays for in input. |
| Graph given as columns | at most 2^25 vertices (`validation.domain`) | The vertex count is a bare integer. |
| Elastic display | at most 16 bandwidths, `grid` 8 to 512 | Each bandwidth costs tracers × grid² kernel evaluations: about 14 s for 20,000 tracers at grid 512. |
| Logistics quantities | each quantity and the total supply at most 2^53 − 1; supply × the sum of arc costs below 2^120 | The flow arithmetic stays exact. |
| Exact decimal text | at most 4096 characters, exponents at most 4096 | The size of each exact number. |
| JSON nesting | 128 levels | The parser's own limit. |

What to do when you hit one:

- **`samya.lattice/1` over 580,400 bonds**: build the network yourself and pass it as an explicit
  `samya.elastic-model/1`, or use a coarser lattice. Budget about 3.7 KB of memory per bond.
- **More than 2^25 vertices in columns**: split the graph, or reduce it first; the count is refused before
  anything is allocated.
- **More than 16 bandwidths or a grid outside 8 to 512**: split the bandwidths over several displays; keep the
  grid at the default 64 unless you need detail (cost is tracers × grid² per bandwidth).
- **Logistics quantities over 2^53 − 1**: change the unit (thousands instead of units) so the numbers fit.
- **Decimal text over 4096 characters**: round to the precision you actually measured.
- **JSON nested deeper than 128 levels**: flatten the document; no SAMYA schema needs that depth.

## Work budgets

| Solver | Budget (scenario field, default) | When it runs out |
|---|---|---|
| Multi-route search | `max_search_nodes`, 10^6 search nodes per solve (two solves when an input is unknown) | `resource_limited` with the incumbent and `bounds`; `search` gives the nodes used (at most the budget per solve) |
| Exact parallel fracture, when a number outgrows 128-bit integers | `budget.max_denominator_digits`, 20,000 decimal digits per common denominator; `budget.max_scaled_digits`, 10^8 = members × (stiffness + strength denominator digits) | `resource_limited` before the first solve; `diagnostics.digit_budget` names the budget and the digits reached |
| Logistics (both flow solves together) | `max_flow_work`, 10^8 arcs examined by the shortest-path searches | `resource_limited` with `bounds` (the flow reached, and the supply); `budget` gives the work done |
| Network equilibrium and cascades | iteration, line-search and solve limits | `resource_limited` |

Measured with the defaults (release build, same machine):

| Case | Before 0.1.1 | 0.1.1 |
|---|---|---|
| Exact fracture, 4000-digit stiffness and strength denominators | 5 members 0.18 s, 50 members 115 s | 5 members 0.28 s (inside the budget); 6 to 50 members `resource_limited` in 0.05 s |
| Logistics, N unit-capacity arcs into one facility | 2,000 arcs 0.4 s, 20,000 arcs 52 s | 2,000 arcs 0.4 s; 6,000 arcs `resource_limited` after 2.4 s, 20,000 arcs after 3.1 s |
| Multi-route, two routes with different costs, demand D (2·D + 2 nodes) | D = 10^6: `resource_limited` | unchanged: D = 10^6 stops at the node budget in 0.014 s |

The exact-fracture machine-integer run is not budgeted: its numbers fit 128 bits, so its cost per member is bounded
and the input pays for it. The multi-route time per search node grows with the number of routes (10^6 nodes: about
1.7 s with 800 routes, 6.4 s with 3,200).

The mechanics solvers also have solve and iteration budgets:

| Solver | Budget | Default | When it runs out |
|---|---|---|---|
| Exact fracture | `LoadScenario(max_equilibrium_solves=…)` | none | `resource_limited`; `surviving` and `reaction_n` are `None`; `diagnostics.pending_active` lists the members still present. |
| Network equilibrium | `SolverSettings(max_iterations=…, max_linear_iterations=…)` | 200 Newton, 20,000 CG | `resource_limited` with `stop_reason` (`iteration_budget_exhausted`, `line_search_stalled`, `non_finite_values`) and the partial state. |
| Network fracture | `NetworkScenario(max_equilibrium_solves=…)` and the solver settings | none; 200; 20,000 | `resource_limited`; no fracture is claimed from the unsolved state. |

What to do: read the diagnostics first. A residual that was still falling when the budget ran out (the truss
at 1 and 2 Newton iterations: 6.4e-01 N, then 1.9e-05 N) needs a larger budget; a stalled line search or a
residual that does not fall points at the model (a mechanism, a cable asked to push), and a larger budget will
not help. A digit-budget stop on the exact engine means the inputs carry more digits than the question needs:
write strengths and stiffnesses with the digits you measured. [Page 9](../mechanics/09-limits.md) runs the
solve and iteration budgets.

## Costs that grow with the request

| Case | Measured | Grows with |
|---|---|---|
| Batch capacity with sealed rows | 10^6 rows: 1.27 GB peak memory with `seal=True` (the default; 3.73 GB before 0.1.1), 143 MB with `seal=False` | Rows × about 1.1 KB of sealed text, now held about once while crossing into Python. |
| Fracture cascade, `summary` or `full` record | 10^4 members, every member overloaded every round: a 4.24 GB result, 7.27 GB peak memory in Python; 2.1 MB and 48.5 MB with `record: "events"` ([details](exact-fracture-performance.md)) | Members × rounds. |
| The same kind of cascade through `samya fracture` | 3,250 members: a 520 MB output, 0.84 GB peak memory in 0.1.2 (13.2 GB in 0.1.1); [measured below](#the-command-line-on-large-results) | Members × rounds. Since 0.1.2 the command line holds about one copy of the output. |

Geometry vertex names no longer have a crafted worst case: the name index uses the standard library's randomly keyed
hasher (before 0.1.1, 40,000 names chosen to collide took 2.8 s, against 0.04 s for ordinary names).

What to do about it: pass `seal=False` for large batches you do not need to seal row by row. For very large
fracture cascades use `record="events"`. Before 0.1.2, keep very large results away from the command line (it
needed many times the memory of its output); from 0.1.2 `samya fracture` and `samya capacity-many` need one to
two times the size of their output. If you build geometry from untrusted vertex names on a version before 0.1.1,
rename vertices to your own IDs (`v0`, `v1`, …) first.

## The command line on large results

Every `samya` subcommand prints its result as indented or one-line JSON. Up to 0.1.1 it parsed the whole result
into Python objects and wrote it again, which took 15 to 30 times the size of the output. From 0.1.2 it writes the
core's own text a piece at a time, and the core hands over the exact engine's rounds and a sealed batch's rows
without parsing them again. The printed bytes are the same: tests compare every subcommand, with and without
`--indent`, against what 0.1.1 printed.

Peak resident memory of the whole `samya` process against the size of what it printed (`/usr/bin/time -l`, same
machine, release wheels, Python 3.12). Times are wall-clock medians of three runs, taken in turns with 0.1.1. The inputs are synthetic: a fracture cascade over N parallel members of
stiffness 1 and strengths 1 to N under a force of N² N, `sequential_largest_overload` and `record: "summary"` (every
member is overloaded in every round, so the output grows with N²); `capacity-many` with R sealed rows; and
`samya lattice` on a K × K triangulated lattice.

| Command and input | Output | Peak memory, 0.1.1 | Peak memory, 0.1.2 | Time, 0.1.1 → 0.1.2 |
|---|---|---|---|---|
| `samya fracture`, N = 460 | 10.1 MB | 297 MB | 50 MB | 0.23 s → 0.15 s |
| `samya fracture`, N = 1,450 | 102 MB | 2.77 GB | 209 MB | 1.77 s → 0.90 s |
| `samya fracture`, N = 1,450, `--indent 2` | 172 MB | 3.64 GB | 222 MB | 3.83 s → 2.29 s |
| `samya fracture`, N = 3,250 | 520 MB | 13.2 GB | 836 MB | 8.68 s → 4.24 s |
| `samya capacity-many`, R = 8,700 | 10.0 MB | 210 MB | 91 MB | 0.20 s → 0.14 s |
| `samya capacity-many`, R = 87,000 | 99.9 MB | 1.72 GB | 211 MB | 1.50 s → 0.74 s |
| `samya capacity-many`, R = 435,000 | 500 MB | 8.38 GB | 1.08 GB | 7.41 s → 3.50 s |
| `samya lattice`, K = 130 | 9.9 MB | 224 MB | 197 MB | 0.30 s → 0.28 s |
| `samya lattice`, K = 230 | 31.2 MB | 619 MB | 493 MB | 0.82 s → 0.73 s |
| `samya lattice`, K = 420 | 104 MB | 1.99 GB | 1.49 GB | 2.58 s → 2.20 s |

Reading it: an idle interpreter with SAMYA loaded takes about 25 MB. Past that, for outputs of 100 MB and more,
`samya fracture` and `samya capacity-many` now need 1.2 to 2.1 bytes of memory per byte printed (about one copy
of the result as the core wrote it, plus the core's working memory), where 0.1.1 needed 17 to 27. At 10 MB the
fixed costs weigh more (2.5 and 6.6 bytes per byte, against 27 and 19). `samya lattice` still needs about 14
(19 in 0.1.1): the command line itself adds one copy, but the core builds the lattice's network as a JSON
tree before writing it (the "2.6 KB per bond" under [limits](#limits-enforced-by-the-core)), and the bond cap bounds
it. `samya elastic`, `samya elastic-display`, `samya members` and `samya compare` take the same tree path in the
core; they were not measured here. The measuring scripts are in the review workbench, not in `benchmarks/`.

Most runs print far less. On outputs of about 1 kB, 100 kB and 1 MB, 0.1.2 takes as long as 0.1.1: medians of
30 runs each, taken in turns, in milliseconds of wall-clock time for the whole process (about 65 ms of which is
starting Python and loading SAMYA).

| Command | Output | 0.1.1 | 0.1.2 |
|---|---|---|---|
| `samya capacity` | 1.1 kB | 69.3 ms | 70.6 ms |
| `samya fracture` | 105 kB | 69.8 ms | 70.1 ms |
| `samya fracture` | 1.0 MB | 89.0 ms | 80.9 ms |
| `samya fracture`, `--indent 2` | 1.7 MB | 105.6 ms | 91.9 ms |
| `samya capacity-many` | 100 kB | 70.9 ms | 69.9 ms |
| `samya capacity-many` | 1.0 MB | 86.1 ms | 80.1 ms |
| `samya lattice` | 92 kB | 68.4 ms | 69.3 ms |
| `samya lattice` | 968 kB | 86.9 ms | 86.7 ms |

Differences of 1 to 2 ms are inside the spread between runs (the middle half of the runs spans 4 to 6 ms).

## What you learned

- Limits refuse a few blow-up inputs before work starts; budgets stop solvers with `resource_limited`; other
  costs grow with the request and need your own time and memory limits.
- Each limit and budget above comes with what to change in your input.

## Next

- [Exact fracture performance](exact-fracture-performance.md): measured speeds, including where SAMYA is slower.
- [Open questions](../open-questions.md#mechanics): the known gaps, including cascades that end
  `resource_limited` on large lattices.
