"""The bundle (a rope of parallel strands): the exact cascade figure and the bundle-cascade explainer data.

Every force, extension and status comes from ``samya.solve_fracture`` on the three-strand rope of
examples/mechanics/; the exact fractions are written the way the core writes them.
"""

from __future__ import annotations

from typing import Any

from cases import require
from explainer import bar, seg, step
from mech_cases import frac, rope, rope_scenario
from mech_draw import tag
from registry import data, figure
from svgkit import PALETTE as P
from svgkit import Figure

import samya

STRAND_X = (90.0, 160.0, 230.0)  # strand positions inside a panel
SUPPORT_Y = 150.0
BASE_LEN = 100.0  # drawn strand length before any stretch
PX_PER_M = 110.0  # drawn stretch per metre of plate extension


def _strand(
    fig: Figure,
    x: float,
    y0: float,
    y1: float,
    *,
    broken: bool,
    cls: str,
) -> None:
    """A strand from the support to the plate; a broken one is drawn as two halves with a gap."""
    if not broken:
        fig.line(x, y0, x, y1, stroke=P["verdigris"], width=5, cls=cls)
        return
    mid = (y0 + y1) / 2
    with fig.group(f"{cls}h"):
        fig.line(x, y0, x, mid - 14, stroke=P["carmine"], width=5)
        fig.line(x, mid + 14, x, y1, stroke=P["carmine"], width=5)
        fig.path(
            f"M{x - 9} {mid - 14} l6 6 l6 -6 l6 6",
            stroke=P["carmine"],
            width=2,
        )
        fig.path(
            f"M{x - 9} {mid + 14} l6 -6 l6 6 l6 -6",
            stroke=P["carmine"],
            width=2,
        )
    # before the snap the strand is whole (an overlay that fades away; hidden in the still picture)
    fig.line(x, y0, x, y1, stroke=P["carmine"], width=5, cls=f"{cls}w")
    fig.style(f".{cls}w{{opacity:0}}")


@figure("mech-bundle-cascade")
def bundle_cascade() -> str:
    """Three panels, one per round of the 10.5 N cascade: who carries what, and who snaps."""
    model = rope()
    r = samya.solve_fracture(model, rope_scenario(samya.Control.force("10.5")))
    require(r.state.value == "no_load_path", "drawn for a full cascade")
    require(len(r.rounds) == 3, "drawn for three rounds")
    require(r.removed_batches == (("A",), ("B",), ("C",)), "one strand per round")
    strength = {m.id: m.strength for m in model.members}

    rounds = list(r.rounds)
    desc_rounds = "; ".join(
        f"round {rd.round}: {len(rd.members)} strand(s) carry {frac(rd.members[0].force_n)} N each, "
        f"the plate has moved {frac(rd.extension_m)} m, {', '.join(rd.removed)} snaps"
        for rd in rounds
    )
    fig = Figure(
        "mech-bundle-cascade",
        "A rope of three strands under 10.5 N breaks one strand per round",
        "Three strands A, B and C (stiffness 10 N/m each, strengths 3, 5 and 8 N) share a load of "
        f"10.5 N that stays the same while strands break. {desc_rounds}. Final state "
        f"{r.state.value}: nothing survives and the whole {r.ledger['applied_N']} N is unmet.",
        width=1100,
        height=600,
        total=16.0,
        hold=4.0,
    )
    fig.heading(
        "Equal load sharing: when one strand snaps, the survivors take its share",
        "three-cables: stiffness 10 N/m each, strengths A 3 N, B 5 N, C 8 N; a 10.5 N load held "
        "constant (force control)",
    )
    starts = (0.4, 4.2, 8.0)
    for k, rd in enumerate(rounds):
        px = 30.0 + k * 356.0
        t = starts[k]
        ext = rd.extension_m
        plate_y = SUPPORT_Y + BASE_LEN + float(ext) * PX_PER_M
        with fig.group(f"p{k}"):
            fig.rect(px, 96, 330, 440, fill=P["surface"], stroke=P["line"], rx=12)
            fig.text(px + 18, 124, f"Round {rd.round}", size=19, weight=700, display=True)
            fig.text(
                px + 312,
                124,
                f"plate moved {frac(ext)} m",
                size=15,
                fill=P["muted"],
                anchor="end",
            )
            # the fixed support
            fig.rect(px + 50, SUPPORT_Y - 12, 230, 12, fill=P["graphite"], rx=2)
            # the rigid plate and the load under it
            fig.rect(px + 60, plate_y, 210, 12, fill=P["indigo"], rx=3)
            fig.line(px + 165, plate_y + 14, px + 165, plate_y + 44, stroke=P["indigo"], width=3)
            fig.path(
                f"M{px + 157} {plate_y + 38} L{px + 165} {plate_y + 50} L{px + 173} {plate_y + 38} Z",
                fill=P["indigo"],
            )
            fig.text(
                px + 180,
                plate_y + 42,
                f"{frac(r.control.value)} N",
                size=16,
                fill=P["indigo_ink"],
                weight=600,
            )
            present = {m.id for m in rd.members}
            for name, sx in zip("ABC", STRAND_X, strict=True):
                x = px + sx
                if name not in present:  # broken in an earlier round
                    fig.line(
                        x, SUPPORT_Y, x, SUPPORT_Y + 26, stroke=P["graphite"], width=3, dash="4 4"
                    )
                    fig.text(
                        x, SUPPORT_Y + 46, f"{name} gone", size=14, fill=P["muted"], anchor="middle"
                    )
            fig.text(
                px + 18,
                436,
                f"{frac(r.control.value)} N shared by {len(rd.members)} strand"
                f"{'s' if len(rd.members) > 1 else ''}",
                size=15,
                fill=P["muted"],
            )
            fig.text(
                px + 18,
                512,
                f"support carries {frac(rd.reaction_n)} N",
                size=15,
                fill=P["ink"],
            )
        fig.fade_in(f"p{k}", t)
        for m in rd.members:
            x = px + STRAND_X["ABC".index(m.id)]
            cls = f"s{k}{m.id}"
            _strand(fig, x, SUPPORT_Y, plate_y, broken=m.overloaded, cls=cls)
            if m.overloaded:
                fig.fade_in(f"{cls}h", t + 2.2)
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
            else:
                fig.fade_in(cls, t)
            with fig.group(f"{cls}l"):
                tag(
                    fig,
                    x,
                    SUPPORT_Y + 30,
                    f"{frac(m.force_n)} N",
                    tone="carmine" if m.overloaded else "verdigris",
                    size=15,
                )
                tag(
                    fig,
                    x,
                    plate_y - 22,
                    f"{m.id} ≤ {frac(strength[m.id])}",
                    tone="graphite",
                    size=13,
                    bold=False,
                )
            fig.fade_in(f"{cls}l", t + 0.8)
        with fig.group(f"r{k}"):
            fig.chip(
                px + 18,
                462,
                f"{', '.join(rd.removed)} snaps: {frac(rd.members[0].force_n)} > "
                f"{frac(strength[rd.removed[0]])}",
                tone="carmine",
                size=14,
            )
        fig.fade_in(f"r{k}", t + 2.4)
    with fig.group("end"):
        w = fig.chip(32, 552, r.state.value, tone="carmine", size=17)
        fig.text(
            32 + w + 14,
            572,
            f"removed_batches [A], [B], [C] · surviving: none · reaction_N {frac(r.reaction_n)} "
            f"· ledger: applied {r.ledger['applied_N']} N, carried {r.ledger['carried_N']} N, "
            f"unmet {r.ledger['unmet_N']} N",
            size=15,
            fill=P["ink"],
        )
    fig.fade_in("end", 11.2)
    return fig.render()


# --- explainer data ----------------------------------------------------------------------------------------


def _scenario(
    sid: str,
    label: str,
    model: samya.ElasticModel,
    control: samya.Control,
    protocol: samya.Protocol,
    summary: str,
) -> dict[str, Any]:
    r = samya.solve_fracture(model, rope_scenario(control, protocol))
    strength = {m.id: m.strength for m in model.members}
    steps: list[dict[str, Any]] = []
    for rd in r.rounds:
        forces = {m.id: frac(m.force_n) for m in rd.members}
        over = [m.id for m in rd.members if m.overloaded]
        bars = [
            bar(
                f"strand {m.id}",
                float(strength[m.id]),  # type: ignore[arg-type]
                [
                    seg(
                        float(m.force_n),  # type: ignore[arg-type]
                        "carmine" if m.overloaded else "verdigris",
                        f"force {frac(m.force_n)} N",
                    )
                ],
                f"strength {frac(strength[m.id])} N",  # type: ignore[arg-type]
            )
            for m in rd.members
        ]
        text = (
            f"The plate is held at {frac(r.control.value)} N. "
            if control.mode is samya.ControlMode.FORCE
            else f"The plate is held at {frac(r.control.value)} m of stretch. "
        )
        text += f"{len(rd.members)} strand(s) share it: {', '.join(f'{k} {v} N' for k, v in forces.items())}. "
        text += (
            f"Over strength: {', '.join(over)}; removed: {', '.join(rd.removed)}."
            if rd.removed
            else "No strand is over its strength, so nothing breaks: this is the final equilibrium."
        )
        steps.append(
            step(
                f"Round {rd.round}",
                text,
                bars=bars,
                facts=[
                    ("active", list(rd.active or ())),
                    ("extension_m", frac(rd.extension_m)),
                    ("reaction_N", frac(rd.reaction_n)),
                    ("removed", list(rd.removed)),
                ],
                state={
                    "round": rd.round,
                    "extension_m": frac(rd.extension_m),
                    "extension": float(rd.extension_m),
                    "strands": [
                        {
                            "id": m.id,
                            "force": frac(m.force_n),
                            "strength": frac(strength[m.id]),
                            "overloaded": m.overloaded,
                        }
                        for m in rd.members
                    ],
                    "gone": [m for m in "ABC" if m not in forces],
                    "load": f"{frac(r.control.value)} {control.unit}",
                    "mode": control.mode.value,
                },
            )
        )
    tone = {"equilibrium": "verdigris", "no_load_path": "carmine", "resource_limited": "saffron"}
    steps.append(
        step(
            f"Result: {r.state.value}",
            f"{len(r.rounds)} round(s), {r.diagnostics['equilibrium_solves']} equilibrium solve(s). "
            + (
                "Nothing is left to carry the load."
                if r.state.value == "no_load_path"
                else f"The survivors carry {frac(r.reaction_n)} N."
            ),
            facts=[
                ("state", r.state.value),
                ("removed_batches", [", ".join(b) for b in r.removed_batches] or "[]"),
                ("surviving", list(r.surviving or ())),
                ("reaction_N", frac(r.reaction_n)),
                (
                    "ledger",
                    f"applied {r.ledger['applied_N']} N, carried {r.ledger['carried_N']} N, "
                    f"unmet {r.ledger['unmet_N']} N"
                    if r.ledger["mode"] == "force"
                    else f"reaction {r.ledger['initial_reaction_N']} N at first, "
                    f"{r.ledger['final_reaction_N']} N at the end",
                ),
                ("result_sha256", r.result_sha256),
            ],
            verdict=(r.state.value, tone[r.state.value]),
            state={
                "round": 0,
                "final": r.state.value,
                "extension": float(r.rounds[-1].extension_m),
                "extension_m": frac(r.rounds[-1].extension_m),
                "strands": [
                    {"id": m, "force": "", "strength": frac(strength[m]), "overloaded": False}
                    for m in (r.surviving or ())
                ],
                "gone": [m for m in "ABC" if m not in (r.surviving or ())],
                "load": f"{frac(r.control.value)} {control.unit}",
                "mode": control.mode.value,
            },
        )
    )
    return {"id": sid, "label": label, "summary": summary, "steps": steps}


@data("mech/bundle-cascade")
def bundle_cascade_data() -> dict[str, Any]:
    base = rope()
    weak = rope((3, 3, 8))
    force = samya.Control.force
    return {
        "id": "mech-bundle-cascade",
        "title": "Step through a bundle cascade",
        "intro": "Pick a load. Each step is one round of samya.solve_fracture on the three-strand rope: the "
        "forces every strand carries, measured before anything is removed, then who is removed.",
        "source": "scripts/docs_figures/mech_bundle.py",
        "scenarios": [
            _scenario(
                "f9",
                "9 N",
                base,
                force("9"),
                samya.Protocol.BATCH,
                "9 N: each strand carries exactly 3 N. A is exactly at its strength, and under the strict "
                "rule equality survives.",
            ),
            _scenario(
                "f9-6",
                "9.6 N",
                base,
                force("9.6"),
                samya.Protocol.BATCH,
                "9.6 N: A breaks; B and C then carry 24/5 N each and hold.",
            ),
            _scenario(
                "f10-5",
                "10.5 N",
                base,
                force("10.5"),
                samya.Protocol.BATCH,
                "10.5 N: A breaks, then B, then C. Each break hands more load to fewer strands.",
            ),
            _scenario(
                "x0-35",
                "0.35 m held",
                base,
                samya.Control.extension("0.35"),
                samya.Protocol.BATCH,
                "The plate is held at 0.35 m of stretch instead of a fixed load. A breaks, but B and C "
                "keep their own 7/2 N: the support reaction drops instead.",
            ),
            _scenario(
                "seq",
                "3, 3, 8 N one at a time",
                weak,
                force("9.6"),
                samya.Protocol.SEQUENTIAL_LARGEST_OVERLOAD,
                "Strengths 3, 3 and 8 N at 9.6 N, sequential protocol: only the most overloaded strand "
                "(ties: the smallest ID) is removed per round, then the rest is re-solved.",
            ),
        ],
    }
