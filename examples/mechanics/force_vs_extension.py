"""Hold the load, or hold the stretch: the same rope, the same first round, two different endings.

Force control keeps the hanging load at 10.5 N while strands break, so the survivors must carry more.
Extension control holds the plate where it is (0.35 m of stretch, as a jack or a clamp would), so the
survivors keep their own force and the load the support feels drops instead.

    python force_vs_extension.py
"""

import samya

rope = samya.ElasticModel.parallel(
    "three-cables",
    (
        samya.Member(id="A", stiffness=10, strength=3),
        samya.Member(id="B", stiffness=10, strength=5),
        samya.Member(id="C", stiffness=10, strength=8),
    ),
)

for control in (samya.Control.force("10.5"), samya.Control.extension("0.35")):
    scenario = samya.LoadScenario(scenario_id=f"{control.mode.value}-hold", control=control)
    result = samya.solve_fracture(rope, scenario)
    print(f"{control.mode.value} control at {control.value} {control.unit}: {result.state.value}")
    for rnd in result.rounds:
        forces = ", ".join(f"{m.id} {m.force_n}" for m in rnd.members)
        print(
            f"  round {rnd.round}: {forces} (N); support {rnd.reaction_n} N; removed {list(rnd.removed)}"
        )
    print(f"  final support reaction: {result.reaction_n} N")
