"""The two-bar truss: forces under three loads, Newton's method converging, and the truss-loads explainer data.

Every force, reaction, position and residual comes from ``samya.solve_equilibrium`` (or, for the starting
state, ``samya.evaluate_members``) on the truss of examples/mechanics/two_bar_truss.py. Floating-point values
are drawn with two decimals (forces) or two significant digits (residuals).
"""

from __future__ import annotations

import math
from typing import Any

from cases import require
from explainer import step
from mech_cases import TRUSS_LOADS, TRUSS_TOL, truss, truss_scenario
from mech_draw import arrow, pin_support, tag
from registry import data, figure
from svgkit import PALETTE as P
from svgkit import Figure

import samya

STATE_TONE = {"compression": "carmine", "tension": "verdigris", "neutral": "graphite"}
LOAD_LABEL = {"down": "straight down", "down-right": "down and to the right", "up": "straight up"}


def _solve(name: str, force: tuple[float, float]) -> samya.EquilibriumResult:
    r = samya.solve_equilibrium(truss(), truss_scenario(name, force))
    require(r.status.value == "converged", f"truss {name} converges")
    return r


def _f2(x: float | None) -> str:
    require(x is not None, "a finite value")
    return f"{x:+.2f}"


@figure("mech-two-bar-truss")
def two_bar_truss() -> str:
    runs = [(name, force, _solve(name, force)) for name, force in TRUSS_LOADS]
    parts = []
    for name, force, r in runs:
        fa, fb = r.force("a"), r.force("b")
        parts.append(
            f"load {LOAD_LABEL[name]} {force} N: bar a {_f2(fa)} N ({r.states[0]}), bar b {_f2(fb)} N "
            f"({r.states[1]})"
        )
    fig = Figure(
        "mech-two-bar-truss",
        "A two-bar truss under three loads: which bar pushes, which pulls, and how hard",
        "Bars a and b run from the supports L and R up to the joint T and carry a 120 N load at T. "
        + "; ".join(parts)
        + ". Compression (negative, the bar pushes) is red, tension (positive, the bar pulls) is green. "
        "Every solve converged in three Newton iterations.",
        width=1100,
        height=600,
        total=14.0,
        hold=4.0,
    )
    fig.heading(
        "Two bars, one joint, three loads",
        "two-bar: L (0, 0) and R (4, 0) are supports, T (2, 1.5) is free; each bar 2.5 m, "
        "20,000 N/m; signed force: + pulls (tension), - pushes (compression)",
    )
    scale = 70.0  # px per metre
    for k, (name, force, r) in enumerate(runs):
        px = 30.0 + k * 356.0
        t0 = 0.5 + k * 3.0
        ox, oy = px + 25.0, 350.0  # where node L (0, 0) is drawn

        def at(xy: tuple[float, ...], ox: float = ox, oy: float = oy) -> tuple[float, float]:
            return ox + xy[0] * scale, oy - xy[1] * scale

        L, R = at((0.0, 0.0)), at((4.0, 0.0))
        pos_t = r.position("T")
        require(pos_t is not None, "T has a position")
        T = at(pos_t)  # type: ignore[arg-type]
        with fig.group(f"q{k}"):
            fig.rect(px, 96, 330, 460, fill=P["surface"], stroke=P["line"], rx=12)
            fig.text(px + 18, 124, f"Load {LOAD_LABEL[name]}", size=18, weight=700, display=True)
            fig.text(
                px + 18,
                146,
                f"({force[0]:g}, {force[1]:g}) N at T",
                size=15,
                fill=P["muted"],
            )
            pin_support(fig, *L)
            pin_support(fig, *R)
            fig.text(L[0] - 20, L[1] - 10, "L", size=15, weight=700, anchor="end")
            fig.text(R[0] + 20, R[1] - 10, "R", size=15, weight=700)
        fig.fade_in(f"q{k}", t0)
        # bars: neutral until the solve, then coloured by state
        for i, (member, end) in enumerate((("a", L), ("b", R))):
            state = r.states[i]
            tone = STATE_TONE[state]
            fig.line(end[0], end[1], T[0], T[1], stroke=P[tone], width=7, cls=f"b{k}{member}")
            fig.fade_in(f"b{k}{member}", t0 + 1.0)
            fig.line(
                end[0], end[1], T[0], T[1], stroke=P["graphite_soft"], width=7, cls=f"n{k}{member}"
            )
            fig.tl.anim(
                f"n{k}{member}",
                [
                    (0, "opacity:0"),
                    (t0, "opacity:0"),
                    (t0 + 0.3, "opacity:1"),
                    (t0 + 1.0, "opacity:1"),
                    (t0 + 1.4, "opacity:0"),
                    (fig.tl.total, "opacity:0"),
                ],
            )
            fig.style(f".n{k}{member}{{opacity:0}}")
        fig.circle(T[0], T[1], 7, fill=P["ink"], cls=f"j{k}")
        fig.fade_in(f"j{k}", t0)
        # the load at T, drawn to scale (0.45 px per newton)
        lx, ly = force[0] * 0.45, -force[1] * 0.45
        if force[1] < 0:
            arrow(fig, T[0] - lx, T[1] - ly, T[0] - 4, T[1] - 9, color=P["indigo"], cls=f"l{k}")
        else:
            arrow(fig, T[0], T[1] - 10, T[0] + lx, T[1] + ly - 10, color=P["indigo"], cls=f"l{k}")
        fig.fade_in(f"l{k}", t0 + 0.4)
        # force tags on the bars, reactions at the supports
        with fig.group(f"t{k}"):
            for i, (member, end) in enumerate((("a", L), ("b", R))):
                f = r.forces_N[i]
                mx, my = (end[0] + T[0]) / 2, (end[1] + T[1]) / 2
                tag(
                    fig,
                    mx + (-34 if member == "a" else 34),
                    my + 10,
                    f"{member} {_f2(f)} N",
                    tone=STATE_TONE[r.states[i]],
                    size=15,
                )
        fig.fade_in(f"t{k}", t0 + 1.5)
        with fig.group(f"r{k}"):
            for node, base in (("L", L), ("R", R)):
                rx, ry = r.reaction(node) or (0.0, 0.0)
                arrow(
                    fig,
                    base[0],
                    base[1] + 52,
                    base[0] + rx * 0.3,
                    base[1] + 52 - ry * 0.3,
                    color=P["saffron"],
                    width=3,
                    head=9,
                )
                fig.text(
                    px + 18,
                    base[1] + (104 if node == "L" else 126),
                    f"{node} pushes back ({rx:+.2f}, {ry:+.2f}) N",
                    size=14,
                    fill=P["saffron_ink"],
                    weight=600,
                )
        fig.fade_in(f"r{k}", t0 + 2.0)
        with fig.group(f"c{k}"):
            w = fig.chip(px + 18, 510, r.status.value, tone="verdigris", size=14)
            fig.text(
                px + 18 + w + 10,
                528,
                f"{r.diagnostics['newton_iterations']} Newton iterations",
                size=14,
                fill=P["muted"],
            )
        fig.fade_in(f"c{k}", t0 + 2.4)
    fig.caption(
        "Orange arrows: what each support pushes back with (the reaction). Loads drawn at 0.45 px per newton, "
        "reactions at 0.3 px per newton.",
    )
    return fig.render()


@figure("mech-newton-convergence")
def newton_convergence() -> str:
    """The leftover (residual) force on T after 0, 1, 2 and 3 Newton iterations, from four real runs."""
    name, force = TRUSS_LOADS[0]
    start = samya.evaluate_members(
        truss(),
        samya.LoadScenario("press-down", loads=(samya.Load("T", force),), tolerance=TRUSS_TOL),
    )
    require(start.status.value == "unbalanced", "the starting state is not in equilibrium")
    rows: list[tuple[str, str, float, str, float]] = [
        (
            "start",
            "evaluate_members",
            start.free_residual_inf_n,
            start.status.value,
            start.member("a").signed_force_n,
        )
    ]
    final: samya.EquilibriumResult | None = None
    for k in (1, 2, 3):
        r = samya.solve_equilibrium(truss(), truss_scenario(name, force, max_iterations=k))
        require(r.free_residual_inf_N is not None, "a residual")
        rows.append(
            (
                f"{k} iteration{'s' if k > 1 else ''}",
                f"max_iterations={k}",
                float(r.free_residual_inf_N),  # type: ignore[arg-type]
                r.status.value,
                float(r.force("a")),  # type: ignore[arg-type]
            )
        )
        final = r
    require(final is not None and final.status.value == "converged", "converged at 3 iterations")
    require([x[3] for x in rows[1:3]] == ["resource_limited", "resource_limited"], "budget stops")
    threshold = float(final.to_dict()["tolerance"]["threshold_N"])  # type: ignore[union-attr]

    fig = Figure(
        "mech-newton-convergence",
        "Newton's method on the two-bar truss: the leftover force on T after each iteration",
        "The leftover (residual) force on the free joint T, from four real runs: at the start "
        + ", ".join(f"{x[0]} {x[2]:.2g} N ({x[3]})" for x in rows)
        + f". The convergence threshold is {threshold:.2e} N; the third iteration is below it, so the "
        "solve stops with status converged. Bar a's force settles at "
        f"{rows[-1][4]:.2f} N.",
        width=1100,
        height=520,
        total=13.0,
        hold=4.0,
    )
    fig.heading(
        "Newton's method: each iteration cuts the leftover force by orders of magnitude",
        "two-bar truss, 120 N straight down; each bar is one run, stopped after that many iterations",
    )
    x0, y_top, y_bot = 150.0, 120.0, 420.0
    lo, hi = -13.0, 3.0  # log10 range of the axis

    def y_of(v: float) -> float:
        return y_bot - (math.log10(v) - lo) / (hi - lo) * (y_bot - y_top)

    for e in range(-12, 3, 3):
        y = y_of(10.0**e)
        fig.line(x0 - 6, y, 770, y, stroke=P["line"], width=1)
        fig.text(x0 - 12, y + 5, f"1e{e}" if e else "1", size=13, fill=P["muted"], anchor="end")
    fig.text(x0 - 12, y_top - 16, "newtons (log scale)", size=13, fill=P["muted"])
    ty = y_of(threshold)
    with fig.group("thr"):
        fig.line(x0, ty, 770, ty, stroke=P["saffron"], width=2.5, dash="8 6")
        fig.text(
            770,
            ty - 8,
            f"threshold {threshold:.2e} N",
            size=14,
            fill=P["saffron_ink"],
            weight=600,
            anchor="end",
        )
    fig.fade_in("thr", 0.5)
    bw, gap = 100.0, 52.0
    for i, (label, _how, res, status, fa) in enumerate(rows):
        bx = x0 + 20 + i * (bw + gap)
        top = y_of(res)
        tone = "verdigris" if status == "converged" else ("carmine" if i == 0 else "saffron")
        fig.rect(bx, top, bw, y_bot - top, fill=P[tone], rx=4, cls=f"v{i}")
        t = 1.2 + i * 1.8
        fig.grow_y(f"v{i}", t, t + 0.8)
        with fig.group(f"w{i}"):
            fig.text(
                bx + bw / 2,
                top - 10,
                f"{res:g} N" if res >= 1 else f"{res:.1e} N",
                size=15,
                weight=700,
                anchor="middle",
            )
            fig.text(bx + bw / 2, y_bot + 24, label, size=15, weight=600, anchor="middle")
            fig.text(
                bx + bw / 2,
                y_bot + 44,
                status,
                size=14,
                fill=P[f"{tone}_ink"],
                anchor="middle",
                mono=True,
            )
            fig.text(
                bx + bw / 2,
                y_bot + 64,
                f"bar a {fa:+.2f} N",
                size=14,
                fill=P["muted"],
                anchor="middle",
            )
        fig.fade_in(f"w{i}", t + 0.8)
    with fig.group("note"):
        fig.text(810, 200, "Read it like this", size=16, weight=700)
        fig.text(810, 226, "Each bar is a real run that was", size=14, fill=P["muted"])
        fig.text(810, 246, "allowed that many iterations.", size=14, fill=P["muted"])
        fig.text(810, 276, "Above the dashed line:", size=14, fill=P["muted"])
        fig.text(810, 296, "resource_limited (not finished).", size=14, fill=P["muted"])
        fig.text(810, 326, "Below it: converged, and the", size=14, fill=P["muted"])
        fig.text(810, 346, "solver stops by itself.", size=14, fill=P["muted"])
    fig.fade_in("note", 7.6)
    return fig.render()


# --- explainer data ----------------------------------------------------------------------------------------


def _truss_state(r: samya.EquilibriumResult, force: tuple[float, float]) -> dict[str, Any]:
    pos = r.position("T")
    require(pos is not None, "T has a position")
    return {
        "load": [force[0], force[1]],
        "T": [round(pos[0], 4), round(pos[1], 4)],  # type: ignore[index]
        "bars": [
            {"id": m, "force": f"{r.forces_N[i]:+.2f}", "state": r.states[i]}
            for i, m in enumerate(r.member_ids)
        ],
        "reactions": {n: [f"{v:+.2f}" for v in (r.reaction(n) or ())] for n in ("L", "R")},
        "status": r.status.value,
    }


@data("mech/truss-loads")
def truss_loads_data() -> dict[str, Any]:
    scenarios = []
    for name, force in TRUSS_LOADS:
        r = _solve(name, force)
        st = _truss_state(r, force)
        d = r.diagnostics
        bars_text = ", ".join(f"{b['id']} {b['force']} N ({b['state']})" for b in st["bars"])
        steps = [
            step(
                "The load",
                f"{abs(force[1]):g} N {'down' if force[1] < 0 else 'up'}"
                + (f" and {force[0]:g} N to the right" if force[0] else "")
                + " acts on the joint T. Before the solve the bars are at their rest length and carry "
                "nothing.",
                facts=[("load at T", f"({force[0]:g}, {force[1]:g}) N"), ("supports", "L, R")],
                state={**st, "phase": "load"},
            ),
            step(
                "The bars answer",
                f"The joint moves until the bars balance the load: {bars_text}. A negative force "
                "pushes (compression), a positive one pulls (tension).",
                facts=[
                    ("signed_force_N", [f"{b['id']} {b['force']}" for b in st["bars"]]),
                    ("state", [f"{b['id']} {b['state']}" for b in st["bars"]]),
                    ("energy_J", [f"{e:.4f}" for e in r.energies_J if e is not None]),
                    ("T moved to", f"({st['T'][0]:.4f}, {st['T'][1]:.4f}) m"),
                ],
                state={**st, "phase": "bars"},
            ),
            step(
                "The supports push back",
                "L and R hold the truss in place. Their reactions add up to the load with the sign "
                "reversed.",
                facts=[
                    ("reaction L", f"({', '.join(st['reactions']['L'])}) N"),
                    ("reaction R", f"({', '.join(st['reactions']['R'])}) N"),
                    ("reaction_sum_N", [f"{v:+.2f}" for v in r.reaction_sum_N if v is not None]),
                    ("external_sum_N", [f"{v:+.2f}" for v in r.external_sum_N if v is not None]),
                ],
                state={**st, "phase": "reactions"},
            ),
            step(
                f"Result: {r.status.value}",
                f"The leftover force on T is below the threshold after {d['newton_iterations']} "
                "Newton iterations.",
                facts=[
                    ("status", r.status.value),
                    ("stop_reason", d["stop_reason"]),
                    ("newton_iterations", d["newton_iterations"]),
                    ("total_energy_J", f"{r.total_energy_J:.4f}"),
                    ("input_sha256", r.input_sha256),
                ],
                verdict=(r.status.value, "verdigris"),
                state={**st, "phase": "reactions"},
            ),
        ]
        scenarios.append(
            {
                "id": name,
                "label": f"{abs(force[1]):g} N {LOAD_LABEL[name]}",
                "summary": f"Load ({force[0]:g}, {force[1]:g}) N on T: {bars_text}.",
                "steps": steps,
            }
        )
    return {
        "id": "mech-truss-loads",
        "title": "Step through the two-bar truss",
        "intro": "Pick a load case. Each step shows a part of one real samya.solve_equilibrium result: the "
        "load, the bar forces, the reactions and the status.",
        "source": "scripts/docs_figures/mech_truss.py",
        "scenarios": scenarios,
    }
