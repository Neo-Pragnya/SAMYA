"""Logistics: stock moving across time to meet a deadline, with late and unmet shown."""

from __future__ import annotations

from cases import DAY, cancelled_flight, require
from registry import figure
from svgkit import PALETTE as P
from svgkit import Figure


def _minutes(stamp: str) -> int:
    """Minutes after 08:00 for a timestamp on the scenario's day."""
    hh, mm, _ = stamp.removeprefix(DAY).removesuffix("Z").split(":")
    return (int(hh) - 8) * 60 + int(mm)


@figure("logistics-timeline")
def logistics_timeline() -> str:
    run = cancelled_flight()
    r = run.result
    doc = r.to_dict()
    flows = {f["arc"]: f for f in doc["flows"]}
    late = doc["excluded_late"]
    hold = doc["holdovers"]
    by_supply = doc["conservation"]["by_supply"][0]
    arrivals = doc["deliveries"][0]["arrivals"]
    require(r.status == "partial" and r.on_time == 20 and r.unmet_by_cutoff == 10, "totals changed")
    require(
        {k: v["flow"] for k, v in flows.items()}
        == {"early-flight": 12, "ground": 8, "late-flight": 0},
        "flows changed",
    )
    require(
        len(late) == 1 and late[0]["arc"] == "late-flight" and late[0]["late_by_s"] == 900,
        "late flight",
    )
    require(len(hold) == 1 and hold[0]["flow"] == 12, "12 pallets wait at ORIGIN until 09:00")
    require(by_supply["held_at_origin"] == 10 and by_supply["dispatched"] == 20, "held at origin")
    require(r.cost_total == 680, "cost")
    require([lim["id"] for lim in r.limiting] == ["early-flight", "ground"], "limiting arcs")

    fig = Figure(
        "logistics-timeline",
        "Stock moving across time to meet a deadline",
        f"{r.supply} pallets wait at ORIGIN from 08:00 and are due at DEST by 12:00:00, inclusive. Ground "
        f"(capacity 8) leaves at 08:00 and arrives at 12:00:00, exactly on time; 12 pallets wait at ORIGIN until "
        f"the early flight at 09:00, which lands at 11:30. The late flight (capacity 20) lands at 12:15, "
        f"{late[0]['late_by_s']} s late, so it is excluded. Result: {r.on_time} pallets on time, "
        f"{r.unmet_by_cutoff} unmet by the cutoff and held at ORIGIN, cost {r.cost_total} {r.cost_unit}, "
        f"status {r.status}; the early flight and ground are the limiting arcs.",
        width=1120,
        height=540,
        total=17.0,
        hold=4.0,
    )
    fig.heading(
        "Moving stock over time to meet a deadline",
        "A flight was cancelled: 30 pallets at ORIGIN at 08:00, due at DEST by 12:00:00.",
    )
    x0, x1 = 170.0, 1000.0
    span = 270.0  # 08:00 to 12:30

    def X(minute: float) -> float:
        return x0 + (x1 - x0) * minute / span

    yo, yd, ya = 170.0, 340.0, 418.0
    # lanes and the time axis
    for y, name in ((yo, "ORIGIN"), (yd, "DEST")):
        fig.line(x0 - 10, y, x1 + 10, y, stroke=P["line"], width=2)
        fig.text(32, y + 5, name, size=16, weight=700, mono=True)
    fig.line(x0, ya, x1, ya, stroke=P["graphite"], width=1.5)
    for m in range(0, 271, 30):
        fig.line(X(m), ya - 4, X(m), ya + 4, stroke=P["graphite"], width=1.5)
        fig.text(
            X(m),
            ya + 22,
            f"{8 + m // 60:02d}:{m % 60:02d}",
            size=13,
            anchor="middle",
            fill=P["muted"],
        )
    # the deadline
    dl = X(_minutes(DAY + "12:00:00Z"))
    fig.line(dl, 108, dl, ya, stroke=P["carmine"], width=2.5, dash="7 5")
    fig.text(
        dl - 8,
        122,
        "deadline 12:00:00 (inclusive)",
        size=14,
        anchor="end",
        weight=600,
        fill=P["carmine_ink"],
    )
    # arcs
    arcs = {a.id: a for a in run.model.arcs}
    geometry = {}
    for aid in ("ground", "early-flight", "late-flight"):
        a = arcs[aid]
        xa, xb = X(_minutes(a.depart)), X(_minutes(a.arrive))
        geometry[aid] = (xa, xb)
        if aid == "late-flight":
            fig.line(xa, yo, xb, yd, stroke=P["carmine"], width=2.5, dash="8 6")
        else:
            fig.line(xa, yo, xb, yd, stroke=P["indigo"], width=2.5)
    gx = geometry["ground"]
    ex = geometry["early-flight"]
    lx = geometry["late-flight"]
    # below the ground line, clear of it along the whole label
    fig.text(gx[0] + 20, yo + 64, "ground · capacity 8", size=14, fill=P["indigo_ink"], weight=600)
    fig.text(ex[0] + 112, yo + 30, "early flight · 12", size=14, fill=P["indigo_ink"], weight=600)
    with fig.group("latelabel"):
        fig.text(
            lx[0] + 100, yo + 26, "late flight · 20", size=14, fill=P["carmine_ink"], weight=600
        )
        # right of the deadline, on two lines, so it does not cross the deadline or the arrivals
        fig.text(
            dl + 12, yd + 40, "late flight lands 12:15:", size=14, fill=P["carmine_ink"], weight=600
        )
        fig.text(
            dl + 12,
            yd + 58,
            f"{late[0]['late_by_s']} s late, excluded",
            size=14,
            fill=P["carmine_ink"],
            weight=600,
        )
    fig.fade_in("latelabel", 6.4)
    # holdover band at ORIGIN, 08:00 -> 09:00
    hx0, hx1 = X(_minutes(hold[0]["from"])), X(_minutes(hold[0]["to"]))
    fig.rect(
        hx0,
        yo - 9,
        hx1 - hx0,
        18,
        fill=P["saffron_soft"],
        stroke=P["saffron"],
        stroke_width=1.2,
        rx=4,
        cls="hold",
    )
    fig.fade_in("hold", 2.4)
    fig.text(
        (hx0 + hx1) / 2,
        yo - 16,
        f"{hold[0]['flow']} wait",
        size=14,
        anchor="middle",
        fill=P["saffron_ink"],
        weight=600,
        cls="holdl",
    )
    fig.fade_in("holdl", 2.4)

    def packet(cls: str, x: float, y: float, label: str, tone: str) -> None:
        with fig.group(cls):
            fig.rect(x - 22, y - 14, 44, 28, fill=P[tone], rx=6)
            fig.text(x, y + 6, label, size=16, weight=700, fill=P["surface"], anchor="middle")

    # the stock at 08:00, then packets along their arcs
    packet("g8", gx[1], yd, "8", "verdigris")
    fig.route("g8", [(gx[0], yo), (gx[1], yd)], 1.6, 5.0)
    packet("e12", ex[1], yd, "12", "verdigris")
    fig.route("e12", [(hx0, yo), (hx1, yo), (ex[1], yd)], 2.0, 5.4)
    # what stays: 10 at ORIGIN
    with fig.group("left"):
        fig.rect(
            32, yo + 22, 44, 28, fill=P["carmine_soft"], stroke=P["carmine"], stroke_width=1.5, rx=6
        )
        fig.text(
            54,
            yo + 42,
            str(by_supply["held_at_origin"]),
            size=16,
            weight=700,
            anchor="middle",
            fill=P["carmine_ink"],
        )
        fig.text(32, yo + 72, "held at ORIGIN,", size=13, fill=P["carmine_ink"], weight=600)
        fig.text(32, yo + 90, "unmet by cutoff", size=13, fill=P["carmine_ink"], weight=600)
    fig.fade_in("left", 6.0)
    with fig.group("start"):
        fig.rect(x0 - 26, yo - 16, 52, 32, fill=P["indigo"], rx=6)
        fig.text(x0, yo + 6, str(r.supply), size=17, weight=700, fill=P["surface"], anchor="middle")
    fig.fade_out("start", 1.8)
    fig.style(".start{opacity:0}")
    # arrival counters at DEST
    with fig.group("arr"):
        first, second = arrivals
        fig.text(
            X(_minutes(first["at"])) - 30,
            yd + 5,
            f"{first['quantity']} at {first['at'][11:19]}",
            size=14,
            anchor="end",
            weight=600,
            fill=P["verdigris_ink"],
        )
        fig.text(
            dl - 10,
            yd + 40,
            f"{second['quantity']} at {second['at'][11:19]} (on time)",
            size=14,
            anchor="end",
            weight=600,
            fill=P["verdigris_ink"],
        )
    fig.fade_in("arr", 5.6)
    # summary
    sx = 640.0
    fig.chip(sx, 476, r.status, tone="saffron", cls="chip", size=18)
    fig.fade_in("chip", 7.2)
    with fig.group("sum"):
        fig.text(
            sx + 120,
            496,
            f"on time {r.on_time} · unmet by cutoff {r.unmet_by_cutoff} · cost {r.cost_total} "
            f"{r.cost_unit}",
            size=15,
            weight=700,
        )
        fig.text(
            sx + 120,
            518,
            "limiting: " + ", ".join(str(lim["id"]) for lim in r.limiting),
            size=14,
            mono=True,
            fill=P["muted"],
        )
    fig.fade_in("sum", 7.5)
    fig.text(
        32, 518, "samya.solve_logistics · min-cost max-flow over time", size=14, fill=P["muted"]
    )
    return fig.render()
