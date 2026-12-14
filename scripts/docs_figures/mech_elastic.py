"""The elastic experiment figure: the mesh, the bonds that broke, the tracers moving, the controls, and the mode
counts a display finds at three bandwidths.

Every bond, position, count and status comes from ``samya.build_lattice``, ``samya.run_elastic_experiment`` and
``samya.display_elastic_run`` on the manifest of examples/mechanics/elastic_experiment.py. Positions are drawn
rounded to 0.01 px.
"""

from __future__ import annotations

from cases import require
from mech_cases import elastic_lattice, elastic_manifest
from registry import figure
from svgkit import PALETTE as P
from svgkit import Figure

import samya

BANDWIDTHS = (0.15, 0.6, 2.0)


@figure("mech-elastic-experiment")
def elastic_experiment() -> str:
    mesh = samya.build_lattice(elastic_lattice())
    treatment = samya.run_elastic_experiment(elastic_manifest(50.0, True))
    zero = samya.run_elastic_experiment(elastic_manifest(0.0, True))
    smooth = samya.run_elastic_experiment(elastic_manifest(50.0, False))
    display = samya.display_elastic_run(treatment, list(BANDWIDTHS), grid=64)
    require(treatment.status == "valid" and len(treatment.broken_bonds) == 9, "treatment: 9 broken")
    require(not zero.broken_bonds and not smooth.broken_bonds, "controls break nothing")
    require(display.run_id == treatment.run_id, "display keeps the run id")
    dup = treatment.to_dict()["duplicated_vertices"]

    fig = Figure(
        "mech-elastic-experiment",
        "The elastic experiment: a crowded lattice, the bonds that broke, and what three bandwidths show",
        f"A 10 by 10 triangulated lattice of {len(mesh.members)} spring bonds, held on its perimeter, carries "
        f"{treatment.mass['sample_count']} seeded tracers. A 50 N crowding load breaks "
        f"{len(treatment.broken_bonds)} bonds ({', '.join(treatment.broken_bonds)}); {len(dup)} vertices are "
        f"duplicated along the tears; the run is {treatment.status}. Controls: zero crowding breaks "
        f"{len(zero.broken_bonds)} bonds ({zero.status}), no fracture breaks {len(smooth.broken_bonds)} "
        f"({smooth.status}). A display of the same run finds "
        + ", ".join(
            f"{m} mode(s) at bandwidth {b} m"
            for b, m in zip(display.bandwidths_m, display.modes, strict=True)
        )
        + "; it is labelled display_sensitivity and is not new evidence.",
        width=1100,
        height=620,
        total=16.0,
        hold=4.0,
    )
    fig.heading(
        "The elastic experiment: tracers on a lattice that can tear",
        "mesh-10: 10 x 10 triangulated springs, perimeter held, strengths 1-8 N (seed 11); "
        "400 tracers (seed 5); crowding 50 N",
    )
    # --- the mesh ----------------------------------------------------------------------------------------
    scale, ox, oy = 50.0, 70.0, 520.0

    def at(x: float, y: float) -> tuple[float, float]:
        return ox + x * scale, oy - y * scale

    pos = {n.id: n.position for n in mesh.nodes}
    broken = set(treatment.broken_bonds)
    with fig.group("mesh"):
        fig.rect(40, 96, 540, 470, fill=P["surface"], stroke=P["line"], rx=12)
        for m in sorted(mesh.members, key=lambda m: m.id):
            if m.id in broken:
                continue
            (x0, y0), (x1, y1) = at(*pos[m.from_node]), at(*pos[m.to_node])  # type: ignore[arg-type,misc]
            fig.line(x0, y0, x1, y1, stroke=P["graphite_soft"], width=1.5, cap=None)
        for s in mesh.supports:
            x, y = at(*pos[s])  # type: ignore[arg-type,misc]
            fig.circle(x, y, 3, fill=P["graphite"])
    fig.fade_in("mesh", 0.3)
    # tracers: start positions, then where the deformed mesh carried them
    with fig.group("trA"):
        for x, y in treatment.initial_m:
            cx, cy = at(x, y)
            fig.circle(cx, cy, 2.4, fill=P["indigo"])
    with fig.group("trB"):
        for (x, y), kept in zip(treatment.transformed_m, treatment.retained, strict=True):
            cx, cy = at(x, y)
            fig.circle(cx, cy, 2.4, fill=P["indigo"] if kept else P["carmine"])
    fig.tl.anim(
        "trA",
        [
            (0, "opacity:0"),
            (1.0, "opacity:0"),
            (1.4, "opacity:0.85"),
            (4.2, "opacity:0.85"),
            (5.0, "opacity:0"),
            (fig.tl.total, "opacity:0"),
        ],
    )
    fig.style(".trA{opacity:0}")
    fig.fade_in("trB", 4.4, dur=0.8)
    # broken bonds and duplicated vertices
    with fig.group("brk"):
        for m in sorted(mesh.members, key=lambda m: m.id):
            if m.id not in broken:
                continue
            (x0, y0), (x1, y1) = at(*pos[m.from_node]), at(*pos[m.to_node])  # type: ignore[arg-type,misc]
            fig.line(x0, y0, x1, y1, stroke=P["carmine"], width=4)
        for d in dup:
            x, y = at(*pos[d["node"]])  # type: ignore[arg-type,misc]
            fig.circle(x, y, 7, fill="none", stroke=P["saffron"], stroke_width=2.5)
    fig.fade_in("brk", 2.4)
    fig.pulse("brk", 2.9)
    with fig.group("mlab"):
        fig.text(60, 124, "treatment run", size=17, weight=700, display=True)
        fig.chip(190, 106, treatment.status, tone="verdigris", size=14)
        fig.line(62, 548, 86, 548, stroke=P["carmine"], width=4)
        fig.text(92, 553, f"broken bond ({len(broken)})", size=14, fill=P["ink"])
        fig.circle(262, 548, 7, fill="none", stroke=P["saffron"], stroke_width=2.5)
        fig.text(276, 553, f"duplicated vertex ({len(dup)})", size=14, fill=P["ink"])
        fig.circle(450, 548, 3, fill=P["indigo"])
        fig.text(460, 553, "tracer", size=14, fill=P["ink"])
    fig.fade_in("mlab", 0.3)
    # --- controls -----------------------------------------------------------------------------------------
    rows = [("treatment", treatment), ("zero crowding", zero), ("no fracture", smooth)]
    with fig.group("ctl"):
        fig.rect(600, 96, 470, 196, fill=P["surface"], stroke=P["line"], rx=12)
        fig.text(620, 124, "The run and its two controls", size=17, weight=700, display=True)
        fig.text(620, 152, "run", size=14, fill=P["muted"])
        fig.text(780, 152, "status", size=14, fill=P["muted"])
        fig.text(880, 152, "broken", size=14, fill=P["muted"])
        fig.text(960, 152, "max move", size=14, fill=P["muted"])
        for i, (label, run) in enumerate(rows):
            y = 182 + i * 32
            fig.text(620, y, label, size=15, weight=600)
            fig.text(780, y, run.status, size=15, mono=True, fill=P["verdigris_ink"])
            fig.text(880, y, str(len(run.broken_bonds)), size=15, mono=True)
            fig.text(960, y, f"{run.geometry['max_node_displacement_m']:.4f} m", size=15, mono=True)
        fig.text(
            620,
            276,
            "Only the treatment tears: the tears come from crowding plus breaking.",
            size=13,
            fill=P["muted"],
        )
    fig.fade_in("ctl", 6.0)
    # --- display at three bandwidths ----------------------------------------------------------------------
    with fig.group("dsp"):
        fig.rect(600, 306, 470, 260, fill=P["surface"], stroke=P["line"], rx=12)
        fig.text(620, 334, "One saved run, displayed three ways", size=17, weight=700, display=True)
        fig.text(
            620,
            356,
            f"display_elastic_run: result_kind {display.result_kind}",
            size=13,
            fill=P["muted"],
            mono=True,
        )
    fig.fade_in("dsp", 8.0)
    top = max(display.modes)
    for i, (b, m) in enumerate(zip(display.bandwidths_m, display.modes, strict=True)):
        y = 392 + i * 50
        w = 240.0 * m / top
        fig.text(620, y + 19, f"{b} m", size=15, weight=600, mono=True)
        fig.rect(700, y, max(w, 4.0), 28, fill=P["indigo"], rx=4, cls=f"bw{i}")
        fig.grow_x(f"bw{i}", 8.6 + i * 0.8, 9.3 + i * 0.8)
        fig.text(
            708 + max(w, 4.0),
            y + 20,
            f"{m} mode{'s' if m != 1 else ''}",
            size=15,
            weight=700,
            cls=f"bl{i}",
        )
        fig.fade_in(f"bl{i}", 9.3 + i * 0.8)
    with fig.group("dnote"):
        fig.text(
            620,
            540,
            "Same run_id; only the smoothing changed. A mode seen at",
            size=13,
            fill=P["muted"],
        )
        fig.text(
            620,
            557,
            "one bandwidth and not another is a property of the display.",
            size=13,
            fill=P["muted"],
        )
    fig.fade_in("dnote", 11.2)
    fig.caption(
        f"run_id {treatment.run_id[:16]}… · tracers kept {sum(treatment.retained)} of "
        f"{treatment.mass['sample_count']} · connected components {treatment.connected_components} "
        f"· equilibrium state {treatment.equilibrium['state']} · mesh drawn at its starting positions",
        y=600,
    )
    return fig.render()
