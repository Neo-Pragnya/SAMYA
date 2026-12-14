"""Figures about inputs and statuses: tri-state measurements, and the status decision map."""

from __future__ import annotations

from typing import Any

from cases import OMIT, guide, require
from registry import figure
from svgkit import PALETTE as P
from svgkit import Figure

import samya

STATUS_TONE = {
    "complete": "verdigris",
    "partial": "saffron",
    "unknown": "indigo",
    "resource_limited": "carmine",
}


@figure("tri-state")
def tri_state() -> str:
    """The guide-mirror case with the shared index not modelled, measured at 6, measured at 0, and unknown."""
    cases = [
        ("index not modelled", "no resources entry", OMIT),
        ("headroom 6", '"headroom": 6', 6),
        ("headroom 0", '"headroom": 0', 0),
        ("headroom unknown", '"headroom": null', None),
    ]
    runs = [(title, code, h, guide(30, headroom=h).result) for title, code, h in cases]
    got = [(r.status.value, r.recovered) for *_, r in runs]
    require(
        got == [("partial", 15), ("partial", 6), ("partial", 0), ("unknown", None)],
        f"tri-state runs changed: {got}",
    )
    unknown = runs[3][3]
    require(
        [m.input for m in unknown.missing_inputs] == ["resources/index/headroom"], "missing input"
    )

    fig = Figure(
        "tri-state",
        "Known, zero, unknown: four runs that differ only in the shared index",
        "The guide-mirror case, 30 reads/min of demand, with the mirror behind a shared index. Index not "
        "modelled: partial, 15 recovered, the mirror's capacity binds. Headroom 6: partial, 6 recovered, the "
        "index binds. Headroom 0: partial, 0 recovered, the index is a measured binding limit. Headroom null: "
        "status unknown, recovered null, and missing_inputs names resources/index/headroom. Zero is a limit; "
        "null is a question SAMYA will not answer by guessing.",
        width=1120,
        height=540,
        total=16.0,
        hold=4.0,
    )
    fig.heading(
        "Known, zero, unknown",
        "Same mirror (50 capacity, 35 used), same 30 reads/min of demand. Only the shared index changes.",
    )
    col_w, gap, x0, y0 = 252.0, 14.0, 32.0, 104.0
    for i, (title, code, head, r) in enumerate(runs):
        x = x0 + i * (col_w + gap)
        t = 1.0 + i * 2.4
        k = f"c{i}"
        with fig.group(f"{k}card"):
            fig.rect(
                x, y0, col_w, 362, fill=P["surface"], stroke=P["line"], stroke_width=1.2, rx=10
            )
            fig.text(x + 16, y0 + 32, title, size=18, weight=700, display=True)
            fig.text(x + 16, y0 + 56, code, size=14, mono=True, fill=P["muted"])
        fig.fade_in(f"{k}card", t - 0.6)
        # the index gauge
        gy = y0 + 92
        fig.text(x + 16, gy - 10, "shared index", size=14, fill=P["muted"])
        if head == OMIT:
            fig.rect(
                x + 16,
                gy,
                col_w - 32,
                34,
                fill="none",
                stroke=P["line"],
                stroke_width=1.5,
                dash="6 5",
                rx=4,
                cls=f"{k}g",
            )
            fig.text(
                x + col_w / 2,
                gy + 23,
                "no constraint",
                size=15,
                fill=P["muted"],
                anchor="middle",
                cls=f"{k}g2",
            )
        elif head is None:
            fig.rect(
                x + 16,
                gy,
                col_w - 32,
                34,
                fill=P["indigo_soft"],
                stroke=P["indigo"],
                stroke_width=1.5,
                rx=4,
                cls=f"{k}g",
            )
            fig.text(
                x + col_w / 2,
                gy + 24,
                "? not measured",
                size=16,
                fill=P["indigo_ink"],
                anchor="middle",
                weight=700,
                cls=f"{k}g2",
            )
        else:
            fig.rect(
                x + 16,
                gy,
                col_w - 32,
                34,
                fill=P["surface2"],
                stroke=P["saffron"],
                stroke_width=1.5,
                rx=4,
                cls=f"{k}g",
            )
            if head:
                fig.rect(x + 16, gy, (col_w - 32) * head / 15, 34, fill=P["saffron_soft"], rx=4)
            fig.line(
                x + 16 + (col_w - 32) * int(head) / 15,
                gy - 6,
                x + 16 + (col_w - 32) * int(head) / 15,
                gy + 40,
                stroke=P["saffron"],
                width=3,
                cls=f"{k}g2",
            )
            fig.text(
                x + 26 + (col_w - 32) * int(head) / 15,
                gy + 23,
                f"{head} spare",
                size=15,
                fill=P["saffron_ink"],
                weight=600,
            )
        fig.fade_in(f"{k}g", t - 0.3)
        fig.fade_in(f"{k}g2", t - 0.3)
        # demand token
        with fig.group(f"{k}tok"):
            fig.rect(x + 16, gy + 52, 104, 28, fill=P["indigo"], rx=14)
            fig.text(
                x + 68,
                gy + 71,
                "demand 30",
                size=15,
                fill=P["surface"],
                anchor="middle",
                weight=700,
            )
        fig.move(f"{k}tok", t, t + 0.8, -30, 0)
        # result
        ry = gy + 120
        tone = STATUS_TONE[r.status.value]
        fig.chip(x + 16, ry, r.status.value, tone=tone, cls=f"{k}chip", size=18)
        fig.fade_in(f"{k}chip", t + 0.9)
        with fig.group(f"{k}nums"):
            rec = "null" if r.recovered is None else str(r.recovered)
            unmet = "null" if r.unmet is None else str(r.unmet)
            fig.text(x + 16, ry + 62, f"recovered {rec}", size=16, weight=600, fill=P["ink"])
            fig.text(x + 16, ry + 86, f"unmet {unmet}", size=16, weight=600, fill=P["ink"])
            if r.limiting:
                lim = r.limiting[0]
                fig.text(
                    x + 16, ry + 112, f"binds: {lim.id} ({lim.kind})", size=14, fill=P["muted"]
                )
            else:
                fig.text(x + 16, ry + 112, "missing_inputs:", size=14, fill=P["muted"])
                fig.text(
                    x + 16,
                    ry + 132,
                    r.missing_inputs[0].input,
                    size=13,
                    mono=True,
                    fill=P["indigo_ink"],
                )
        fig.fade_in(f"{k}nums", t + 1.2)
    with fig.group("moral"):
        fig.text(
            32,
            508,
            "0 is a measured limit (partial, 0 recovered).",
            size=17,
            weight=700,
            fill=P["saffron_ink"],
        )
        fig.text(
            440,
            508,
            "null is unknown: SAMYA reports unknown instead of guessing.",
            size=17,
            weight=700,
            fill=P["indigo_ink"],
        )
    fig.fade_in("moral", 10.8)
    return fig.render()


def _leaf_runs() -> list[tuple[str, Any]]:
    """One real input per leaf of the decision map, in the order the checks run."""
    pool_routes = tuple(
        samya.Route(
            id=f"r{i}",
            capacity=7 + (i * 5) % 11,
            used=0,
            uses=tuple(
                samya.Use(f"res{j}", amount=1 + ((i + j) % 3)) for j in range(3) if (i + j) % 2 == 0
            ),
        )
        for i in range(8)
    )
    pool = samya.CapacityModel(
        model_id="pool",
        unit="jobs/min",
        routes=pool_routes,
        resources=tuple(samya.Resource(f"res{j}", 20 + 3 * j, unit="calls/min") for j in range(3)),
    )
    budget = samya.OutageScenario(
        scenario_id="budget-5",
        demand=200,
        unit="jobs/min",
        fallback_routes=tuple(r.id for r in pool_routes),
        eligibility={r.id: True for r in pool_routes},
        max_search_nodes=5,
    )
    return [
        ("demand 0", guide(0).result),
        ("mirror not approved", guide(30, eligible=False).result),
        ("used = null", guide(30, used=None).result),
        ("8 routes, budget 5 nodes", samya.allocate_capacity(pool, budget)),
        ("demand 10", guide(10).result),
        ("demand 30", guide(30).result),
    ]


@figure("status-map")
def status_map() -> str:
    """Where each status comes from: the checks in order, with a real input travelling to each leaf."""
    leaves = _leaf_runs()
    got = [(r.status.value, r.decided_by) for _, r in leaves]
    want = [
        ("complete", "zero_demand"),
        ("partial", "ineligible"),
        ("unknown", "missing_measurement"),
        ("resource_limited", "budget_exhausted"),
        ("complete", "capacity_bound"),
        ("partial", "capacity_bound"),
    ]
    require(got == want, f"status map runs changed: {got}")
    budget_run = leaves[3][1]
    require(budget_run.bounds is not None and budget_run.search is not None, "bounds and search")

    fig = Figure(
        "status-map",
        "Where each status comes from",
        "The checks run in order: is demand zero (complete, decided_by zero_demand); is the fallback approved "
        "(partial, ineligible); is every needed number measured (unknown, missing_measurement); with several "
        "routes, did the search finish within its node budget (resource_limited, budget_exhausted); does all "
        "demand fit (complete, else partial, decided by the capacity bound). A real input travels to each "
        "leaf: demand 0, mirror not approved, used = null, 8 routes with a budget of 5 nodes "
        f"(recovered {budget_run.recovered}, bounds {budget_run.bounds.recovered_at_least}"
        f" to {budget_run.bounds.recovered_at_most}), demand 10, demand 30.",
        width=1140,
        height=500,
        total=18.0,
        hold=4.0,
    )
    fig.heading(
        "Where each status comes from",
        "The checks run left to right; the first one that decides ends the trip.",
    )
    qy, ly = 168.0, 318.0
    qx = [120.0, 330.0, 540.0, 750.0, 960.0]
    questions = [
        ("demand = 0?", ""),
        ("fallback", "approved?"),
        ("every needed number", "measured?"),
        ("search done within", "budget? (several routes)"),
        ("all demand", "fits?"),
    ]
    exits = ["yes", "no", "no", "no", "yes"]
    for i, ((a, b), x) in enumerate(zip(questions, qx, strict=True)):
        fig.rect(
            x - 92, qy - 34, 184, 64, fill=P["surface"], stroke=P["indigo"], stroke_width=1.5, rx=10
        )
        fig.text(x, qy - 6 if b else qy + 5, a, size=15, weight=600, anchor="middle")
        if b:
            fig.text(x, qy + 15, b, size=14, anchor="middle", fill=P["muted"])
        if i < 4:
            fig.line(x + 92, qy, qx[i + 1] - 92, qy, stroke=P["graphite"], width=2)
            onward = "no" if exits[i] == "yes" else "yes"
            fig.text((x + qx[i + 1]) / 2, qy - 8, onward, size=13, anchor="middle", fill=P["muted"])
    # leaf boxes: one under each question, two under the last
    leaf_x = [qx[0], qx[1], qx[2], qx[3], 914.0, 1056.0]
    leaf_w = [184.0, 184.0, 184.0, 184.0, 132.0, 132.0]
    for i in range(5):
        x = qx[i]
        if i < 4:
            fig.line(x, qy + 30, x, ly - 6, stroke=P["graphite"], width=2)
            fig.text(x + 8, (qy + ly) / 2, exits[i], size=13, fill=P["muted"])
        else:
            fig.path(
                f"M{x} {qy + 30} L{x} {qy + 62} L{leaf_x[4]} {qy + 62} L{leaf_x[4]} {ly - 6}",
                stroke=P["graphite"],
                width=2,
            )
            fig.path(
                f"M{x} {qy + 62} L{leaf_x[5]} {qy + 62} L{leaf_x[5]} {ly - 6}",
                stroke=P["graphite"],
                width=2,
            )
            fig.text(leaf_x[4] + 6, qy + 92, "yes", size=13, fill=P["muted"])
            fig.text(leaf_x[5] + 6, qy + 92, "no", size=13, fill=P["muted"])
    for j, ((label, r), x, w) in enumerate(zip(leaves, leaf_x, leaf_w, strict=True)):
        k = f"l{j}"
        tone = STATUS_TONE[r.status.value]
        status = r.status.value
        with fig.group(f"{k}box"):
            fig.rect(
                x - w / 2,
                ly,
                w,
                116,
                fill=P[f"{tone}_soft"],
                stroke=P[tone],
                stroke_width=1.5,
                rx=10,
            )
            fig.text(
                x,
                ly + 26,
                status,
                size=15 if len(status) > 10 else 17,
                weight=700,
                anchor="middle",
                mono=True,
                fill=P[f"{tone}_ink"],
            )
            fig.text(
                x, ly + 48, r.decided_by, size=13, anchor="middle", mono=True, fill=P[f"{tone}_ink"]
            )
        with fig.group(f"{k}ex"):
            words = label.split(", ")
            for n, part in enumerate(words):
                fig.text(x, ly + 76 + n * 18, part, size=14, anchor="middle", fill=P["ink"])
        t0 = 1.6 + j * 2.0
        fig.fade_in(f"{k}ex", t0 + 1.5)
        # the token: along the chain, then down into its leaf
        stop = min(j, 4)
        pts = [(qx[0] - 92 - 30, qy)] + [(qx[s], qy) for s in range(stop + 1)]
        if j < 4:
            pts.append((qx[j], ly - 14))
        else:
            pts += [(qx[4], qy + 62), (leaf_x[j], qy + 62), (leaf_x[j], ly - 14)]
        end_x, end_y = pts[-1]
        fig.circle(
            end_x, end_y, 9, fill=P["indigo"], stroke=P["surface"], stroke_width=2, cls=f"{k}tok"
        )
        fig.route(f"{k}tok", pts, t0, t0 + 1.4)
        fig.tl.anim(
            f"{k}box",
            [
                (0, "opacity:0"),
                (0.6 + j * 0.15, "opacity:0"),
                (1.0 + j * 0.15, "opacity:.45"),
                (t0 + 1.4, "opacity:.45"),
                (t0 + 1.7, "opacity:1"),
                (fig.tl.fade, "opacity:1"),
                (fig.tl.total, "opacity:0"),
            ],
        )
    fig.caption(
        "Each leaf shows a real input and the status and decided_by that samya.allocate_capacity returned for it.",
        y=468,
    )
    return fig.render()
