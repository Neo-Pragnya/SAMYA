"""Component counts: six points joining into pieces as the distance threshold grows.

Counts, partitions, levels and merges come from ``samya.component_counts`` on the two-triangles graph of
examples/mechanics/component_counts.py. Point positions are a drawing choice (the graph has distances, not
coordinates); the edge lengths in the drawing are only roughly to scale.
"""

from __future__ import annotations

from cases import require
from mech_cases import two_triangles
from registry import figure
from svgkit import PALETTE as P
from svgkit import Figure

import samya

#: Where each point is drawn (layout only).
LAYOUT = {
    "p1": (0.0, 1.0),
    "p2": (0.0, 0.0),
    "p3": (0.87, 0.5),
    "p4": (4.87, 0.5),
    "p5": (5.74, 1.0),
    "p6": (5.74, 0.0),
}
GROUP_COLORS = (
    P["verdigris"],
    P["indigo"],
    P["saffron"],
    P["carmine"],
    P["graphite"],
    P["saffron_ink"],
)
THRESHOLDS = ("0", "1", "3.99", "4")


@figure("mech-component-counts")
def component_counts() -> str:
    graph = two_triangles()
    r = samya.component_counts(graph, samya.ThresholdQuery(THRESHOLDS))
    require(r.counts() == (6, 2, 2, 1), "counts 6, 2, 2, 1")
    strict = samya.component_counts(graph, samya.ThresholdQuery(THRESHOLDS, comparison="strict"))
    fig = Figure(
        "mech-component-counts",
        "Component counts of six points at four thresholds: 6, 2, 2 and 1 pieces",
        "Two triangles of points (edges of length 1) are joined by one bridge of length 4. Joining every "
        "edge whose distance is at most the threshold gives "
        + ", ".join(f"{t.components} piece(s) at {t.threshold}" for t in r.thresholds)
        + ". With the strict comparison (distance less than the threshold) the counts are "
        + ", ".join(str(c) for c in strict.counts())
        + f". The pieces merge at distances 1 (four merges) and 4 (one merge); {r.essential} piece never "
        "merges.",
        width=1100,
        height=470,
        total=14.0,
        hold=4.0,
    )
    fig.heading(
        "Counting pieces: join every pair closer than the threshold",
        "two-triangles: edges p1-p2, p2-p3, p1-p3, p4-p5, p5-p6, p4-p6 of length 1; one bridge p3-p4 of "
        "length 4; inclusive (distance ≤ threshold)",
    )
    scale = 40.0
    for k, t in enumerate(r.thresholds):
        px = 30.0 + k * 264.0
        t0 = 0.6 + k * 2.2
        thr = float(t.threshold)

        def at(name: str, px: float = px) -> tuple[float, float]:
            x, y = LAYOUT[name]
            return px + 16 + x * scale, 250 - y * scale

        group_of = {v: i for i, g in enumerate(t.partition or ()) for v in g}
        with fig.group(f"k{k}"):
            fig.rect(px, 96, 250, 290, fill=P["surface"], stroke=P["line"], rx=12)
            fig.text(px + 16, 124, f"threshold {t.threshold}", size=17, weight=700, display=True)
            for e in graph.edges:
                (x0, y0), (x1, y1) = at(e.a), at(e.b)
                if float(e.distance) > thr:
                    fig.line(x0, y0, x1, y1, stroke=P["line"], width=2, dash="4 5")
        fig.fade_in(f"k{k}", t0)
        with fig.group(f"e{k}"):
            for e in graph.edges:
                (x0, y0), (x1, y1) = at(e.a), at(e.b)
                if float(e.distance) <= thr:
                    color = GROUP_COLORS[group_of[e.a]]
                    fig.line(x0, y0, x1, y1, stroke=color, width=4)
        fig.fade_in(f"e{k}", t0 + 0.6)
        with fig.group(f"v{k}"):
            for v in graph.vertices:
                x, y = at(v)
                fig.circle(
                    x, y, 8, fill=GROUP_COLORS[group_of[v]], stroke=P["surface"], stroke_width=2
                )
                fig.text(
                    x,
                    y + 26 if v in ("p2", "p6") else y - 14,
                    v,
                    size=13,
                    fill=P["muted"],
                    anchor="middle",
                )
        fig.fade_in(f"v{k}", t0 + 0.3)
        with fig.group(f"c{k}"):
            fig.text(px + 16, 330, str(t.components), size=40, weight=700, display=True)
            fig.text(
                px + 16 + 30 * len(str(t.components)),
                330,
                "piece" + ("s" if t.components != 1 else ""),
                size=16,
                fill=P["muted"],
            )
            fig.text(
                px + 16,
                362,
                f"strict: {strict.thresholds[k].components}",
                size=14,
                fill=P["muted"],
                mono=True,
            )
        fig.fade_in(f"c{k}", t0 + 1.0)
    with fig.group("sum"):
        levels = ", ".join(f"{d} → {n}" for d, n in r.levels)
        merges = ", ".join(f"({p.birth}, {p.death}) x{p.multiplicity}" for p in r.persistence)
        fig.text(32, 420, f"levels (distance → pieces): {levels}", size=15, mono=True)
        fig.text(
            32,
            444,
            f"persistence pairs (birth, death): {merges} · essential {r.essential}",
            size=15,
            mono=True,
        )
    fig.fade_in("sum", 9.6)
    return fig.render()
