# Component counts of a distance graph

`component_counts` counts how many connected groups a set of items forms when you join every pair closer than a
threshold. It also reports at which distances groups merge (0-dimensional persistence).

## Input

A `samya.distance-graph/1` lists vertices and undirected edges with **exact decimal** distances (an integer or
a decimal string such as `"3.99"`; binary floats are refused). Pairs that are not listed are not joined
directly. Each pair may appear only once.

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

## Example

Two triangles with unit edges are joined by one bridge of length 4. Under the inclusive comparison the counts
at thresholds 0, 1, 3.99 and 4 are 6, 2, 2 and 1. Under the strict comparison a threshold of exactly 1 would
give 6, because no edge is strictly shorter than 1.
