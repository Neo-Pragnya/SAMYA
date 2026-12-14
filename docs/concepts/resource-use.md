# Resource use

SAMYA checks every input for validity, caps the inputs whose size a few bytes of request could blow up, and gives
each solver whose work can grow faster than its input a work budget. A budget that runs out gives a
`resource_limited` result, not an error. The budgets bound work per request, not the size of the request: if your
program passes untrusted input to SAMYA, set your own limits as well: a process memory limit, a time limit, and
limits on the number of members, arcs, routes and digits you accept.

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

## Costs that grow with the request

| Case | Measured | Grows with |
|---|---|---|
| Batch capacity with sealed rows | 10^6 rows: 1.27 GB peak memory with `seal=True` (the default; 3.73 GB before 0.1.1), 143 MB with `seal=False` | Rows × about 1.1 KB of sealed text, now held about once while crossing into Python. |

Geometry vertex names no longer have a crafted worst case: the name index uses the standard library's randomly keyed
hasher (before 0.1.1, 40,000 names chosen to collide took 2.8 s, against 0.04 s for ordinary names).
