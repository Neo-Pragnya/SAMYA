# Component counts of a distance graph

`component_counts` counts how many connected groups a set of items forms when you join every pair closer than a
threshold. It also reports at which distances groups merge (0-dimensional persistence).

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
