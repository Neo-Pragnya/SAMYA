# Mechanics words

This page lists every term the mechanics pages use, in alphabetical order, each in one or two plain sentences
with a link to the page that explains it with a real example. Words written in `code` are field names or values
that SAMYA prints. The words of the capacity and logistics side (routes, demand, allocation, seal) are in the
[learning track's glossary](../learn/glossary.md); where a word has a second meaning there, the entry here says so.

| Term | Meaning | Explained in |
|---|---|---|
| **abstention** | A unit in a benchmark comparison with no candidate value. It stays in the population and in the coverage denominator; the win rate counts only the units compared. | [benchmark protocol](../concepts/benchmark-protocol.md) |
| **active member** | A member still present in a cascade round and carrying force. | [exact fracture](../concepts/exact-fracture.md) |
| **bandwidth** | The width, in metres, of the bump placed on each point when a density estimate is made. Narrow bandwidths show small clusters; wide ones blur them together. | [page 6](06-elastic-experiment.md#every-field-of-the-display) |
| **baseline** | The simple method a candidate is compared against in a benchmark. | [benchmark protocol](../concepts/benchmark-protocol.md) |
| **batch** (protocol) | In each round, remove every overloaded member at once. | [page 1](01-a-rope-of-strands.md#break-together-or-one-at-a-time) |
| **binary64** | The ordinary 64-bit floating-point number format. Network solves use it; the exact engine does not. | [page 3](03-bundle-to-network.md) |
| **bond** | One spring of a lattice. Bonds are named after their start node with a letter for the direction: `h`, `a` or `b` in a triangulated lattice. | [page 6](06-elastic-experiment.md#how-bonds-and-nodes-are-named) |
| **brittle** | Breaks without first stretching out or weakening: a member carries force up to its strength, then nothing. | [page 1](01-a-rope-of-strands.md) |
| **budget** | A limit on work: equilibrium solves, Newton iterations, inner linear steps, the digits of exact fractions, search nodes or logistics flow work. When it runs out the result is `resource_limited`. | [page 9](09-limits.md#every-budget-in-one-table) |
| **bundle** | Members side by side that all stretch by the same amount and share one load, like the strands of a rope. | [page 1](01-a-rope-of-strands.md) |
| **cable** | A member law that carries tension only. Pushed, a cable goes slack and carries nothing. | [page 3](03-bundle-to-network.md#three-member-laws) |
| **candidate** | The method being tested against a baseline in a benchmark. | [benchmark protocol](../concepts/benchmark-protocol.md) |
| **cap** | A fixed limit on input size, such as 580,400 bonds per generated lattice. Going over it is `validation.domain`. | [page 9](09-limits.md#caps-on-input-size) |
| **cascade** | The chain of rounds in which members break, the load is shared again by the members left, and more may break. | [page 1](01-a-rope-of-strands.md), [page 5](05-network-fracture.md) |
| **cold call** | The first call on a fresh model in a benchmark. It is slower than a warm call. | [page 8](08-how-fast.md) |
| **comparison** (inclusive or strict) | In component counts: inclusive joins an edge when distance ≤ threshold, strict when distance < threshold. | [page 7](07-counting-pieces.md) |
| **component** | A group of points (or a piece of a lattice) you can walk between along joined edges or unbroken bonds. | [page 7](07-counting-pieces.md) |
| **component count** | How many components there are at a threshold. | [page 7](07-counting-pieces.md) |
| **compression** | A member being pushed shorter. Its signed force is negative. | [page 3](03-bundle-to-network.md) |
| **connected components** | In an elastic run, how many pieces the lattice is in after its tears. | [page 6](06-elastic-experiment.md) |
| **controls** | Runs that switch off one ingredient of an experiment: zero crowding, then no fracture. They separate an effect from solver noise and plain stretching. | [page 6](06-elastic-experiment.md) |
| **converged** | A network solve's status when the largest leftover force on a free node is under the threshold and nothing is loose. | [page 4](04-solve-a-truss.md) |
| **convergence rule** | A network solve is balanced when the largest leftover force on a free node is at most `absolute_N + relative · reference_force_N`. | [page 3](03-bundle-to-network.md#the-tolerance-rule) |
| **coverage** | In a benchmark report, the fraction of the population that has a candidate value. | [benchmark protocol](../concepts/benchmark-protocol.md) |
| **crowding** | The static load in the elastic experiment that pushes the lattice apart where tracers are dense, pointing away from their centre of mass. | [page 6](06-elastic-experiment.md) |
| **dangling** | A member whose free end has no load and no other member. It can carry no force, so a cascade prunes it. | [page 5](05-network-fracture.md) |
| **density estimate** | A smooth surface made from a cloud of points by adding a bump at each point; high where the points are dense. | [page 6](06-elastic-experiment.md) |
| **digest** | A SHA-256 fingerprint of an input or a result, written as 64 hexadecimal characters, such as `input_sha256`, `result_sha256` or `run_id`. The same inputs give the same digest on every machine. | [page 2](02-first-fracture.md) |
| **display sensitivity** | The label on every elastic display: differences between bandwidths are a property of the display, not new evidence. | [page 6](06-elastic-experiment.md#every-field-of-the-display) |
| **duplicated vertex** | A lattice node on a tear, split into one copy per side so the two sides can move apart. | [page 6](06-elastic-experiment.md) |
| **edge** | A pair of points with a distance between them in a distance graph. | [page 7](07-counting-pieces.md) |
| **equal load sharing** | Members of the same stiffness in a bundle carry equal shares of the load. With different stiffnesses, shares are in proportion to stiffness. | [page 1](01-a-rope-of-strands.md), [load redistribution](../applications/load-redistribution.md) |
| **equilibrium** | Every force balanced. As a cascade state: the members left carry the load without any overload. | [page 1](01-a-rope-of-strands.md) |
| **essential** | In component counts, the number of components that never merge. | [page 7](07-counting-pieces.md) |
| **events** (record) | A record mode that keeps only each round's overloaded members and an `overloaded_count`. The smallest and fastest record. | [page 8](08-how-fast.md), [page 2](02-first-fracture.md#record-modes-full-summary-events) |
| **exact decimal** | A distance or value written as an integer or a decimal string such as `"3.99"`, never a binary float, so ties are decided exactly. | [page 7](07-counting-pieces.md#exact-decimals) |
| **exact fraction** | A number kept as a ratio of whole numbers, such as `48/5`. The exact engine computes with these, so its results are the same to the byte everywhere. | [page 1](01-a-rope-of-strands.md), [exact fracture](../concepts/exact-fracture.md) |
| **extension** | How much a member is stretched beyond its rest length, in metres. | [page 1](01-a-rope-of-strands.md) |
| **extension control** | Hold the stretch fixed, like a jack. After a break the survivors keep their forces and the supports carry less. | [page 1](01-a-rope-of-strands.md#hold-the-load-or-hold-the-stretch) |
| **force control** | Hold the load fixed, like a hanging weight. After a break the same load is shared by fewer members. | [page 1](01-a-rope-of-strands.md#hold-the-load-or-hold-the-stretch) |
| **fractured** | Broken because it was overloaded. Different from pruned. | [page 5](05-network-fracture.md) |
| **free node** | A node that is not a support, so the solver moves it to balance the forces. | [page 3](03-bundle-to-network.md) |
| **inverted triangle** | A lattice triangle turned inside out after the solve (signed area not positive). The manifest's rule decides whether that invalidates the run. | [page 6](06-elastic-experiment.md) |
| **joint** | Another word for a free node of a truss, such as `T`. | [page 3](03-bundle-to-network.md) |
| **lattice** | A regular network of springs generated from a few settings. Triangulated lattices have rows of nodes, every other row shifted half a spacing. | [page 6](06-elastic-experiment.md) |
| **law** | How a member responds to stretch: `spring` (both ways), `cable` (pull only) or `strut` (push only). | [page 3](03-bundle-to-network.md#three-member-laws) |
| **leakage** (temporal) | A feature recorded after a unit's cut-off, which would let a candidate see the future. | [benchmark protocol](../concepts/benchmark-protocol.md#temporal-leakage) |
| **ledger** | The conservation check in a fracture result: in force control, applied = carried + unmet in every round. | [page 2](02-first-fracture.md#the-ledger) |
| **level** | In component counts, one distinct edge distance and the count after it. | [page 7](07-counting-pieces.md) |
| **line search** | The step inside Newton's method that picks how far to move. If no step helps, the solve stops with `line_search_stalled`. | [page 9](09-limits.md) |
| **manifest** | The frozen description of one elastic experiment (or benchmark), fixed before anything runs. | [page 6](06-elastic-experiment.md) |
| **mechanism** | A node or part that can move at no cost because nothing holds it in some direction. A network solve then says `underdetermined`. | [page 3](03-bundle-to-network.md), [page 4](04-solve-a-truss.md) |
| **member** | One load-carrying piece: a strand, a bar, a cable, a bond. | [page 1](01-a-rope-of-strands.md) |
| **merge** | In component counts, an edge joining two groups that were separate. | [page 7](07-counting-pieces.md) |
| **mode** | A peak of a density estimate. The number of modes depends on the bandwidth. | [page 6](06-elastic-experiment.md) |
| **model** | What exists: the members, their stiffnesses and strengths, and for a network the nodes and supports. On the capacity side a model holds routes and shared limits ([glossary](../learn/glossary.md)). | [page 1](01-a-rope-of-strands.md) |
| **network** | Members joined at nodes in one, two or three dimensions, such as a truss or a lattice. | [page 3](03-bundle-to-network.md) |
| **newton** (N) | The unit of force. About the weight of a 100 g apple. | [page 1](01-a-rope-of-strands.md) |
| **Newton's method** | The network solver's way of finding equilibrium: repeated steps, each from a straight-line approximation, until the leftover force is under the threshold. | [page 4](04-solve-a-truss.md#how-the-solver-gets-there) |
| **no_load_path** | Nothing connects the load to a support: every member broke, or a loaded piece has no support. | [page 1](01-a-rope-of-strands.md), [page 5](05-network-fracture.md) |
| **node** | A point where members meet. Generated lattices name nodes `n<row>_<column>`. Not the same as a search node of the multi-route search ([glossary](../learn/glossary.md)). | [page 3](03-bundle-to-network.md) |
| **overload rule** | When a member counts as overloaded: `strict` (force above strength) or `inclusive` (force at or above strength). | [exact fracture](../concepts/exact-fracture.md) |
| **overloaded** | Carrying more than its strength allows, under the overload rule. Overloaded members break in the round. | [page 1](01-a-rope-of-strands.md) |
| **parallel** | Side by side, all stretching the same amount. | [page 1](01-a-rope-of-strands.md) |
| **partition** | The groups themselves at a threshold, not just how many there are. | [page 7](07-counting-pieces.md) |
| **persistence** | The record of merges as (birth, death, multiplicity): groups born at 0 and the distance at which they merge. | [page 7](07-counting-pieces.md) |
| **prescribed displacement** | A node moved by a set amount instead of loaded. | [page 3](03-bundle-to-network.md) |
| **protocol** | How a cascade removes overloaded members: `batch` (all at once) or `sequential_largest_overload` (one at a time). | [page 1](01-a-rope-of-strands.md#break-together-or-one-at-a-time) |
| **pruned** | Taken out of a network cascade because it can carry no force (dangling, or part of an unloaded piece with no support). Not broken. | [page 5](05-network-fracture.md) |
| **quasi-static** | The load changes slowly enough that nothing swings, bounces or recoils when a member snaps. | [page 2](02-first-fracture.md) |
| **reaction** | The force the supports push back with. At equilibrium it equals the load carried. | [page 1](01-a-rope-of-strands.md) |
| **record mode** | How much of each cascade round is written out: `full`, `summary` or `events`. | [page 2](02-first-fracture.md#record-modes-full-summary-events) |
| **residual** | The leftover, unbalanced force on a node. Zero means balanced; a solve stops when it is under the threshold. | [page 3](03-bundle-to-network.md) |
| **resource_limited** | A budget ran out before SAMYA could decide. A status, not an error: nothing past the stop is claimed. The capacity and logistics meanings are in the [glossary](../learn/glossary.md). | [page 9](09-limits.md) |
| **rest length** | The length of a network member when it carries no force. | [page 3](03-bundle-to-network.md) |
| **round** | One step of a cascade: share the load, find the overloaded members, remove them. | [page 1](01-a-rope-of-strands.md) |
| **run_id** | The digest that names an elastic run: its manifest together with the solver version. | [page 6](06-elastic-experiment.md) |
| **scenario** | What happens to a model: the load or stretch, and the rules of the cascade or solve. On the capacity side, the outage or shipment ([glossary](../learn/glossary.md)). | [page 1](01-a-rope-of-strands.md) |
| **sequential** (protocol) | `sequential_largest_overload`: in each round, remove only the member with the largest overload (smallest ID on ties). | [page 1](01-a-rope-of-strands.md#break-together-or-one-at-a-time) |
| **signed force** | A member's force with a sign: positive in tension (pulling), negative in compression (pushing). | [page 4](04-solve-a-truss.md) |
| **speed-up** | Plain-Python time divided by SAMYA's time. Below 1.00x SAMYA is slower. | [page 8](08-how-fast.md) |
| **spring** | A member law that carries both tension and compression. | [page 3](03-bundle-to-network.md#three-member-laws) |
| **stiffness** | Force per metre of stretch, in N/m. Stiffer members take a larger share of a shared load. | [page 1](01-a-rope-of-strands.md) |
| **stop reason** | Which limit ended a network solve: `residual_within_tolerance`, `iteration_budget_exhausted`, `line_search_stalled` or `non_finite_values`. | [page 9](09-limits.md#every-budget-in-one-table) |
| **strength** | The force a member can carry before it breaks, in newtons. | [page 1](01-a-rope-of-strands.md) |
| **strut** | A member law that carries compression only. Pulled, a strut carries nothing. | [page 3](03-bundle-to-network.md#three-member-laws) |
| **support** | A node held in place. The supports carry the load in the end. | [page 3](03-bundle-to-network.md) |
| **tear** | A line of broken bonds in a lattice. Nodes on it are duplicated. | [page 6](06-elastic-experiment.md) |
| **tension** | A member being pulled longer. Its signed force is positive. | [page 3](03-bundle-to-network.md) |
| **threshold** | In component counts, the largest distance still called close. In a network solve, the convergence threshold. | [page 7](07-counting-pieces.md), [page 3](03-bundle-to-network.md#the-tolerance-rule) |
| **threshold band** | In a network cascade, a member within `threshold_band_N` of its strength counts as exactly at it, because floating-point forces are never exact. | [page 5](05-network-fracture.md#close-to-the-strength-the-threshold-band) |
| **topology_sha256** | The digest of a distance graph's vertex names, unit and edges. Mechanical fields do not change it. | [page 7](07-counting-pieces.md#mechanical-fields-are-ignored) |
| **tracer** | One sample point carried on a lattice. It keeps its triangle and moves with it. | [page 6](06-elastic-experiment.md) |
| **truss** | A network of straight members joined at pin joints, such as the two-bar truss. | [page 4](04-solve-a-truss.md) |
| **underdetermined** | A network solve's status when a part has no support and no load, or a node can move freely: the answer is not unique. | [page 4](04-solve-a-truss.md), [page 5](05-network-fracture.md) |
| **unsupported part** | A connected piece of a network with no support and no load. A cascade prunes it. | [page 5](05-network-fracture.md) |
| **valid, valid_with_recovery, invalid** | The statuses of an elastic run: usable; usable with some tracers left out; not to be read. | [page 6](06-elastic-experiment.md#statuses-and-what-each-asks-you-to-do) |
| **warm call** | A repeated call in a benchmark; the best of several is kept. | [page 8](08-how-fast.md) |
| **warm start** | Each cascade round's solve starts from the previous round's positions. | [network fracture](../concepts/network-fracture.md) |
| **win rate** | In a benchmark report, wins divided by the units compared. The rate over the whole population is `counts.wins / counts.population`. | [benchmark protocol](../concepts/benchmark-protocol.md) |
| **working force** | The force compared with strength in a network cascade: `T` for cables, `−T` for struts, and the size of `T` (ignoring its sign) for springs. | [page 5](05-network-fracture.md) |
