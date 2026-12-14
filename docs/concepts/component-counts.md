# Component counts of a distance graph

`component_counts` counts how many connected groups a set of items forms when you join every pair closer than a
threshold. It also reports at which distances groups merge (0-dimensional persistence).

In plain words: you give a list of items and the distances between pairs of them, and a distance limit (the
**threshold**). Two items are joined when they are at most that far apart; joined items form one piece (a
**component**), and anything joined to a member of a piece is in that piece too. The answer is how many pieces
there are at each threshold, and at which distances pieces merge as the threshold grows. This page is the
reference; [counting pieces](../mechanics/07-counting-pieces.md) is the beginner version.

## In one picture

![Six points in two triangles, p1 p2 p3 and p4 p5 p6, with edges of length 1 inside each triangle and one bridge of length 4 from p3 to p4, shown at four thresholds under the inclusive comparison. At threshold 0 there are 6 pieces (strict: 6); at threshold 1 the triangles close, 2 pieces (strict: 6); at 3.99 still 2 pieces (strict: 2); at 4 the bridge joins them, 1 piece (strict: 2). Levels: distance 0 gives 6 pieces, 1 gives 2, 4 gives 1. Persistence pairs (birth 0, death 1) four times and (0, 4) once; 1 essential piece.](../assets/figures/mech-component-counts.svg)

The words used below:

- A **vertex** is one item; an **edge** is a listed pair with its **distance**. A **distance graph** is the set
  of both.
- A **level** is the piece count just after one distinct edge distance has been added.
- **Persistence** records each merge as a pair: the piece was **born** at distance 0 and **died** (merged into
  another) at the merge distance. Pieces that never merge are **essential**.

## Input

A `samya.distance-graph/1` lists vertices and undirected edges with **exact decimal** distances (an integer or
a decimal string such as `"3.99"`; binary floats are refused). A decimal is written as an optional `-`, digits, and an optional `.` followed by at least one digit (no
exponent, no leading `+`, no `.5` or `5.`), with at most 18 digits after the point once trailing zeros are dropped, and
the digits without the point (leading zeros dropped) below 10^20; anything else is `validation.invalid_number`. Pairs that are not listed are
not joined directly. Each pair may appear only once.

Edges may also carry `stiffness` and `strength`. These mechanical fields are validated and then ignored:
topology is a separate projection from any mechanical model, and the result names them in
`mechanical_fields_ignored`. Changing only a strength leaves every count and the `topology_sha256` unchanged.

A `samya.threshold-query/1` gives the thresholds and the comparison:

- `inclusive` (the default): an edge joins its ends when distance ≤ threshold;
- `strict`: when distance < threshold.

With `partitions: true` each threshold also lists its groups (sorted vertex names, groups ordered by their
first member).

## Output

- `thresholds`: for each requested threshold (in the order given), the number of components and the
  partition if requested.
- `levels`: the count after each distinct edge distance, starting from level 0. Tied distances form one
  level.
- `persistence`: dimension 0. `pairs` are (birth `"0"`, death = the merge distance, `multiplicity`), and
  `essential` is the number of components that never merge.
- `topology_sha256`: a digest of the sorted vertex names, the distance unit and the edge list
  (name, name, distance). It is independent of edge order and of mechanical fields.

Counts depend only on the graph up to relabeling. Renaming vertices by a bijection gives the same counts and
the same partitions, renamed.

## Algorithm

The edges are sorted by distance once. Union-find (union by size, path halving) then sweeps the levels and the
requested thresholds. The cost is O(E log E) for the sort plus near-linear unions.

## Large graphs: the columnar entry point

`samya.component_counts_columns(a, b, distance, vertices, query)` takes the edges as columns: `a[i]` and
`b[i]` are vertex indices, `distance[i]` is an integer meaning `d · 10^-distance_scale` (or a list of decimal
strings), and `vertices` is the vertex count or the list of names. Integer columns can be `array.array("q")`,
NumPy `int64`/`int32` arrays, packed little-endian int64 `bytes`, or lists. The columns cross into the core once
and the GIL is released while it works. A graph given as columns has at most 2^25 (33,554,432) vertices; a larger
count is `validation.domain`, refused before anything is allocated.

The call stands for the `samya.distance-graph/1` document with the vertex names in index order (`"0"`, `"1"`, …
when only a count is given) and one edge per row; its sealed result is byte-identical to `component_counts` on
that document, digests included (tested on random graphs). Passing only thresholds sets `partitions=False`.

Edges are validated in parallel and the first problem in row order is reported, under `/columns/<column>/<row>`.
Measured speeds, including the sizes where the call is still slower than a bare Python union-find, are in
`benchmarks/boundary-results.md`.

## Example

Two triangles with unit edges are joined by one bridge of length 4. Under the inclusive comparison the counts
at thresholds 0, 1, 3.99 and 4 are 6, 2, 2 and 1. Under the strict comparison a threshold of exactly 1 would
give 6, because no edge is strictly shorter than 1.

The checked script, [`examples/mechanics/component_counts.py`](../../examples/mechanics/component_counts.py):

<!-- include: examples/mechanics/component_counts.py -->
```python
"""Count the pieces: two triangles of points joined by one long bridge, seen at four distance thresholds.

Six points p1..p6. Within each triangle (p1 p2 p3 and p4 p5 p6) the three edges are 1 apart; a single bridge
of length 4 joins p3 to p4. Two points count as joined when the edge between them is at most the threshold.
Distances are exact decimals (integers or decimal text), never binary floats.

    python component_counts.py
"""

import samya

edges = (
    samya.Edge("p1", "p2", 1),
    samya.Edge("p2", "p3", 1),
    samya.Edge("p1", "p3", 1),
    samya.Edge("p4", "p5", 1),
    samya.Edge("p5", "p6", 1),
    samya.Edge("p4", "p6", 1),
    samya.Edge("p3", "p4", 4),
)
graph = samya.DistanceGraph("two-triangles", ("p1", "p2", "p3", "p4", "p5", "p6"), edges)

for comparison in ("inclusive", "strict"):
    query = samya.ThresholdQuery(("0", "1", "3.99", "4"), comparison=comparison)
    result = samya.component_counts(graph, query)
    print(
        f"{comparison} (an edge joins when distance {'<=' if comparison == 'inclusive' else '<'} threshold):"
    )
    for t in result.thresholds:
        groups = " ".join("{" + ",".join(g) + "}" for g in t.partition or ())
        print(f"  threshold {t.threshold:>4}: {t.components} piece(s)  {groups}")

result = samya.component_counts(graph, samya.ThresholdQuery(("4",)))
print("levels (distance, pieces after it):", [(d, n) for d, n in result.levels])
print(
    "merges (birth, death, how many):",
    [(p.birth, p.death, p.multiplicity) for p in result.persistence],
)
print("pieces that never merge:", result.essential)
print("topology_sha256:", result.topology_sha256)

# Mechanical fields (stiffness, strength) are checked, then left out of the counting.
strong = tuple(samya.Edge(e.a, e.b, e.distance, strength="50") for e in edges)
again = samya.component_counts(
    samya.DistanceGraph("two-triangles", graph.vertices, strong), samya.ThresholdQuery(("4",))
)
print(
    "with strengths added, same topology_sha256:", again.topology_sha256 == result.topology_sha256
)
```

<!-- include: examples/mechanics/expected/component_counts.txt -->
```text
inclusive (an edge joins when distance <= threshold):
  threshold    0: 6 piece(s)  {p1} {p2} {p3} {p4} {p5} {p6}
  threshold    1: 2 piece(s)  {p1,p2,p3} {p4,p5,p6}
  threshold 3.99: 2 piece(s)  {p1,p2,p3} {p4,p5,p6}
  threshold    4: 1 piece(s)  {p1,p2,p3,p4,p5,p6}
strict (an edge joins when distance < threshold):
  threshold    0: 6 piece(s)  {p1} {p2} {p3} {p4} {p5} {p6}
  threshold    1: 6 piece(s)  {p1} {p2} {p3} {p4} {p5} {p6}
  threshold 3.99: 2 piece(s)  {p1,p2,p3} {p4,p5,p6}
  threshold    4: 2 piece(s)  {p1,p2,p3} {p4,p5,p6}
levels (distance, pieces after it): [('0', 6), ('1', 2), ('4', 1)]
merges (birth, death, how many): [('0', '1', 4), ('0', '4', 1)]
pieces that never merge: 1
topology_sha256: 72cfc11ef63bbe6e2a0f422d58024aa1c43313b9437ef7fa2eb98c81a6607b93
with strengths added, same topology_sha256: True
```

Reading it:

- `thresholds`: under `inclusive` the counts are 6, 2, 2, 1; under `strict` 6, 6, 2, 2. At threshold 4 the
  bridge has distance exactly 4, so `inclusive` joins it and `strict` does not.
- `levels`: `('0', 6)` is the start; after distance 1 there are 2 pieces; after distance 4 there is 1.
- `persistence`: four merges at distance 1 (`multiplicity` 4: six points become two pieces) and one at 4.
  `essential` is 1: one piece never merges, because nothing is left to merge with.
- `topology_sha256`: the digest of the vertices, unit and edges. Adding a `strength` to every edge leaves it
  unchanged (the last line), because mechanical fields are left out of the counting.

## Common mistakes

- **A binary float as a distance** (`0.1`): refused with `validation.invalid_number`. Write `"0.1"`.
- **Expecting unlisted pairs to join.** Only listed edges join; there is no geometry behind the graph.
- **Using `strict` and a threshold equal to an edge distance.** That edge does not join; choose the comparison
  on purpose.
- **Listing the same pair twice** (in either order): refused with `validation.duplicate_id`.

## Where this applies

Clustering by a distance cut-off (single linkage), finding which sensors, sites or records are within reach of
each other, checking at which scale a point cloud becomes one piece, and reading the topology of a lattice apart
from its mechanics: the same edges with strengths give the same counts.

## What you learned

- Components at a threshold, levels at each distinct distance and 0-dimensional persistence come from one sort
  and a union-find sweep.
- `inclusive` joins at distance ≤ threshold, `strict` at distance < threshold.
- Distances are exact decimals; mechanical fields are checked and then ignored, and the digest does not see them.

## Next

- [Benchmark protocol](benchmark-protocol.md): the other analysis tool in this area.
- [Exact fracture](exact-fracture.md): the mechanics this projection leaves out.
