"""Multi-route allocation: units choose routes, and a shared resource saturates."""

from __future__ import annotations

from cases import mirrors, require
from registry import figure
from svgkit import PALETTE as P
from svgkit import Figure


@figure("multi-route")
def multi_route() -> str:
    run = mirrors()
    r = run.result
    alloc = {a.route: a.recovered for a in r.allocations}
    cons = {c.id: c for c in r.constraints}
    require(alloc == {"B": 10, "C": 1}, f"allocation changed: {alloc}")
    require(r.recovered == 11 and r.unmet == 19 and r.status.value == "partial", "totals changed")
    index = cons["index"]
    require(index.used == 12 and index.capacity == 12 and index.binding, "the index binds at 12")
    require(
        cons["B"].binding and not cons["C"].binding and cons["C"].slack == 9,
        "B binds, C has slack 9",
    )
    amount = {i.route: i.amount for i in index.incidences}
    require(amount == {"B": 1, "C": 2}, "index calls per read")

    fig = Figure(
        "multi-route",
        "Several routes, one shared limit",
        f"{r.demand} reads/min lose route A. Mirrors B and C have 10 spare each, but both use one shared index "
        f"with headroom {index.capacity} index-calls/min; a read on B costs 1 call and a read on C costs 2. "
        f"SAMYA's exact allocation sends {alloc['B']} reads to B and {alloc['C']} to C: the index is used "
        f"{index.used} of {index.capacity} and binds, B is full and binds, C has slack {cons['C'].slack}. "
        f"Recovered {r.recovered}, unmet {r.unmet}, status {r.status.value}, decided_by {r.decided_by}. "
        "Adding the two mirrors' spare (10 + 10) would have overstated it.",
        width=1120,
        height=540,
        total=16.0,
        hold=4.0,
    )
    fig.heading(
        "Several routes, one shared limit",
        "Mirrors B and C each have 10 spare; both use one index. Each dot is one read per minute.",
    )
    # the demand pool: 30 dots
    px0, py0, step = 52.0, 160.0, 28.0
    pool = [(px0 + (i % 6) * step, py0 + (i // 6) * step) for i in range(r.demand)]
    fig.text(px0 - 12, py0 - 30, f"demand {r.demand}", size=17, weight=700)
    fig.text(px0 - 12, py0 - 12, "lost route A", size=14, fill=P["muted"])
    # routes
    cx0, cell, cgap = 360.0, 28.0, 4.0
    yb, yc = 190.0, 330.0
    rows = {"B": yb, "C": yc}
    for rid, y in rows.items():
        fig.text(
            cx0, y - 34, f"route {rid}", size=17, weight=700, fill=P["indigo_ink"], display=True
        )
        fig.text(
            cx0 + 80,
            y - 34,
            f"spare 10 · {amount[rid]} index call{'s' if amount[rid] > 1 else ''} per read",
            size=14,
            fill=P["muted"],
        )
        for c in range(10):
            fig.rect(
                cx0 + c * (cell + cgap),
                y - cell / 2,
                cell,
                cell,
                fill=P["surface"],
                stroke=P["line"],
                stroke_width=1.2,
                rx=4,
            )
    # the index gauge: 12 cells
    ix0, iy, icell, igap = 760.0, 260.0, 22.0, 3.0
    fig.text(ix0, iy - 50, "shared index", size=17, weight=700, fill=P["saffron_ink"], display=True)
    fig.text(ix0, iy - 30, f"headroom {index.capacity} index-calls/min", size=14, fill=P["muted"])
    for c in range(int(str(index.capacity))):
        fig.rect(
            ix0 + c * (icell + igap),
            iy - 14,
            icell,
            28,
            fill=P["surface"],
            stroke=P["line"],
            stroke_width=1.2,
            rx=3,
        )
    # dots travel: first to B (route order), then to C; each arrival fills index cells
    t, gap, travel = 1.5, 0.55, 0.9
    used_cells = 0
    order = ["B"] * alloc["B"] + ["C"] * alloc["C"]
    slots = {"B": 0, "C": 0}
    for n, rid in enumerate(order):
        start = pool[n]
        x = cx0 + slots[rid] * (cell + cgap) + cell / 2
        y = rows[rid]
        slots[rid] += 1
        k = f"d{n}"
        fig.circle(x, y, 9, fill=P["verdigris"], cls=k)
        t0 = t + n * gap
        fig.route(k, [start, (cx0 - 30, y), (x, y)], t0, t0 + travel)
        for _ in range(amount[rid]):
            kc = f"i{used_cells}"
            fig.rect(
                ix0 + used_cells * (icell + igap),
                iy - 14,
                icell,
                28,
                fill=P["saffron"],
                rx=3,
                cls=kc,
            )
            fig.fade_in(kc, t0 + travel, 0.2)
            used_cells += 1
    # the dots that stay: unmet
    done = t + (len(order) - 1) * gap + travel
    for n in range(len(order), r.demand):
        x, y = pool[n]
        fig.circle(x, y, 9, fill=P["carmine_soft"], stroke=P["carmine"], stroke_width=1.5)
    with fig.group("stay"):
        for n in range(len(order), r.demand):
            x, y = pool[n]
            fig.circle(x, y, 9.5, fill=P["indigo"])
    fig.tl.anim(
        "stay",
        [
            (0, "opacity:1"),
            (done + 0.6, "opacity:1"),
            (done + 1.0, "opacity:0"),
            (fig.tl.fade, "opacity:0"),
            (fig.tl.total, "opacity:1"),
        ],
    )
    fig.style(".stay{opacity:0}")
    # pool dots that leave: drawn as indigo at the start, hidden once they have left
    for n in range(len(order)):
        x, y = pool[n]
        k = f"p{n}"
        fig.circle(x, y, 9, fill=P["indigo"], cls=k)
        t0 = t + n * gap
        fig.tl.anim(
            k,
            [
                (0, "opacity:1"),
                (t0, "opacity:1"),
                (t0 + 0.05, "opacity:0"),
                (fig.tl.total, "opacity:0"),
            ],
        )
        fig.style(f".{k}{{opacity:0}}")
    # outcome labels
    lab = done + 1.2
    with fig.group("labels"):
        fig.text(
            px0 - 12,
            py0 + 5 * step + 14,
            f"unmet {r.unmet}",
            size=17,
            weight=700,
            fill=P["carmine_ink"],
        )
        fig.text(
            cx0,
            yb + 40,
            f"B: {alloc['B']} of 10 · binding",
            size=15,
            weight=600,
            fill=P["verdigris_ink"],
        )
        fig.text(
            cx0,
            yc + 40,
            f"C: {alloc['C']} of 10 · slack {cons['C'].slack}",
            size=15,
            weight=600,
            fill=P["verdigris_ink"],
        )
        fig.text(
            ix0,
            iy + 44,
            f"used {index.used} of {index.capacity} · binding",
            size=15,
            weight=600,
            fill=P["saffron_ink"],
        )
        fig.text(
            ix0,
            iy + 66,
            f"{alloc['B']} on B (1 call each) + {alloc['C']} on C (2 calls each)",
            size=14,
            fill=P["muted"],
        )
    fig.fade_in("labels", lab)
    fig.chip(ix0, 380, r.status.value, tone="saffron", cls="chip", size=19)
    fig.fade_in("chip", lab + 0.5)
    with fig.group("totals"):
        fig.text(ix0, 444, f"recovered {r.recovered} · unmet {r.unmet}", size=16, weight=700)
        fig.text(ix0, 468, f"decided_by: {r.decided_by}", size=14, mono=True, fill=P["muted"])
    fig.fade_in("totals", lab + 0.8)
    fig.caption(
        "10 + 10 spare looks like 20, but the index allows 12 calls. samya.allocate_capacity found the exact "
        "integer optimum: most reads first, then cost, then route order.",
        y=512,
    )
    return fig.render()
