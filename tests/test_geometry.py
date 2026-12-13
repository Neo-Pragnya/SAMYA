"""SAM-GEOMETRY through the public API: component counts and persistence of a distance graph."""

from __future__ import annotations

import random
from decimal import Decimal
from typing import Any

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


# Columnar entry point ----------------------------------------------------------------------------------------


def _graph_case(n: int, seed: int) -> tuple[list[int], list[int], list[int]]:
    rng = random.Random(seed)
    pairs: set[tuple[int, int]] = set()
    while len(pairs) < min(2 * n, n * (n - 1) // 2):
        x, y = rng.randrange(n), rng.randrange(n)
        if x != y:
            pairs.add((min(x, y), max(x, y)))
    ordered = sorted(pairs)
    rng.shuffle(ordered)
    return [p[0] for p in ordered], [p[1] for p in ordered], [rng.randint(0, 50) for _ in ordered]


def test_columns_give_the_same_bytes_as_the_document_path() -> None:
    """Columns from lists, array buffers and packed bytes give exactly the document path's sealed result."""
    import array

    a, b, d = _graph_case(30, seed=3)
    names = [f"n{(7 * i) % 31:02d}" for i in range(30)]
    query = ThresholdQuery((0, "10.5", 25, 51), partitions=True, query_id="q")
    for scale in (0, 2):
        dist: list[int | str] = [
            x if scale == 0 else str(Decimal(x).scaleb(-scale).normalize()) for x in d
        ]
        for vertex_names in (None, names):
            labels = vertex_names or [str(i) for i in range(30)]
            graph = DistanceGraph(
                "cols",
                tuple(labels),
                tuple(Edge(labels[x], labels[y], z) for x, y, z in zip(a, b, dist, strict=True)),
                distance_unit="km",
            )
            reference = samya.component_counts(graph, query)
            vertices: int | list[str] = 30 if vertex_names is None else vertex_names
            for cols in (
                (a, b, d),
                (array.array("q", a), array.array("q", b), array.array("q", d)),
                (array.array("i", a), array.array("i", b), array.array("i", d)),
                (
                    array.array("q", a).tobytes(),
                    array.array("q", b).tobytes(),
                    array.array("q", d).tobytes(),
                ),
            ):
                ca, cb, cd = cols
                r = samya.component_counts_columns(
                    ca,
                    cb,
                    cd,
                    vertices,
                    query,
                    distance_scale=scale,
                    graph_id="cols",
                    distance_unit="km",
                )
                assert r.to_json() == reference.to_json()
                assert r.result_sha256 == reference.result_sha256
    # Decimal strings are kept as given in the equivalent document.
    texts = [f"{x}.50" for x in d]
    graph = DistanceGraph(
        "cols",
        tuple(str(i) for i in range(30)),
        tuple(Edge(str(x), str(y), z) for x, y, z in zip(a, b, texts, strict=True)),
    )
    r = samya.component_counts_columns(a, b, texts, 30, (1, 20), graph_id="cols")
    assert (
        r.to_json()
        == samya.component_counts(graph, ThresholdQuery((1, 20), partitions=False)).to_json()
    )
    assert (
        r.counts()
        == samya.component_counts_columns(
            tuple(a), tuple(b), [Decimal(t) for t in texts], 30, (1, 20), graph_id="cols"
        ).counts()
    )


def test_columns_reject_bad_input_with_typed_errors() -> None:
    """Out-of-range indices, self-loops, repeated pairs, negative distances and ragged columns are ValidationErrors."""
    ok = ([0, 1], [1, 2], [1, 2])
    assert samya.component_counts_columns(*ok, 3, (1,)).counts() == (2,)
    cases: list[tuple[tuple[list[Any], list[Any], list[Any]], int | list[str], str, str]] = [
        (([0, 1], [1, 3], [1, 2]), 3, "validation.unknown_reference", "/columns/b/1"),
        (([0, 1], [1, 1], [1, 2]), 3, "validation.domain", "/columns/1"),
        (([0, 1], [1, 0], [1, 2]), 3, "validation.duplicate_id", "/columns/rows/1"),
        (([0, 1], [1, 2], [1, -2]), 3, "validation.negative_quantity", "/columns/distance/1"),
        (([0, 1], [1], [1, 2]), 3, "validation.field", "/columns/b"),
        (([0, 1], [1, 2], ["1", "2e1"]), 3, "validation.invalid_number", "/columns/distance/1"),
        (
            ([0, 1], [1, 2], [1, 2]),
            ["x", "y", "x"],
            "validation.duplicate_id",
            "/columns/vertices/2",
        ),
        (([0, True], [1, 2], [1, 2]), 3, "validation.field", "/columns/a"),
        (([0, 1], [1, 2], [1, 2]), 0, "validation.domain", "/columns/vertices"),
    ]
    for (ca, cb, cd), vertices, code, path in cases:
        with pytest.raises(samya.ValidationError) as e:
            samya.component_counts_columns(ca, cb, cd, vertices, (1,))
        assert (e.value.code, e.value.path) == (code, path), (ca, cb, cd)
    with pytest.raises(samya.ValidationError):
        samya.component_counts_columns(b"\x00" * 7, [1], [1], 2, (1,))
    with pytest.raises(samya.ValidationError):
        samya.component_counts_columns(object(), [1], [1], 2, (1,))
    with pytest.raises(samya.ValidationError):
        samya.component_counts_columns([0], [1], [1], 2, (1,), distance_scale=19)


@pytest.mark.parametrize("vertices", [2**62, 2**64 - 1, 10**12])
def test_columns_vertex_count_above_cap_is_validation_error(vertices: int) -> None:
    """A bare vertex count is capped before anything is allocated (it used to panic or allocate terabytes)."""
    with pytest.raises(samya.ValidationError) as exc:
        samya.component_counts_columns([0], [0], [1], vertices, ["1"])
    assert exc.value.code == "validation.domain"
