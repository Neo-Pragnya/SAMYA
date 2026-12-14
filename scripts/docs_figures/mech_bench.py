"""Benchmark bars drawn from the committed tables in benchmarks/*.md, including the rows where SAMYA is slower.

No benchmark is run here. Each value is the exact text of one cell of a committed table, read with
``mech_cases.bench_cell``; the build stops if a row moves or disappears. The bar length is the logarithm of
that same number.
"""

from __future__ import annotations

import math
import re

from cases import require
from mech_cases import bench_cell
from registry import figure
from svgkit import PALETTE as P
from svgkit import Figure

MECH = "mechanics-results.md"
WARM = "after speed-up vs reference (warm)"

#: (group, label, file, row start, column, which "x" value in the cell: 0 = first, 1 = second)
ROWS: tuple[tuple[str, str, str, str, str, int], ...] = (
    (
        "Exact fracture, Python API",
        "1,000 members, batch",
        MECH,
        "1,000 | batch | summary",
        WARM,
        0,
    ),
    (
        "Exact fracture, Python API",
        "10,000 members, batch",
        MECH,
        "10,000 | batch | summary",
        WARM,
        0,
    ),
    (
        "Exact fracture, Python API",
        "50,000 members, batch",
        MECH,
        "50,000 | batch | summary",
        WARM,
        0,
    ),
    (
        "Exact fracture, Python API",
        "100,000 members, batch",
        MECH,
        "100,000 | batch | summary",
        WARM,
        0,
    ),
    (
        "Exact fracture, Python API",
        "10,000 members, sequential",
        MECH,
        "10,000 | sequential_largest_overload | events",
        WARM,
        0,
    ),
    (
        "Exact fracture, Rust core alone",
        "1,000 members, batch",
        "results.md",
        "fracture, parallel members (batch) | 1,000 members",
        "speed-up (API / Rust)",
        1,
    ),
    (
        "Component counts, graph document",
        "1,000 vertices",
        "boundary-results.md",
        "1,000 vertices",
        "after: document path",
        0,
    ),
    (
        "Component counts, graph document",
        "10,000 vertices",
        "boundary-results.md",
        "10,000 vertices",
        "after: document path",
        0,
    ),
    (
        "Component counts, graph document",
        "100,000 vertices",
        "boundary-results.md",
        "100,000 vertices",
        "after: document path",
        0,
    ),
    (
        "Component counts, graph document",
        "1,000,000 vertices",
        "boundary-results.md",
        "1,000,000 vertices",
        "after: document path",
        0,
    ),
    (
        "Capacity, one call per problem",
        "10,000 problems, Python API",
        "results.md",
        "capacity, single-route allocations | 10,000",
        "speed-up (API / Rust)",
        0,
    ),
)

EQUILIBRIUM = ("901", "9,861", "99,736", "996,480")


def _speedup(cell: str, which: int) -> str:
    found = re.findall(r"(\d+(?:\.\d+)?)x", cell)
    require(len(found) > which, f"a speed-up in {cell!r}")
    return f"{found[which]}x"


@figure("mech-benchmark-bars")
def benchmark_bars() -> str:
    rows = [
        (group, label, file, _speedup(bench_cell(file, start, col), which))
        for group, label, file, start, col, which in ROWS
    ]
    eq = [(n, bench_cell(MECH, f"{n} | equilibrium", "samya Python API (s)")) for n in EQUILIBRIUM]
    slower = [f"{g.lower()} at {lab}: {v}" for g, lab, _, v in rows if float(v[:-1]) < 1]
    x_lo, x_hi, lo, hi = 400.0, 1040.0, -2.0, math.log10(3000)

    def x_of(v: float) -> float:
        return x_lo + (math.log10(v) - lo) / (hi - lo) * (x_hi - x_lo)

    x1 = x_of(1.0)
    top, row_h = 120.0, 38.0
    groups_seen: list[str] = []
    heads: list[tuple[float, str]] = []
    y = top
    placed: list[tuple[float, str, str, str, str]] = []
    for group, label, file, value in rows:
        if group not in groups_seen:
            groups_seen.append(group)
            y += 50 if len(groups_seen) > 1 else 22
            heads.append((y, group))
            y -= 6
        y += row_h
        placed.append((y, group, label, file, value))
    bottom = y + 16
    fig = Figure(
        "mech-benchmark-bars",
        "How fast SAMYA is against plain Python, from the committed benchmark tables",
        "Speed-up is the pure-Python time divided by SAMYA's time, so below 1x SAMYA is slower. From "
        "benchmarks/*.md: "
        + "; ".join(f"{g}, {lab}: {v}" for g, lab, _, v in rows)
        + ". Slower than plain Python: "
        + "; ".join(slower)
        + ". Network equilibrium through the Python API (no pure-Python speed-up column): "
        + ", ".join(f"{n} members {t} s" for n, t in eq)
        + ". One machine (Apple M3 Ultra, Python 3.12.11).",
        width=1100,
        height=int(bottom + 140),
        total=14.0,
        hold=4.0,
    )
    fig.heading(
        "Faster and slower than plain Python: the committed numbers",
        "speed-up = pure-Python time / SAMYA time; right of the line SAMYA is faster, left of it slower; "
        "log scale",
    )
    for hy, group in heads:
        fig.text(32, hy, group, size=15, weight=700)
    for v in (0.01, 0.1, 1, 10, 100, 1000):
        x = x_of(v)
        fig.line(x, top, x, bottom, stroke=P["line"], width=1)
        fig.text(x, bottom + 18, f"{v:g}x", size=13, fill=P["muted"], anchor="middle")
    with fig.group("one"):
        fig.line(x1, top - 6, x1, bottom, stroke=P["ink"], width=2)
        fig.text(x1 + 6, top + 4, "same speed (1x)", size=13, fill=P["ink"])
    fig.fade_in("one", 0.3)
    for i, (y, _group, label, file, value) in enumerate(placed):
        v = float(value[:-1])
        x = x_of(v)
        faster = v >= 1
        t = 0.8 + i * 0.5
        fig.text(48, y - 6, label, size=14, fill=P["ink"])
        fig.text(48, y + 11, file, size=13, fill=P["muted"], mono=True)
        left, width = (x1, x - x1) if faster else (x, x1 - x)
        fig.rect(
            left,
            y - 15,
            max(width, 2.0),
            20,
            fill=P["verdigris"] if faster else P["carmine"],
            rx=3,
            cls=f"b{i}",
        )
        fig.grow_x(f"b{i}", t, t + 0.6, origin="0% 50%" if faster else "100% 50%")
        fig.text(
            x + 8 if faster else x - 8,
            y,
            value,
            size=15,
            weight=700,
            fill=P["verdigris_ink"] if faster else P["carmine_ink"],
            anchor="start" if faster else "end",
            cls=f"t{i}",
        )
        fig.fade_in(f"t{i}", t + 0.6)
    with fig.group("eq"):
        ey = bottom + 50
        fig.text(
            32, ey, "Network equilibrium, Python API (mechanics-results.md):", size=15, weight=700
        )
        fig.text(
            32,
            ey + 24,
            " · ".join(f"{n} members {t} s" for n, t in eq),
            size=15,
            mono=True,
        )
        fig.text(
            32,
            ey + 46,
            "One machine: Apple M3 Ultra, Python 3.12.11. SAMYA always returns a validated, sealed result; "
            "the references return only numbers.",
            size=13,
            fill=P["muted"],
        )
    fig.fade_in("eq", 0.8 + len(placed) * 0.5 + 0.4)
    return fig.render()
