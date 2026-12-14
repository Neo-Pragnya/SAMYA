# 7. Counting pieces: components and thresholds

This page counts how many separate groups a set of points forms when you join every pair that is close enough,
and how that count changes as "close enough" grows. SAMYA does the counting exactly, with decimal distances,
and reports the distances at which groups merge.

You need SAMYA installed ([page 2](../learn/02-first-run.md)). No mechanics is needed: this page is about
distances and groups. It belongs with the mechanics pages because a torn lattice ([page 6](06-elastic-experiment.md))
and a set of data points raise the same question: how many pieces are there?

## The words first

- A **distance graph** is a list of points (the **vertices**) and a list of pairs with a distance between them
  (the **edges**). Pairs that are not listed are never joined directly.
- A **threshold** is the largest distance you still call "close". At each threshold, every edge no longer than it
  joins its two ends.
- A **component** (or piece) is a group of vertices you can walk between using joined edges. The **component
  count** is how many such groups there are.
- The **comparison** says what "no longer than" means. **Inclusive** joins an edge when distance ≤ threshold
  (the default). **Strict** joins it only when distance < threshold.
- A **partition** lists the groups themselves, not just how many there are.
- A **level** is one distinct edge distance. After each level the count can only stay the same or drop.
- A **merge** happens when an edge joins two groups that were separate. **Persistence** records each merge as a
  pair (**birth**, **death**): a group is born at distance 0 and dies at the distance where it merges into
  another. Groups that never merge are **essential**.

## In one picture

![Six points p1 to p6 form two triangles with edges of length 1, joined by one bridge of length 4 from p3 to p4. Four panels show the same points at thresholds 0, 1, 3.99 and 4 under the inclusive comparison: 6 pieces, 2 pieces, 2 pieces and 1 piece. Under each panel the strict count is shown: 6, 6, 2, 2. Below: levels (distance to pieces) 0 to 6, 1 to 2, 4 to 1; persistence pairs (0, 1) times 4 and (0, 4) times 1; essential 1.](../assets/figures/mech-component-counts.svg)

At threshold 0 nothing is joined: six pieces. At 1 each triangle closes up: two pieces. At 3.99 the bridge of
length 4 is still too long: two pieces. At 4 it joins them: one piece.

## The script

[`examples/mechanics/component_counts.py`](../../examples/mechanics/component_counts.py) builds that graph,
counts it at four thresholds under both comparisons, then reads the merge history:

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

- `samya.Edge("p1", "p2", 1)` is one edge with distance 1. A distance is an integer or a decimal string such
  as `"3.99"`. A binary float such as `3.99` is refused, because it is not exactly 3.99.
- `samya.DistanceGraph("two-triangles", vertices, edges)` is the whole graph. The first argument is its name.
- `samya.ThresholdQuery(("0", "1", "3.99", "4"), comparison=comparison)` asks for counts at four thresholds.
  `ThresholdQuery` asks for the partitions by default (`partitions=True`); pass `partitions=False` to get only
  the counts.
- `samya.component_counts(graph, query)` returns a `ComponentCounts` result.
- The last part adds a `strength="50"` to every edge and counts again.

## Run it and read every line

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

| Line | Field | What it tells you |
|---|---|---|
| `threshold 0: 6 piece(s) {p1} ... {p6}` | `t.threshold`, `t.components`, `t.partition` | No edge is 0 long, so nothing joins. |
| `threshold 1: 2 piece(s) {p1,p2,p3} {p4,p5,p6}` (inclusive) | | The six edges of length 1 are ≤ 1, so each triangle is one piece. |
| `threshold 3.99: 2 piece(s)` | | 3.99 is compared exactly with 4: the bridge stays out. |
| `threshold 4: 1 piece(s)` (inclusive) | | 4 ≤ 4, so the bridge joins the triangles. |
| `threshold 1: 6 piece(s)` (strict) | | Under strict, an edge of length exactly 1 is not < 1, so nothing joins yet. |
| `threshold 4: 2 piece(s)` (strict) | | And the bridge of exactly 4 is not < 4. |
| `levels: [('0', 6), ('1', 2), ('4', 1)]` | `result.levels` | Before any edge: 6. After all edges of length 1: 2. After the edge of length 4: 1. Edges with the same distance form one level. |
| `merges: [('0', '1', 4), ('0', '4', 1)]` | `result.persistence` | Four groups were born at 0 and died at 1 (six points became two groups: four merges). One more died at 4. Each pair is (birth, death, multiplicity). |
| `pieces that never merge: 1` | `result.essential` | One group is left at the end and never dies. |
| `topology_sha256: 72cf…7b93` | `result.topology_sha256` | A digest of the sorted vertex names, the distance unit and the edges (name, name, distance). It does not depend on the order you list the edges in. |
| `with strengths added, same topology_sha256: True` | | Mechanical fields are checked, then ignored; the next section explains. |

The two comparisons give different answers only when a threshold is exactly equal to an edge distance. That is
why the distances must be exact: with binary floats, whether `3.99` equals a stored distance could depend on
rounding.

## Exact decimals

Every distance and threshold is an **exact decimal**: an integer such as `4`, or a string such as `"3.99"`. The
written form is an optional `-`, digits, and optionally a `.` followed by at least one digit. There is no
exponent, no leading `+`, and no `.5` or `5.`. At most 18 digits may follow the point (after trailing zeros are
dropped). Anything else raises `samya.ValidationError` with the code `validation.invalid_number`. The full rule
is in [component counts](../concepts/component-counts.md).

## Mechanical fields are ignored

An edge may carry `stiffness` and `strength`, so that the same edge list can describe a network of springs and a
distance graph. `component_counts` validates those fields and then leaves them out of the counting. The result
lists them in `mechanical_fields_ignored`. The last line of the output shows the effect: adding a strength of
50 to every edge leaves every count, and the `topology_sha256`, unchanged. Topology here is a separate question
from mechanics: which points are close, not which bonds would hold.

## Large graphs: columns

For graphs with many edges there is a second entry point that takes the edges as columns instead of objects:

<!-- not-run: signature only; see the concept page for the full description -->
```python
samya.component_counts_columns(a, b, distance, vertices, query)
```

`a[i]` and `b[i]` are vertex indices, `distance[i]` is an integer meaning `distance · 10^-distance_scale` (or a
list of decimal strings), and `vertices` is the vertex count or the list of names. The columns cross into the
core once. The sealed result is byte for byte the one `component_counts` gives for the same graph written as a
document. At most 2^25 (33,554,432) vertices are allowed this way; a larger count is refused with
`validation.domain` before anything is allocated. Details, and which array types are accepted, are in
[component counts](../concepts/component-counts.md#large-graphs-the-columnar-entry-point). How fast each entry
point is, including the sizes where it is slower than plain Python, is on [page 8](08-how-fast.md).

## What can go wrong

`component_counts` has no "status": a valid input always gives counts. What can fail is the input:

| Problem | Code | Message from a real call |
|---|---|---|
| A distance written as a Python float, `3.99` | `validation.invalid_number` | 3.99 is a binary float; write exact decimals as strings ("3.99") |
| A distance in another form, `"1e3"` | `validation.invalid_number` | `` `1e3` is not a decimal number such as "3.99" `` |
| The same pair listed twice | `validation.duplicate_id` | edges 0 and 1 join the same pair (p1, p2); give one distance per pair |
| An edge naming a vertex that is not in the list | `validation.unknown_reference` | `` unknown vertex `p3` `` |
| A column graph with more than 2^25 vertices | `validation.domain` | refused before anything is allocated |

Each error also has a `path`, for example `/graph/edges/0/distance`, that points at the field.

## Common mistakes

- **Writing `3.99` instead of `"3.99"`.** A Python float is a binary number close to 3.99, not 3.99. Write
  decimals as strings.
- **Forgetting which comparison you asked for.** At a threshold equal to an edge distance, inclusive and
  strict differ (6 against 2 pieces at threshold 1 here). Say which one you used when you report counts.
- **Expecting unlisted pairs to join.** Only listed edges join. Two points with no edge between them meet only
  through other points.
- **Reading strengths into the count.** A weak bond counts as joined if it is short enough. For which bonds
  hold under load, use the cascade of [page 5](05-network-fracture.md).

## Where this applies

Any time you have items and a measure of how far apart they are, and you want to know how many groups they form
at each scale: incidents that are close in time, sensors close in space, documents close in meaning, the pieces
of a torn lattice. The merge distances (levels and persistence) say at which scale the groups join, which is
often more useful than one count at one chosen threshold. Because the answer is exact and digested, two teams
running the same graph get the same counts and the same `topology_sha256`.

## What you learned

- A component count is the number of groups left after joining every listed pair no farther apart than the
  threshold.
- Inclusive joins at distance ≤ threshold, strict at distance < threshold; they differ only at exact ties.
- Distances are exact decimals, so ties are decided exactly.
- `levels` and `persistence` record where groups merge; `essential` counts the groups that never do.
- Mechanical fields are validated and ignored; the `topology_sha256` depends only on names, unit and edges.

## Next

[8. How fast, and when it is slower than plain Python](08-how-fast.md): the committed benchmark tables, read
honestly.
