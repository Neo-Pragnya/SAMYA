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
