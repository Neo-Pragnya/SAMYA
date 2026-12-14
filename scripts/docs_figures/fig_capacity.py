"""Capacity figures: demand meeting a route's capacity."""

from __future__ import annotations

from cases import conserved, guide, require
from registry import figure
from svgkit import PALETTE as P
from svgkit import Figure


@figure("capacity-fill")
def capacity_fill() -> str:
    """Two real runs of the guide-mirror case: 30 reads/min (partial) and 10 reads/min (complete)."""
    rows = [guide(30), guide(10)]
    big, small = rows[0].result, rows[1].result
    require(big.status.value == "partial" and small.status.value == "complete", "statuses changed")
    require(all(conserved(r.result) for r in rows), "recovered + unmet != demand")
    route = rows[0].model.routes[0]
    capacity, used = route.capacity, route.used
    require(isinstance(capacity, int) and isinstance(used, int), "measured capacity and load")
    capacity, used = int(str(capacity)), int(str(used))
    spare = big.limiting[0].available
    require(
        big.limiting[0].kind == "route_capacity" and spare == capacity - used, "the mirror binds"
    )

    fig = Figure(
        "capacity-fill",
        "Demand meets capacity: the guide-mirror case, run twice",
        f"The mirror can serve {capacity} reads/min and already serves {used}, so {spare} are available. "
        f"First run: {big.demand} reads/min arrive; {big.recovered} are recovered and {big.unmet} are unmet; "
        f"status {big.status.value}, limited by {big.limiting[0].kind} '{big.limiting[0].id}'. "
        f"Second run: {small.demand} reads/min arrive; all {small.recovered} are recovered, unmet "
        f"{small.unmet}; status {small.status.value}. In both, recovered plus unmet equals demand.",
        width=1100,
        height=500,
        total=15.0,
        hold=4.0,
    )
    fig.heading(
        "Demand meets capacity",
        f"guide-mirror: the mirror serves {capacity} reads/min at most and already carries {used}",
    )
    x0, px, h = 64.0, 10.0, 40.0
    cap_x = x0 + capacity * px
    used_w = used * px
    starts = [(1.6, 2.0), (5.6, 6.0)]
    for i, (run, (show, drop)) in enumerate(zip(rows, starts, strict=True)):
        r = run.result
        y = 168.0 + i * 160.0
        t = drop
        k = f"r{i}"
        fig.text(
            x0, y - 58, f"Run {i + 1}: {r.demand} reads/min need a new route", size=17, weight=600
        )
        # the route: capacity outline, existing load, spare
        fig.rect(
            x0, y, capacity * px, h, fill=P["surface"], stroke=P["line"], stroke_width=1.5, rx=4
        )
        fig.rect(x0, y, used_w, h, fill=P["graphite"], rx=4, cls=f"{k}used")
        fig.grow_x(f"{k}used", 0.3, 1.2)
        fig.text(
            x0 + used_w / 2,
            y + h + 22,
            f"already used {used}",
            size=16,
            fill=P["graphite_ink"],
            anchor="middle",
        )
        fig.rect(
            x0 + used_w,
            y,
            spare * px,
            h,
            fill=P["saffron_soft"],
            stroke=P["saffron"],
            stroke_width=1.5,
            dash="5 4",
            cls=f"{k}spare",
        )
        fig.fade_in(f"{k}spare", 1.3)
        # "15 spare" shows until the demand lands on it (a still picture shows the outcome instead)
        fig.text(
            x0 + used_w + spare * px / 2,
            y + h / 2 + 6,
            f"{spare} spare",
            size=16,
            fill=P["saffron_ink"],
            anchor="middle",
            weight=600,
            cls=f"{k}sparetext",
        )
        fig.tl.anim(
            f"{k}sparetext",
            [
                (0, "opacity:0"),
                (1.3, "opacity:0"),
                (1.7, "opacity:1"),
                (t + 0.6, "opacity:1"),
                (t + 0.9, "opacity:0"),
                (fig.tl.total, "opacity:0"),
            ],
        )
        fig.style(f".{k}sparetext{{opacity:0}}")
        # the capacity limit
        with fig.group(f"{k}cap"):
            fig.line(cap_x, y - 10, cap_x, y + h + 8, stroke=P["saffron"], width=3)
            fig.text(
                cap_x,
                y - 16,
                f"capacity {capacity}",
                size=15,
                fill=P["saffron_ink"],
                anchor="middle",
                weight=600,
            )
        fig.pulse(f"{k}cap", t + 1.6)
        # the demand block drops onto the spare and splits into recovered and unmet
        rec_w = (r.recovered or 0) * px
        unmet_w = (r.unmet or 0) * px
        with fig.group(f"{k}drop"):
            fig.rect(x0 + used_w, y, rec_w, h, fill=P["verdigris"])
            if unmet_w:
                fig.rect(
                    x0 + used_w + rec_w,
                    y,
                    unmet_w,
                    h,
                    fill=P["carmine_soft"],
                    stroke=P["carmine"],
                    stroke_width=1.5,
                    dash="6 4",
                )
            with fig.group(f"{k}ov"):
                fig.rect(x0 + used_w, y, rec_w + unmet_w, h, fill=P["indigo"])
                fig.text(
                    x0 + used_w + (rec_w + unmet_w) / 2,
                    y + h / 2 + 5,
                    f"demand {r.demand}",
                    size=16,
                    fill=P["surface"],
                    anchor="middle",
                    weight=600,
                )
        fig.move(f"{k}drop", t, t + 1.0, 0, -44, show_at=show)
        fig.tl.anim(
            f"{k}ov",
            [
                (0, "opacity:1"),
                (t + 1.2, "opacity:1"),
                (t + 1.6, "opacity:0"),
                (fig.tl.fade, "opacity:0"),
                (fig.tl.total, "opacity:1"),
            ],
        )
        # the overlay's static state is hidden, so a still picture shows the split
        fig.style(f".{k}ov{{opacity:0}}")
        with fig.group(f"{k}labels"):
            fig.text(
                x0 + used_w + rec_w / 2,
                y + h + 22,
                f"recovered {r.recovered}",
                size=16,
                fill=P["verdigris_ink"],
                anchor="middle",
                weight=600,
            )
            if unmet_w:
                fig.text(
                    x0 + used_w + rec_w + unmet_w / 2,
                    y + h + 22,
                    f"unmet {r.unmet}",
                    size=16,
                    fill=P["carmine_ink"],
                    anchor="middle",
                    weight=600,
                )
        fig.fade_in(f"{k}labels", t + 1.7)
        # the answer
        ax = 770.0
        tone = "verdigris" if r.status.value == "complete" else "saffron"
        fig.chip(ax, y - 4, r.status.value, tone=tone, cls=f"{k}chip", size=19)
        fig.fade_in(f"{k}chip", t + 2.3)
        with fig.group(f"{k}why"):
            fig.text(ax, y + 50, f"decided_by: {r.decided_by}", size=15, mono=True, fill=P["ink"])
            if r.limiting:
                lim = r.limiting[0]
                fig.text(
                    ax,
                    y + 72,
                    f"limiting: {lim.kind} '{lim.id}'",
                    size=15,
                    mono=True,
                    fill=P["ink"],
                )
            else:
                fig.text(
                    ax,
                    y + 72,
                    f"limiting: none · unmet {r.unmet}",
                    size=15,
                    mono=True,
                    fill=P["ink"],
                )
        fig.fade_in(f"{k}why", t + 2.7)
    fig.caption(
        "Both runs are samya.allocate_capacity on the same model. recovered + unmet = demand: "
        f"{big.recovered} + {big.unmet} = {big.demand} and {small.recovered} + {small.unmet} = {small.demand}."
    )
    return fig.render()
