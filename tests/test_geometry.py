"""SAM-GEOMETRY through the public API: component counts and persistence of a distance graph."""

from __future__ import annotations

import random
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import samya
from samya import DistanceGraph, Edge, ThresholdQuery

LABELS = ("A", "B", "C", "D", "E", "F")


def six(bridge_strength: str = "5", labels: tuple[str, ...] = LABELS) -> DistanceGraph:
    """Two unit-distance triangles ABC and DEF joined by the bridge CD of distance 4."""
    a, b, c, d, e, f = labels
    tri = [(a, b), (b, c), (c, a), (d, e), (e, f), (f, d)]
    edges = tuple(Edge(x, y, 1, stiffness="10", strength="5") for x, y in tri)
    bridge = Edge(c, d, 4, id="bridge", stiffness="10", strength=bridge_strength)
    return DistanceGraph("six-node", tuple(labels), (*edges, bridge))


def test_geometry_ac01_counts_six_two_one() -> None:
    """SAM-GEOMETRY-AC01: unit triangle edges and a bridge of 4, inclusive: counts at 0, 1, 4 are 6, 2, 1.

    Not proven: higher-dimensional features (only 0-dimensional connectivity is computed).
    """
    r = samya.component_counts(six(), ThresholdQuery(("0", "1", "4")))
    assert r.counts() == (6, 2, 1)
    assert r.thresholds[1].partition == (("A", "B", "C"), ("D", "E", "F"))
    assert r.levels == (("0", 6), ("1", 2), ("4", 1))
    assert r.persistence == (
        samya.PersistencePair("0", "1", 4),
        samya.PersistencePair("0", "4", 1),
    )
    assert r.essential == 1


def test_geometry_ac02_just_below_the_bridge() -> None:
    """SAM-GEOMETRY-AC02: at 3.99 (exact decimal) the count is still 2; strict comparison at 4 is also 2.

    Not proven: approximate or unknown distances (every distance must be an exact decimal).
    """
    r = samya.component_counts(six(), ThresholdQuery(("3.99", Decimal("3.999999999999999999"))))
    assert r.counts() == (2, 2)
    strict = samya.component_counts(six(), ThresholdQuery((4,), comparison="strict"))
    assert strict.counts() == (2,)
    with pytest.raises(samya.ValidationError) as exc:
        samya.component_counts(six(), ThresholdQuery((3.99,)))  # type: ignore[arg-type]
    assert exc.value.code == "validation.invalid_number"


def test_geometry_ac03_strength_only_change_leaves_topology() -> None:
    """SAM-GEOMETRY-AC03: changing only the bridge's breaking strength leaves every count unchanged.

    Not proven: anything about the mechanical rupture history (that is a separate projection).
    """
    q = ThresholdQuery(("0", "1", "4"))
    weak, strong = samya.component_counts(six("5"), q), samya.component_counts(six("500"), q)
    assert weak.counts() == strong.counts() == (6, 2, 1)
    assert weak.thresholds == strong.thresholds
    assert weak.topology_sha256 == strong.topology_sha256
    assert weak.input_sha256 != strong.input_sha256


def test_geometry_ac04_relabeling_invariance() -> None:
    """SAM-GEOMETRY-AC04: under a bijective relabeling, partitions agree up to the relabeling.

    Not proven: invariance under changes of the distance values themselves.
    """
    mapping = dict(zip(LABELS, ("v5", "v3", "v0", "v4", "v1", "v2"), strict=True))
    q = ThresholdQuery(("0", "1", "3.99", "4"))
    a = samya.component_counts(six(), q)
    b = samya.component_counts(six(labels=tuple(mapping[x] for x in LABELS)), q)
    assert a.counts() == b.counts()
    assert a.persistence == b.persistence
    for ta, tb in zip(a.thresholds, b.thresholds, strict=True):
        assert ta.partition is not None and tb.partition is not None
        mapped = sorted(tuple(sorted(mapping[v] for v in group)) for group in ta.partition)
        assert tuple(mapped) == tb.partition


def test_edge_order_does_not_matter() -> None:
    """Listing edges in another order gives the same result digest."""
    g = six()
    shuffled = DistanceGraph(g.graph_id, g.vertices, tuple(reversed(g.edges)))
    q = ThresholdQuery(("1",))
    assert (
        samya.component_counts(g, q).topology_sha256
        == samya.component_counts(shuffled, q).topology_sha256
    )


def test_geometry_validation() -> None:
    bad = DistanceGraph("g", ("A", "B"), (Edge("A", "A", 1),))
    dup = DistanceGraph("g", ("A", "B"), (Edge("A", "B", 1), Edge("B", "A", 2)))
    ghost = DistanceGraph("g", ("A",), (Edge("A", "Z", 1),))
    for g, code in [
        (bad, "validation.domain"),
        (dup, "validation.duplicate_id"),
        (ghost, "validation.unknown_reference"),
    ]:
        with pytest.raises(samya.ValidationError) as exc:
            samya.component_counts(g, ThresholdQuery(("1",)))
        assert exc.value.code == code


def _components(n: int, edges: list[tuple[int, int, int]], t: int) -> int:
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            x = parent[x]
        return x

    for a, b, d in edges:
        if d <= t:
            parent[find(a)] = find(b)
    return len({find(x) for x in range(n)})


@settings(max_examples=50, deadline=None)
@given(st.integers(1, 8), st.data())
def test_counts_property_against_reference(n: int, data: st.DataObject) -> None:
    """Random graphs: counts at every threshold equal a direct reference union-find."""
    pairs = [(a, b) for a in range(n) for b in range(a + 1, n)]
    chosen = data.draw(st.lists(st.sampled_from(pairs), unique=True)) if pairs else []
    edges = [(a, b, data.draw(st.integers(0, 6))) for a, b in chosen]
    g = DistanceGraph(
        "rand",
        tuple(f"n{i}" for i in range(n)),
        tuple(Edge(f"n{a}", f"n{b}", d) for a, b, d in edges),
    )
    thresholds = tuple(range(7))
    r = samya.component_counts(g, ThresholdQuery(thresholds, partitions=False))
    assert r.counts() == tuple(_components(n, edges, t) for t in thresholds)
    rng = random.Random(n)
    perm = list(range(n))
    rng.shuffle(perm)
    relabeled = DistanceGraph(
        "rand",
        tuple(f"m{perm[i]}" for i in range(n)),
        tuple(Edge(f"m{perm[a]}", f"m{perm[b]}", d) for a, b, d in edges),
    )
    assert samya.component_counts(relabeled, ThresholdQuery(thresholds)).counts() == r.counts()
