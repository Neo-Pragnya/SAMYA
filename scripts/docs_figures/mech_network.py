"""Network fracture: the hanger cascade figure (fractured against pruned) and the fracture-sequence explainer.

Every force, removal, pruning reason and state comes from ``samya.solve_fracture`` with a NetworkScenario on
the hanger of examples/mechanics/network_fracture.py. Forces are drawn with two decimals.
"""

from __future__ import annotations

from typing import Any

from cases import require
from explainer import bar, seg, step
from mech_cases import HANGER_CABLES, HANGER_POSITIONS, hanger, hanger_scenario
from mech_draw import arrow, tag
from registry import data, figure
from svgkit import PALETTE as P
from svgkit import Figure

import samya

ENDS = {name: (a, b) for name, a, b, _ in HANGER_CABLES}
STRENGTH = {name: s for name, _, _, s in HANGER_CABLES}
TAG_SHIFT = {"a": (-30.0, 6.0), "b": (30.0, 6.0), "c": (38.0, 0.0), "d": (38.0, 0.0)}


def _run(weight: float) -> samya.NetworkFractureResult:
    return samya.solve_fracture(hanger(), hanger_scenario(weight))


def _panel_members(
    r: samya.NetworkFractureResult, upto: int
) -> tuple[dict[str, str], dict[str, float]]:
    """Each member's look in round ``upto`` (1-based): holds, breaks, pruned (this round), gone, dropped."""
    look: dict[str, str] = {}
    forces: dict[str, float] = {}
    for rd in r.rounds[: upto - 1]:
        for m in rd.removed:
            look[m] = "gone"
        for p in rd.pruned:
            look[p["id"]] = "dropped"
    rd = r.rounds[upto - 1]
    for m in rd.members:
        look[m["id"]] = "breaks" if m["overloaded"] else "holds"
        forces[m["id"]] = float(m["force_N"])
    for p in rd.pruned:
        look[p["id"]] = "pruned"
    return look, forces


def _draw_hanger(
    fig: Figure,
    px: float,
    look: dict[str, str],
    forces: dict[str, float],
    weight: float,
    k: int,
    t: float,
) -> None:
    scale = 70.0

    def at(node: str) -> tuple[float, float]:
        x, y = HANGER_POSITIONS[node]
        return px + 25.0 + x * scale, 400.0 - y * scale

    # ceiling with the three supports
    fig.rect(px + 15, at("S1")[1] - 14, 300, 12, fill=P["graphite"], rx=2)
    for s in ("S1", "S2", "S3"):
        x, y = at(s)
        fig.circle(x, y, 5, fill=P["graphite"])
        fig.text(
            x + (10 if s != "S2" else -10),
            y - 20,
            s,
            size=13,
            fill=P["muted"],
            anchor="start" if s != "S2" else "end",
        )
    for name in sorted(ENDS):
        a, b = ENDS[name]
        (x0, y0), (x1, y1) = at(a), at(b)
        state = look[name]
        cls = f"m{k}{name}"
        if state == "holds":
            fig.line(x0, y0, x1, y1, stroke=P["verdigris"], width=5, cls=cls)
            fig.fade_in(cls, t)
        elif state == "breaks":
            # the break is drawn a quarter of the way from the support end, clear of the force tag
            mx, my = x0 + (x1 - x0) * 0.25, y0 + (y1 - y0) * 0.25
            if name in ("a", "b"):
                mx, my = x0 + (x1 - x0) * 0.3, y0 + (y1 - y0) * 0.3
            dx, dy = x1 - x0, y1 - y0
            n = (dx * dx + dy * dy) ** 0.5
            ux, uy = dx / n, dy / n
            with fig.group(f"{cls}h"):
                fig.line(x0, y0, mx - ux * 13, my - uy * 13, stroke=P["carmine"], width=5)
                fig.line(mx + ux * 13, my + uy * 13, x1, y1, stroke=P["carmine"], width=5)
            fig.fade_in(f"{cls}h", t + 2.2)
            fig.line(x0, y0, x1, y1, stroke=P["carmine"], width=5, cls=f"{cls}w")
            fig.style(f".{cls}w{{opacity:0}}")
            fig.tl.anim(
                f"{cls}w",
                [
                    (0, "opacity:0"),
                    (t, "opacity:0"),
                    (t + 0.4, "opacity:1"),
                    (t + 2.1, "opacity:1"),
                    (t + 2.3, "opacity:0"),
                    (fig.tl.total, "opacity:0"),
                ],
            )
        elif state == "pruned":
            fig.line(x0, y0, x1, y1, stroke=P["verdigris"], width=5, cls=f"{cls}w")
            fig.style(f".{cls}w{{opacity:0}}")
            fig.tl.anim(
                f"{cls}w",
                [
                    (0, "opacity:0"),
                    (t, "opacity:0"),
                    (t + 0.4, "opacity:1"),
                    (t + 2.6, "opacity:1"),
                    (t + 3.0, "opacity:0"),
                    (fig.tl.total, "opacity:0"),
                ],
            )
            fig.line(x0, y0, x1, y1, stroke=P["graphite"], width=4, dash="2 7", cls=cls)
            fig.fade_in(cls, t + 2.6)
        else:  # gone (fractured earlier) or dropped (pruned earlier)
            fig.line(
                x0,
                y0,
                x1,
                y1,
                stroke=P["line"],
                width=4,
                dash="10 8" if state == "gone" else "2 7",
                cls=cls,
            )
            fig.fade_in(cls, t)
    for node in ("X", "A"):
        x, y = at(node)
        fig.circle(x, y, 7, fill=P["ink"], cls=f"n{k}{node}")
        fig.fade_in(f"n{k}{node}", t)
        fig.text(x - 12, y + 5, node, size=15, weight=700, anchor="end", cls=f"n{k}{node}")
    ax, ay = at("A")
    arrow(fig, ax, ay + 10, ax, ay + 10 + weight * 0.45, color=P["indigo"], cls=f"w{k}")
    fig.text(
        ax + 10,
        ay + 10 + weight * 0.45 - 4,
        f"{weight:g} N",
        size=15,
        fill=P["indigo_ink"],
        weight=600,
        cls=f"w{k}",
    )
    fig.fade_in(f"w{k}", t)
    with fig.group(f"g{k}"):
        for name in sorted(ENDS):
            state = look[name]
            a, b = ENDS[name]
            (x0, y0), (x1, y1) = at(a), at(b)
            sx, sy = TAG_SHIFT[name]
            cx, cy = (x0 + x1) / 2 + sx, (y0 + y1) / 2 + sy
            if state in ("holds", "breaks"):
                label = f"{name} {forces[name]:.2f}"
                if state == "breaks":
                    label += f" > {STRENGTH[name]:g}"
                tag(
                    fig,
                    cx,
                    cy,
                    label,
                    tone="carmine" if state == "breaks" else "verdigris",
                    size=14,
                )
            elif state == "pruned":
                tag(fig, cx, cy, f"{name} pruned", tone="graphite", size=14)
    fig.fade_in(f"g{k}", t + 0.9)


@figure("mech-network-fracture")
def network_fracture() -> str:
    r100, r115 = _run(100.0), _run(115.0)
    require(r100.state == "equilibrium" and r115.state == "no_load_path", "the two endings")
    require(
        r100.removed_batches == (("c",),) and r100.rounds[0].pruned[0]["id"] == "d",
        "c breaks, d is pruned",
    )
    require(r100.rounds[0].pruned[0]["reason"] == "dangling", "pruned as dangling")
    require(r115.removed_batches == (("c",), ("a", "b")), "115 N: then a and b break")
    panels = [
        (r100, 1, "100 N, round 1", "c breaks; d is pruned"),
        (r100, 2, "100 N, round 2", "a and b hold"),
        (r115, 2, "115 N, round 2", "a and b break too"),
    ]
    f1 = {m["id"]: m["force_N"] for m in r100.rounds[0].members}
    f2 = {m["id"]: m["force_N"] for m in r100.rounds[1].members}
    g2 = {m["id"]: m["force_N"] for m in r115.rounds[1].members}
    fig = Figure(
        "mech-network-fracture",
        "A small network breaks: c fractures, d is pruned, and a and b hold at 100 N but not at 115 N",
        "A weight hangs from joint A on cables a and b (strength 65 N) and on a second path through joint X: "
        f"cable d up to X and cable c (strength 25 N) up to the support S3. At 100 N, round 1: c carries "
        f"{f1['c']:.2f} N and fractures; cable d is then pruned with reason dangling, because X is held by "
        f"nothing else and d can carry no force. Round 2: a and b carry {f2['a']:.2f} N each and hold; the "
        f"state is {r100.state}. At 115 N the same first round happens, then a and b carry "
        f"{g2['a']:.2f} N, fracture, and the state is {r115.state}. Fractured cables are drawn broken in red; "
        "the pruned cable is drawn dotted in grey.",
        width=1100,
        height=600,
        total=17.0,
        hold=4.0,
    )
    fig.heading(
        "Network fracture: broken (fractured) is not the same as pruned",
        "hanger: cables 5,000 N/m; strengths a, b 65 N, c 25 N, d 200 N; supports S1, S2, S3; "
        "the weight hangs from A",
    )
    starts = (0.4, 4.6, 8.8)
    endings = {1: None, 2: r100.state, 3: r115.state}
    for k, (r, upto, title, sub) in enumerate(panels):
        px = 30.0 + k * 356.0
        t = starts[k]
        weight = 100.0 if r is r100 else 115.0
        with fig.group(f"p{k}"):
            fig.rect(px, 96, 330, 450, fill=P["surface"], stroke=P["line"], rx=12)
            fig.text(px + 18, 124, title, size=18, weight=700, display=True)
            fig.text(px + 18, 146, sub, size=15, fill=P["muted"])
        fig.fade_in(f"p{k}", t)
        look, forces = _panel_members(r, upto)
        _draw_hanger(fig, px, look, forces, weight, k, t)
        rd = r.rounds[upto - 1]
        with fig.group(f"e{k}"):
            line1 = f"removed: {', '.join(rd.removed) or 'none'}"
            if rd.pruned:
                line1 += " \u00b7 pruned: " + ", ".join(
                    f"{p['id']} ({p['reason']})" for p in rd.pruned
                )
            fig.text(px + 18, 494, line1, size=14, fill=P["ink"], mono=True)
            fig.text(
                px + 18,
                516,
                f"this round's solve: {rd.equilibrium['status']}",
                size=14,
                fill=P["muted"],
            )
            end = endings[k + 1]
            if end:
                fig.chip(
                    px + 200,
                    106,
                    end,
                    tone="verdigris" if end == "equilibrium" else "carmine",
                    size=14,
                )
        fig.fade_in(f"e{k}", t + 3.0)
    with fig.group("legend"):
        y = 572
        fig.line(32, y - 5, 64, y - 5, stroke=P["verdigris"], width=5)
        fig.text(72, y, "holds (tension)", size=14, fill=P["ink"])
        fig.line(210, y - 5, 222, y - 5, stroke=P["carmine"], width=5)
        fig.line(232, y - 5, 244, y - 5, stroke=P["carmine"], width=5)
        fig.text(252, y, "fractured: in removed / removed_batches", size=14, fill=P["ink"])
        fig.line(560, y - 5, 592, y - 5, stroke=P["graphite"], width=4, dash="2 7")
        fig.text(
            600, y, "pruned: carries no force, listed apart, never “broken”", size=14, fill=P["ink"]
        )
    return fig.render()


# --- explainer data ----------------------------------------------------------------------------------------


def _scenario(weight: float, summary: str) -> dict[str, Any]:
    r = _run(weight)
    steps = []
    for rd in r.rounds:
        look, forces = _panel_members(r, rd.round)
        over = [m["id"] for m in rd.members if m["overloaded"]]
        text = f"Round {rd.round} solves equilibrium of the cables still present ({rd.equilibrium['status']}). "
        text += (
            f"Over strength: {', '.join(over)}, so they are removed (fractured). "
            if over
            else "No cable is over its strength. "
        )
        if rd.pruned:
            text += (
                "Then "
                + ", ".join(
                    f"{p['id']} is pruned ({p['reason']}): it can no longer carry any force"
                    for p in rd.pruned
                )
                + "."
            )
        bars = [
            bar(
                f"cable {m['id']}",
                float(m["strength_N"]),
                [
                    seg(
                        round(float(m["force_N"]), 2),  # type: ignore[arg-type]
                        "carmine" if m["overloaded"] else "verdigris",
                        f"force {float(m['force_N']):.2f} N",
                    )
                ],
                f"strength {float(m['strength_N']):g} N",
            )
            for m in rd.members
        ]
        steps.append(
            step(
                f"Round {rd.round}",
                text,
                bars=bars,
                facts=[
                    ("equilibrium.status", rd.equilibrium["status"]),
                    ("removed", list(rd.removed)),
                    ("pruned", [f"{p['id']} ({p['reason']})" for p in rd.pruned]),
                ],
                state={
                    "weight": weight,
                    "look": look,
                    "forces": {k: f"{v:.2f}" for k, v in forces.items()},
                },
            )
        )
    final_look = {name: "holds" if name in (r.surviving or ()) else "gone" for name in ENDS}
    for rd in r.rounds:
        for p in rd.pruned:
            final_look[p["id"]] = "dropped"
    steps.append(
        step(
            f"Result: {r.state}",
            "The cascade stops: "
            + (
                "no cable is overloaded any more."
                if r.state == "equilibrium"
                else "no load path is left from A to a support."
            ),
            facts=[
                ("state", r.state),
                ("removed_batches", [", ".join(b) for b in r.removed_batches]),
                ("surviving", list(r.surviving or ())),
                ("unmet_load_N", r.ledger["unmet_load_N"]),
                ("input_sha256", r.input_sha256),
            ],
            verdict=(r.state, "verdigris" if r.state == "equilibrium" else "carmine"),
            state={"weight": weight, "look": final_look, "forces": {}},
        )
    )
    return {"id": f"w{weight:g}", "label": f"{weight:g} N", "summary": summary, "steps": steps}


@data("mech/fracture-sequence")
def fracture_sequence_data() -> dict[str, Any]:
    return {
        "id": "mech-fracture-sequence",
        "title": "Step through a network cascade",
        "intro": "Pick a weight. Each step is one round of samya.solve_fracture on the hanger network: the "
        "forces measured before anything is removed, what fractures, and what is pruned.",
        "source": "scripts/docs_figures/mech_network.py",
        "nodes": {k: list(v) for k, v in HANGER_POSITIONS.items()},
        "scenarios": [
            _scenario(90.0, "90 N: every cable is below its strength; one round, nothing breaks."),
            _scenario(
                100.0,
                "100 N: c fractures, d is pruned, and a and b carry the whole weight and hold.",
            ),
            _scenario(115.0, "115 N: c fractures, d is pruned, then a and b fracture as well."),
        ],
    }
