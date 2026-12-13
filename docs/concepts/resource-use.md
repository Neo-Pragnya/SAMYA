# Resource use

SAMYA checks every input for validity, and it caps the inputs whose size a few bytes of request could blow up.
It does not put a time or memory budget on every solver. If your program passes untrusted input to SAMYA, set your
own limits as well: a process memory limit, a time limit, and limits on the number of members, arcs, routes and
digits you accept.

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

## Costs with no budget

| Case | Measured | Grows with |
|---|---|---|
| Exact parallel fracture with long rational inputs | 4000-digit stiffness denominators: 5 members 0.18 s, 10 members 1.2 s, 20 members 8.4 s, 50 members 115 s (20 MB result) | Members × digits per member: the common denominators are least common multiples over all members. |
| Logistics (min-cost max-flow) | N unit-capacity arcs into one facility: 2,000 arcs 0.4 s, 20,000 arcs 52 s | Roughly N²: one shortest-path search per augmenting path. |
| Multi-route search with costs | two routes with different costs: 2·D + 2 search nodes for demand D; D = 10^6 exhausts the default budget of 10^6 nodes and returns `resource_limited` (with equal bounds) | Demand. Without costs the same problem takes 3 nodes. |
| Batch capacity with sealed rows | 10^6 rows: 3.7 GB peak memory with `seal=True` (the default), 139 MB with `seal=False` | Rows × about 1.1 KB of sealed text, held more than once while crossing into Python. |
| Geometry with crafted vertex names | 40,000 names chosen to collide in the name table: 2.8 s, against 0.04 s for ordinary names | Quadratic in colliding names. |

The multi-route search has a node budget (`max_search_nodes`, default 10^6) and the network solvers have
iteration and solve budgets. When a budget runs out, the result is `resource_limited`; it is not an error.
